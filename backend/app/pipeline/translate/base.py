from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class TranslationContext:
    """Các câu đã dịch ngay trước, chỉ để model hiểu mạch hội thoại.

    Không gửi câu tiếp theo: thử với TranslateGemma cho thấy model hay dịch luôn câu đó thay cho câu hiện tại.
    """
    previous: tuple[tuple[str, str], ...] = ()


class Translator(Protocol):
    def translate(self, text: str, glossary: dict[str, str], context: TranslationContext | None = None) -> str: ...


class Cue(Protocol):
    start_ms: int
    end_ms: int
    zh: str


class JointTranslator(Translator, Protocol):
    def translate_all(
        self, lines: Sequence[Cue], glossary: dict[str, str], context: TranslationContext | None = None,
    ) -> list[str]:
        """Dịch nhiều dòng liên tiếp trong một lần; trả "" cho dòng không dịch được để dịch riêng lại."""
        ...


class _Line(Protocol):
    zh: str
    vi: str


def context_for(lines: Sequence[_Line], i: int, size: int = 3) -> TranslationContext:
    return TranslationContext(tuple((x.zh, x.vi) for x in lines[max(0, i - size):i] if x.zh.strip() and x.vi.strip()))
