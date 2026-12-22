#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$ROOT"

case "$#:${1-}" in
    0:) MODE=default ;;
    1:--models) MODE=models ;;
    *) echo "Cách dùng: ./start.sh [--models]" >&2; exit 1 ;;
esac
APP_PORT=${APP_PORT:-8000}
APP_HOST=${APP_HOST:-0.0.0.0}

if ! command -v python3 >/dev/null 2>&1; then
    echo "Không tìm thấy python3. Cài Python 3.11+ rồi thử lại." >&2
    exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
    echo "Không tìm thấy npm. Cài Node.js LTS rồi thử lại." >&2
    exit 1
fi

if [ ! -f backend/.env ]; then
    cp backend/.env.example backend/.env
    echo "Đã tạo backend/.env từ file mẫu. Hãy kiểm tra DATABASE_URL và tài khoản MySQL."
fi

if [ ! -x backend/.venv/bin/python ]; then
    python3 -m venv backend/.venv
fi

if ! backend/.venv/bin/python -c 'import uvicorn, pymysql, playwright, psutil' >/dev/null 2>&1; then
    backend/.venv/bin/python -m pip install -r backend/requirements.txt
fi

if [ ! -x frontend/node_modules/.bin/vite ]; then
    npm --prefix frontend ci
fi

npm --prefix frontend run build
cd backend
if [ "$MODE" = default ]; then
    exec .venv/bin/python -m uvicorn app.main:app_factory --factory --host "$APP_HOST" --port "$APP_PORT"
fi

if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != arm64 ] || ! command -v brew >/dev/null 2>&1; then
    echo "Chế độ --models cần macOS Apple Silicon và Homebrew." >&2
    exit 1
fi

if ! command -v whisper-cli >/dev/null 2>&1; then
    HOMEBREW_NO_AUTO_UPDATE=1 brew install whisper.cpp
fi
if ! command -v ollama >/dev/null 2>&1; then
    HOMEBREW_NO_AUTO_UPDATE=1 brew install ollama
fi
if ! command -v uv >/dev/null 2>&1; then
    HOMEBREW_NO_AUTO_UPDATE=1 brew install uv
fi

download_model() (
    url=$1
    file=$2
    checksum=$3
    if [ -f "$file" ]; then
        return
    fi
    temp=$(mktemp "$file.part.XXXXXXXX")
    trap 'rm -f -- "$temp"' EXIT
    trap 'exit 1' HUP INT TERM
    echo "Đang tải $(basename "$file")..."
    curl -q --fail --location --retry 2 --progress-bar --output "$temp" "$url"
    printf '%s  %s\n' "$checksum" "$temp" | shasum -a 256 -c
    mv -f -- "$temp" "$file"
)

models="$ROOT/backend/data/models"
mkdir -p "$models"
download_model \
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/80da2d8bfee42b0e836fc3a9890373e5defc00a6/ggml-small.bin" \
    "$models/ggml-small.bin" "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b"
translation_model=translategemma:4b-it-q4_K_M
LLM_PORT=${LLM_PORT:-8081}
llm_url="http://127.0.0.1:$LLM_PORT"
export OLLAMA_HOST="127.0.0.1:$LLM_PORT" OLLAMA_MODELS="$models/ollama" OLLAMA_NO_CLOUD=1 OLLAMA_NOPRUNE=1
mkdir -p "$OLLAMA_MODELS"

if nc -z -w 1 127.0.0.1 "$LLM_PORT" >/dev/null 2>&1; then
    echo "Cổng $LLM_PORT đang được dùng. Dừng phiên dự án cũ trước khi chạy TranslateGemma." >&2
    exit 1
fi

ollama serve > "$models/translategemma.log" 2>&1 &
ollama_pid=$!
app_pid=
cleanup() {
    if [ -n "$app_pid" ] && kill -0 "$app_pid" 2>/dev/null; then
        kill "$app_pid"
        wait "$app_pid" || true
    fi
    if kill -0 "$ollama_pid" 2>/dev/null; then
        kill "$ollama_pid"
        wait "$ollama_pid" || true
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

remaining=30
while ! curl -q -fs --max-time 1 "$llm_url/api/version" >/dev/null; do
    if ! kill -0 "$ollama_pid" 2>/dev/null || [ "$remaining" -le 0 ]; then
        echo "Ollama không sẵn sàng. Xem $models/translategemma.log" >&2
        exit 1
    fi
    remaining=$((remaining - 1))
    sleep 1
done
if ! ollama show "$translation_model" >/dev/null 2>&1; then
    ollama pull "$translation_model"
fi

ASR_BACKEND=whisper WHISPER_MODEL_PATH="$models/ggml-small.bin" \
    TRANSLATE_BACKEND=translategemma LLM_BASE_URL="$llm_url/v1" \
    .venv/bin/python -m uvicorn app.main:app_factory --factory --host "$APP_HOST" --port "$APP_PORT" &
app_pid=$!
wait "$app_pid"
