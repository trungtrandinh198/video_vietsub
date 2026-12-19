"""Hàm thuần: chuẩn hóa, tách câu và ngắt dòng."""
import re

from .types import Segment

MAX_ZH_CHARS = 30
MIN_DURATION_MS = 800
_SPLIT_RE = re.compile(r"(?<=[。！？，；])")


def _split_zh(text: str) -> list[str]:
    parts = [p for p in _SPLIT_RE.split(text) if p]
    out: list[str] = []
    buf = ""
    for p in parts:
        if buf and len(buf) + len(p) > MAX_ZH_CHARS:
            out.append(buf)
            buf = p
        else:
            buf += p
    if buf:
        out.append(buf)
    # cắt cứng nếu vẫn quá dài (không có dấu câu)
    final: list[str] = []
    for p in out:
        while len(p) > MAX_ZH_CHARS:
            final.append(p[:MAX_ZH_CHARS])
            p = p[MAX_ZH_CHARS:]
        if p:
            final.append(p)
    return final


def _split_long(seg: Segment) -> list[Segment]:
    if len(seg.zh) <= MAX_ZH_CHARS:
        return [seg]
    parts = _split_zh(seg.zh)
    if len(parts) <= 1:
        return [seg]
    total_chars = sum(len(p) for p in parts)
    dur = seg.end_ms - seg.start_ms
    out: list[Segment] = []
    done = 0
    cursor = seg.start_ms
    for i, p in enumerate(parts):
        done += len(p)
        end = seg.end_ms if i == len(parts) - 1 else seg.start_ms + round(dur * done / total_chars)
        out.append(Segment(0, cursor, end, p, ""))
        cursor = end
    return out


def normalize(segments: list[Segment]) -> list[Segment]:
    items = [Segment(s.idx, s.start_ms, s.end_ms, s.zh.strip(), s.vi) for s in segments if s.zh.strip()]
    items.sort(key=lambda s: (s.start_ms, s.end_ms))
    split: list[Segment] = []
    for s in items:
        if s.end_ms <= s.start_ms:
            s.end_ms = s.start_ms + MIN_DURATION_MS
        split.extend(_split_long(s))
    # cắt chồng lấn
    for i in range(len(split) - 1):
        split[i].end_ms = min(split[i].end_ms, split[i + 1].start_ms)
    # kéo dài câu quá ngắn, không đè câu sau
    for i, s in enumerate(split):
        if s.end_ms - s.start_ms < MIN_DURATION_MS:
            limit = split[i + 1].start_ms if i + 1 < len(split) else s.start_ms + MIN_DURATION_MS
            s.end_ms = max(s.end_ms, min(s.start_ms + MIN_DURATION_MS, limit))
    # bỏ câu bị cắt còn độ dài 0
    split = [s for s in split if s.end_ms > s.start_ms]
    for i, s in enumerate(split):
        s.idx = i
    return split


def wrap_vi(text: str, max_chars: int = 42) -> list[str]:
    """Ngắt tối đa 2 dòng, cân nhau, không mất chữ."""
    words = text.split()
    if not words:
        return []
    joined = " ".join(words)
    if len(joined) <= max_chars:
        return [joined]
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        score = (max(len(a), len(b)) > max_chars, abs(len(a) - len(b)))
        if best is None or score < best[0]:
            best = (score, [a, b])
    return best[1]
