from ..config import Settings
from .asr.base import ASRBackend
from .asr.fake import FakeASR
from .translate.base import Translator
from .translate.fake import FakeTranslator


def make_asr(s: Settings) -> ASRBackend:
    if s.asr_backend == "whisper":
        from .asr.whisper_backend import WhisperBackend

        return WhisperBackend(s.whisper_model_path)
    if s.asr_backend == "funasr":
        from .asr.funasr_backend import FunASRBackend

        return FunASRBackend(s.asr_device)
    return FakeASR()


def make_translator(s: Settings) -> Translator:
    if s.translate_backend == "translategemma":
        from .translate.llama_backend import TranslateGemmaTranslator

        return TranslateGemmaTranslator(s.llm_base_url)
    if s.translate_backend == "llama":
        from .translate.llama_backend import LlamaTranslator

        return LlamaTranslator(s.llm_base_url)
    return FakeTranslator()
