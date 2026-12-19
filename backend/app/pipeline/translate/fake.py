from collections.abc import Sequence

from .base import Cue, TranslationContext


class FakeTranslator:
    def translate(self, text: str, glossary: dict[str, str], context: TranslationContext | None = None) -> str:
        return "[VI] " + text

    def translate_all(
        self, lines: Sequence[Cue], glossary: dict[str, str], context: TranslationContext | None = None,
    ) -> list[str]:
        return ["[VI] " + line.zh for line in lines]
