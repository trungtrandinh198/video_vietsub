import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from ...errors import AppError
from ..types import Segment


class WhisperBackend:
    def __init__(self, model: Path):
        self.model = model

    def transcribe(self, wav: Path, *, require_text: bool = True) -> list[Segment]:
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "transcript"
            try:
                subprocess.run(
                    ["whisper-cli", "-m", str(self.model), "-l", "zh", "-f", str(wav),
                     "-oj", "-of", str(output)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace", check=True,
                )
                result = json.loads(output.with_suffix(".json").read_text(encoding="utf-8"))
                segments = [
                    Segment(i, item["offsets"]["from"], item["offsets"]["to"], item["text"])
                    for i, item in enumerate(result["transcription"])
                ]
            except subprocess.CalledProcessError as e:
                raise AppError("ASR_FAILED", f"Whisper nhận dạng lỗi: {e.stderr[-400:]}", 500) from e
            except (OSError, ValueError, KeyError, TypeError) as e:
                raise AppError("ASR_FAILED", f"Không chạy được Whisper hoặc đọc kết quả: {e}", 500) from e

        if require_text and not any(segment.zh.strip() for segment in segments):
            raise AppError("ASR_FAILED", "Whisper không tìm thấy lời thoại trong video.", 422)
        return segments
