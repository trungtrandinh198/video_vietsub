import json
import logging
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from pydantic import TypeAdapter, ValidationError

from ..errors import AppError
from ..schemas import SpeakerTurn
from . import audio

log = logging.getLogger(__name__)


def analyze(src: Path) -> list[SpeakerTurn]:
    project = Path(__file__).resolve().parents[2]
    cache = project / "data" / "models" / "pyannote"
    env = {
        **os.environ,
        "HF_HOME": str(cache),
        "HF_HUB_CACHE": str(cache / "hub"),
        "HF_XET_CACHE": str(cache / "xet"),
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "PYANNOTE_METRICS_ENABLED": "0",
    }
    with TemporaryDirectory(prefix="speaker-") as tmp:
        work = Path(tmp)
        wav, output = work / "audio.wav", work / "speakers.json"
        audio.extract_audio(src, wav)
        command = [
            "uv", "run", "--no-project", "--python", "3.12", "--with-requirements",
            str(project / "requirements-diarization.txt"), "python", "-P",
            str(Path(__file__).with_name("diarization_worker.py")), str(wav), str(output),
        ]
        try:
            result = subprocess.run(command, env=env, capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=7200, check=False)
        except FileNotFoundError as exc:
            raise AppError("DIARIZATION_UNAVAILABLE", "Nhận diện người nói cần uv trong PATH.", 500) from exc
        except subprocess.TimeoutExpired as exc:
            raise AppError("DIARIZATION_TIMEOUT", "Nhận diện người nói vượt quá 2 giờ.", 504) from exc
        if result.returncode != 0:
            markers = [line for line in result.stderr.splitlines()
                       if line in {"DIARIZATION_STAGE:model", "DIARIZATION_STAGE:analysis"}]
            stage = markers[-1].split(":")[1] if markers else "environment"
            log.error("Speaker diarization failed at stage: %s", stage)
            if stage == "model":
                message = ("Không tải được pyannote. Hãy chấp nhận điều kiện model trên Hugging Face, "
                           "đăng nhập hoặc cấu hình HF_TOKEN, rồi kiểm tra kết nối mạng.")
            elif stage == "analysis":
                message = "Model không phân tích được âm thanh. Hãy kiểm tra môi trường pyannote và thử lại."
            else:
                message = "Không khởi chạy được môi trường pyannote. Hãy kiểm tra uv, Python 3.12 và mạng."
            raise AppError("DIARIZATION_FAILED", message, 500)
        try:
            return TypeAdapter(list[SpeakerTurn]).validate_python(json.loads(output.read_text(encoding="utf-8")))
        except (OSError, ValueError, ValidationError) as exc:
            raise AppError("DIARIZATION_FAILED", "Kết quả nhận diện người nói không hợp lệ.", 500) from exc
