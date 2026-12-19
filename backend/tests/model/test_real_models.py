"""Chạy model thật: pytest -m model
Cần: pip install -r requirements-asr.txt, llama-server đang chạy ở LLM_BASE_URL,
và file tests/model/sample_zh.wav (WAV tiếng Trung 16 kHz do bạn cung cấp)."""
from pathlib import Path

import pytest

from app.config import Settings
from app.pipeline.asr.funasr_backend import FunASRBackend
from app.pipeline.translate.llama_backend import LlamaTranslator

pytestmark = pytest.mark.model
SAMPLE = Path(__file__).parent / "sample_zh.wav"


@pytest.fixture
def sample():
    if not SAMPLE.exists():
        pytest.skip("Thiếu tests/model/sample_zh.wav")
    return SAMPLE


def test_funasr_transcribes(sample, tmp_path):
    wav = tmp_path / "audio.wav"
    wav.write_bytes(sample.read_bytes())
    segs = FunASRBackend(Settings().asr_device).transcribe(wav)
    assert segs and all(s.zh and s.end_ms > s.start_ms for s in segs)


def test_llama_translates():
    out = LlamaTranslator(Settings().llm_base_url).translate("大家好，欢迎收看。", {})
    assert out and "大" not in out  # không còn chữ Hán
