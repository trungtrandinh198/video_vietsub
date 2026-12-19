import wave
from pathlib import Path

from ..types import Segment

LINES = ["大家好", "欢迎收看", "我们开始吧"]


class FakeASR:
    def transcribe(self, wav: Path) -> list[Segment]:
        with wave.open(str(wav), "rb") as w:
            total_ms = round(w.getnframes() / w.getframerate() * 1000)
        step = total_ms // len(LINES)
        return [Segment(i, i * step, (i + 1) * step, t) for i, t in enumerate(LINES)]
