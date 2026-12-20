import unicodedata
from dataclasses import asdict, dataclass

DEFAULT_SUBTITLE_BOTTOM_PCT = 4
DEFAULT_WATERMARK = "TikTok: @odaydethuong"


def contains_han(text: str) -> bool:
    return any(c == "〇" or unicodedata.name(c, "").startswith(("CJK UNIFIED IDEOGRAPH", "CJK COMPATIBILITY IDEOGRAPH"))
               for c in text)


@dataclass
class Segment:
    idx: int
    start_ms: int
    end_ms: int
    zh: str
    vi: str = ""
    excluded: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Segment":
        return cls(int(d["idx"]), int(d["start_ms"]), int(d["end_ms"]), d["zh"], d.get("vi", ""),
                   d.get("excluded", False))
