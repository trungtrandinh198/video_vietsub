import json
from pathlib import Path

import pytest

from app.errors import AppError
from app.pipeline.asr import whisper_backend


@pytest.mark.parametrize("text", ["你好，欢迎收看。", " "])
def test_whisper_transcription(tmp_path, monkeypatch, text):
    def run(args, **kwargs):
        assert args[args.index("-l") + 1] == "zh"
        output = Path(args[args.index("-of") + 1]).with_suffix(".json")
        output.write_text(json.dumps({
            "transcription": [{"offsets": {"from": 1200, "to": 2800}, "text": text}],
        }), encoding="utf-8")

    monkeypatch.setattr(whisper_backend.subprocess, "run", run)
    backend = whisper_backend.WhisperBackend(tmp_path / "model.bin")
    if not text.strip():
        with pytest.raises(AppError, match="không tìm thấy lời thoại"):
            backend.transcribe(tmp_path / "audio.wav")
    else:
        segment, = backend.transcribe(tmp_path / "audio.wav")
        assert (segment.zh, segment.start_ms, segment.end_ms) == (text, 1200, 2800)
