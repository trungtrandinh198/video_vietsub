import hashlib
import json
import shutil
import time
import wave
from _thread import LockType
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Lock
from typing import Literal
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .errors import AppError
from .models import ModelDefault
from .pipeline import dub, vieneu_cloud
from .pipeline.asr.whisper_backend import WhisperBackend
from .pipeline.translate.deepl import DeepLTranslator
from .pipeline.translate.gemini import MODELS as GEMINI_MODELS
from .pipeline.translate.gemini import GeminiTranslator
from .pipeline.translate.llama_backend import OllamaTranslator, TranslateGemmaTranslator
from .pipeline.types import Segment, contains_han

Stage = Literal["asr", "translate", "tts"]
TranslationBackend = TranslateGemmaTranslator | OllamaTranslator | DeepLTranslator | GeminiTranslator
CLOUD_TRANSLATORS = {"deepl", *GEMINI_MODELS}
WHISPER_REVISION = "80da2d8bfee42b0e836fc3a9890373e5defc00a6"


@dataclass(frozen=True)
class Model:
    id: str
    stage: Stage
    label: str
    note: str
    filename: str = ""
    sha256: str = ""
    size: int = 0
    tag: str = ""


CATALOG = {m.id: m for m in (
    Model("whisper-base", "asr", "Whisper Base", "Nhẹ hơn Small; ưu tiên cho CPU cũ.",
          "ggml-base.bin", "60ed5bc3dd14eea856493d334349b405782ddcaf0028d4b5df4088345fba2efe", 147951465),
    Model("whisper-small", "asr", "Whisper Small", "Đa ngôn ngữ, cấu hình cân bằng trên M1.",
          "ggml-small.bin", "1be3a9b2063867b937e64e2ec7483364a79917e157fa98c5d94b5c1fffea987b", 487601967),
    Model("whisper-medium", "asr", "Whisper Medium", "Đa ngôn ngữ; dùng nhiều RAM và CPU hơn.",
          "ggml-medium.bin", "6c14d5adee5f86394037b4e4e8b59f1673b6cee10e3cf0b11bbdbee79c156208", 1533763059),
    Model("gemma-4b", "translate", "TranslateGemma 4B Q4_K_M", "Model dịch hiện tại, khoảng 3,3 GB trên đĩa.",
          tag="translategemma:4b-it-q4_K_M"),
    Model("gemma-12b", "translate", "TranslateGemma 12B", "Khoảng 8,1 GB trên đĩa; không khuyên dùng cho Dell 8 GB.",
          tag="translategemma:12b"),
    Model("qwen-1.5b", "translate", "Qwen2.5 1.5B", "Thử nghiệm nhẹ, dịch từng câu; cần kiểm tra chất lượng Trung → Việt.",
          tag="qwen2.5:1.5b"),
    Model("deepl", "translate", "DeepL API · Trung → Việt",
          "Gửi văn bản và ngữ cảnh liên quan đến DeepL. Dịch thử và dịch phụ đề sử dụng hạn mức ký tự API."),
    *(Model(key, "translate", f"Google {name.replace('-', ' ').title()} · Trung → Việt",
            "Gửi phụ đề, ngữ cảnh và thuật ngữ liên quan đến Google. Chi phí và hạn mức tùy model.")
      for key, name in GEMINI_MODELS.items()),
    Model("vieneu-turbo", "tts", "VieNeu-TTS v3 Turbo", "Model tiếng Việt hiện tại, chạy ONNX trên CPU."),
    Model(vieneu_cloud.MODEL_ID, "tts", "VieNeu Cloud v4",
          "Gửi lời thoại tiếng Việt đến VieNeu, tính phí theo ký tự. Không chạy model tạo giọng trên máy."),
)}


def describe(models: dict[str, str], stage: Stage) -> str | None:
    model = CATALOG.get(models.get(stage, ""))
    if model is None:
        return None
    identifier = model.tag or model.filename
    return f"{model.label} ({identifier})" if identifier else model.label


def translation_models(db: Session, options: dict) -> dict[str, str]:
    saved = options.get("models", {})
    current = db.get(ModelDefault, "translate")
    if current and current.model_id in CLOUD_TRANSLATORS:
        return {**saved, "translate": current.model_id}
    return saved


def fast_export(db: Session) -> bool:
    encoder = db.get(ModelDefault, "encoder")
    return encoder is None or encoder.model_id == "fast"


def snapshot(db: Session, settings: Settings) -> dict[str, str]:
    result = {"tts": "vieneu-turbo"}
    if settings.asr_backend == "whisper":
        default = next((m.id for m in CATALOG.values() if m.filename == settings.whisper_model_path.name), None)
        if default:
            result["asr"] = default
    if settings.translate_backend == "translategemma":
        result["translate"] = "gemma-4b"
    result.update({row.stage: row.model_id for row in db.scalars(select(ModelDefault)) if row.stage != "encoder"})
    return result


class ModelManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.cloud = vieneu_cloud.VieNeuCloud(settings.vieneu_key)
        self.root = settings.data_dir / "models"
        self.selection = Lock()
        self._progress_lock = Lock()
        self._progress: dict[str, dict] = {}
        self._operations_lock = Lock()
        self._operations: dict[str, LockType] = {}
        self._translators: dict[str, TranslationBackend] = {}
        self._translators_lock = Lock()

    def operation_lock(self, model_id: str) -> LockType:
        with self._operations_lock:
            return self._operations.setdefault(model_id, Lock())

    def has_operations(self) -> bool:
        with self._operations_lock:
            return any(lock.locked() for lock in self._operations.values())

    def progress_list(self) -> list[dict]:
        with self._progress_lock:
            return [progress.copy() for progress in self._progress.values()]

    def clear_progress(self, model_id: str) -> None:
        with self._progress_lock:
            self._progress.pop(model_id, None)

    def close(self) -> None:
        with self._translators_lock:
            for translator in self._translators.values():
                translator.client.close()

    def get(self, value: str) -> Model:
        # A link only identifies an approved catalog entry; the app never makes requests to that URL.
        name = value.strip()
        if name.startswith("https://ollama.com/library/"):
            name = name.removeprefix("https://ollama.com/library/").rstrip("/")
        if name in ("translategemma", "translategemma:4b", "translategemma:latest"):
            name = "gemma-4b"
        model = CATALOG.get(name) or next((m for m in CATALOG.values() if m.tag and m.tag == name), None)
        if model is None:
            raise AppError("MODEL_NOT_SUPPORTED", "Chỉ hỗ trợ model hoặc link Ollama có trong danh mục.", 422)
        return model

    def whisper_path(self, model: Model) -> Path:
        current = self.settings.whisper_model_path
        if self.settings.asr_backend == "whisper" and current.name == model.filename and current.is_file():
            return current
        return self.root / model.filename

    def cloud_translator(self, model_id: str, *, instructions: str = "") -> DeepLTranslator | GeminiTranslator:
        if model_id in GEMINI_MODELS:
            return GeminiTranslator(self.settings.gemini_api_key, model_id, instructions=instructions)
        if model_id == "deepl":
            return DeepLTranslator(self.settings.deepl_api_key)
        raise AppError("MODEL_NOT_SUPPORTED", "Nguồn dịch API không hợp lệ.", 422)

    def translator(self, model: Model) -> TranslationBackend:
        with self._translators_lock:
            if model.id in CLOUD_TRANSLATORS and model.id not in self._translators:
                self._translators[model.id] = self.cloud_translator(model.id)
            if model.id not in self._translators:
                url = self.ollama_url()
                client = httpx.Client(timeout=120, trust_env=False)
                adapter = TranslateGemmaTranslator if model.id.startswith("gemma-") else OllamaTranslator
                self._translators[model.id] = adapter(url, model=model.tag, client=client)
            return self._translators[model.id]

    def ollama_url(self) -> str:
        url = urlsplit(self.settings.llm_base_url)
        if (url.scheme not in ("http", "https") or url.hostname not in ("127.0.0.1", "localhost", "::1")
                or url.username or url.password):
            raise AppError("OLLAMA_LOCAL_ONLY", "Quản lý model chỉ hỗ trợ Ollama trên máy này.", 422)
        return f"{url.scheme}://{url.netloc}"

    def tags(self) -> tuple[dict, str | None]:
        try:
            with httpx.Client(timeout=2, trust_env=False) as client:
                res = client.get(f"{self.ollama_url()}/api/tags")
                res.raise_for_status()
            return {m["name"]: m for m in res.json()["models"]}, None
        except (AppError, httpx.HTTPError, ValueError, TypeError, KeyError) as e:
            return {}, f"Không kiểm tra được Ollama local: {e}"

    def fingerprint(self, model: Model, tags: dict) -> str | None:
        if model.id in CLOUD_TRANSLATORS or model.id == vieneu_cloud.MODEL_ID:
            key = self.settings.gemini_api_key if model.id in GEMINI_MODELS else (
                self.settings.deepl_api_key if model.id == "deepl" else self.settings.vieneu_key
            )
            return hashlib.sha256(key.get_secret_value().encode()).hexdigest() if key else None
        if model.stage == "asr":
            path = self.whisper_path(model)
            try:
                info = path.stat()
            except FileNotFoundError:
                return None
            return f"{info.st_size}:{info.st_mtime_ns}" if info.st_size == model.size else None
        if model.stage == "translate":
            return tags.get(model.tag, {}).get("digest")
        cache = dub.tts_cache()
        snapshots = cache / "hub" / "models--pnnbao-ump--VieNeu-TTS-v3-Turbo" / "snapshots"
        return next((d.name for d in sorted(snapshots.glob("*"), reverse=True)
                     if (d / "onnx_update" / "vieneu_backbone_shared.data").is_file()), None)

    def runtime_error(self, model: Model, ollama_error: str | None) -> str | None:
        if model.id in GEMINI_MODELS:
            return None if self.settings.gemini_api_key else "Chưa cấu hình GEMINI_API_KEY trong backend/.env."
        if model.id == "deepl":
            return None if self.settings.deepl_api_key else "Chưa cấu hình DEEPL_API_KEY trong backend/.env."
        if model.id == vieneu_cloud.MODEL_ID:
            return None if self.settings.vieneu_key else "Chưa cấu hình VIENEU_KEY trong backend/.env."
        if model.stage == "asr" and not shutil.which("whisper-cli"):
            return "Chưa tìm thấy whisper-cli trong PATH."
        if model.stage == "tts" and not shutil.which("uv"):
            return "Chưa tìm thấy uv trong PATH."
        return ollama_error if model.stage == "translate" else None

    def update_progress(self, model: Model, message: str, done: int | None = None, total: int | None = None) -> None:
        with self._progress_lock:
            self._progress[model.id] = {"id": model.id, "message": message, "done": done, "total": total}

    def install(self, model: Model) -> None:
        if model.stage == "asr":
            self._download_whisper(model)
        else:
            self._pull(model)

    def _download_whisper(self, model: Model) -> None:
        url = f"https://huggingface.co/ggerganov/whisper.cpp/resolve/{WHISPER_REVISION}/{model.filename}"
        self.root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.root).free < model.size:
            raise AppError("NO_DISK_SPACE", "Ổ đĩa không đủ dung lượng để tải model.", 422)
        digest = hashlib.sha256()
        received = 0
        temporary: Path | None = None
        try:
            with NamedTemporaryFile(dir=self.root, suffix=".part", delete=False) as out:
                temporary = Path(out.name)
                with httpx.stream("GET", url, follow_redirects=True, timeout=30) as res:
                    res.raise_for_status()
                    for block in res.iter_bytes(chunk_size=1024 * 1024):
                        received += len(block)
                        if received > model.size:
                            raise AppError("BAD_MODEL_FILE", "Tệp tải về lớn hơn dung lượng đã công bố.", 502)
                        digest.update(block)
                        out.write(block)
                        self.update_progress(model, "Đang tải Whisper", received, model.size)
            if received != model.size or digest.hexdigest() != model.sha256:
                raise AppError("BAD_MODEL_FILE", "Model tải về không khớp mã kiểm tra.", 502)
            temporary.replace(self.root / model.filename)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def _pull(self, model: Model) -> None:
        with (
            httpx.Client(timeout=60, trust_env=False) as client,
            client.stream("POST", f"{self.ollama_url()}/api/pull", json={"model": model.tag}) as res,
        ):
            res.raise_for_status()
            for line in res.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if event.get("error"):
                    raise AppError("MODEL_DOWNLOAD", f"Ollama: {event['error']}", 502)
                if event.get("status") == "success":
                    return
                self.update_progress(model, event.get("status", "Đang tải Ollama"), event.get("completed"),
                                     event.get("total"))
        raise AppError("MODEL_DOWNLOAD", "Ollama dừng trước khi xác nhận cài xong.", 502)

    def test(self, model: Model) -> str:
        start = time.monotonic()
        self.update_progress(model, "Đang chạy thử model")
        if model.id == vieneu_cloud.MODEL_ID:
            count = len(self.cloud.voices(verify=True))
            return f"Đã kết nối VieNeu Cloud v4 · {count} giọng. Chưa tạo âm thanh."
        if model.stage == "translate":
            vi = self.translator(model).translate("你好，今天你想吃什么？", {})
            if contains_han(vi) or not any(c.isalpha() for c in vi):
                raise AppError("MODEL_TEST_FAILED", "Model chưa trả về câu tiếng Việt phù hợp.", 422)
            result = vi
        else:
            with TemporaryDirectory(prefix="model-test-") as tmp:
                work = Path(tmp)
                if model.stage == "asr":
                    clip = work / "test.wav"
                    with wave.open(str(clip), "wb") as target:
                        target.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                        target.writeframes(bytes(32000))
                    WhisperBackend(self.whisper_path(model)).transcribe(clip, require_text=False)
                    result = "Whisper nạp và xử lý được mẫu âm thanh im lặng."
                else:
                    line = Segment(0, 0, 2000, "", "Xin chào, đây là giọng đọc thử.")
                    dub.synthesize(work, [line], dub.DEFAULT_VOICE, lambda _: None)
                    with wave.open(str(work / "line-0.wav"), "rb") as sound:
                        if not sound.getnframes():
                            raise AppError("MODEL_TEST_FAILED", "VieNeu không tạo được âm thanh.", 422)
                    result = "VieNeu đã tạo được lời đọc tiếng Việt."
        return f"{result} ({time.monotonic() - start:.1f} giây)"
