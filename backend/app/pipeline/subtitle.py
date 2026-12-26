"""Hàm thuần: xuất SRT và ASS."""
from .ocr import Box
from .segment import wrap_vi
from .types import DEFAULT_SUBTITLE_BOTTOM_PCT, Segment


def _srt_time(ms: int) -> str:
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, milli = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{milli:03d}"


def _ass_time(ms: int) -> str:
    cs = round(ms / 10)
    h, rem = divmod(cs, 360_000)
    m, rem = divmod(rem, 6000)
    s, c = divmod(rem, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def to_srt(segments: list[Segment], max_chars: int = 42) -> str:
    blocks = []
    n = 0
    for s in segments:
        if s.excluded:
            continue
        lines = wrap_vi(s.vi, max_chars)
        if not lines:
            continue
        n += 1
        blocks.append(f"{n}\n{_srt_time(s.start_ms)} --> {_srt_time(s.end_ms)}\n" + "\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _ass_escape(text: str) -> str:
    return (
        text.replace("\\", "＼").replace("{", "（").replace("}", "）").replace("\r", "").replace("\n", " ")
    )


def watermark_event(text: str, info: dict) -> str:
    text = text.strip()
    if not text:
        return ""
    width, height = info["width"], info["height"]
    size = max(1, round(min(width * 0.038, height * 0.05, width * 0.94 / len(text))))
    return (
        f"Dialogue: 2,0:00:00.00,{_ass_time(info['duration_ms'])},Overlay,,0,{round(width * 0.03)},"
        rf"{round(height * 0.03)},,{{\an9\fs{size}"
        rf"\bord0\shad0\1c&HFFFFFF&\1a&H80&}}{_ass_escape(text)}" + "\n"
    )


def to_ass(
    segments: list[Segment],
    width: int,
    height: int,
    font_name: str = "Arial",
    font_size: int = 20,
    max_chars: int = 42,
    *,
    subtitle_bottom_pct: int = DEFAULT_SUBTITLE_BOTTOM_PCT,
    tracked: list[tuple[int, int, Box]] | None = None,
) -> str:
    # font_size tính theo PlayResY=height
    size = max(8, round(font_size * height / 288))
    margin_v = max(10, round(height * subtitle_bottom_pct / 100))
    head = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        # BorderStyle 3 uses OutlineColour as the box; ASS alpha 0x66 is 60% opaque.
        f"Style: Default,{font_name},{size},&H00FFFFFF,&H000000FF,&H66000000,&H64000000,"
        f"0,0,0,0,100,100,0,0,3,{max(1, round(size / 14))},0,2,20,20,{margin_v},1\n"
        f"Style: Overlay,{font_name},{size},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
        f"0,0,0,0,100,100,0,0,1,0,0,2,20,20,{margin_v},1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = []
    if tracked is not None:
        excluded = [(s.start_ms, s.end_ms) for s in segments if s.excluded]
        visible = []
        for start, end, box in tracked:
            intervals = [(start, end)]
            for a, b in excluded:
                intervals = [(left, right) for x, y in intervals
                             for left, right in ((x, min(y, a)), (max(x, b), y)) if left < right]
            visible.extend((a, b, box) for a, b in intervals)
        lines = _tracked_dialogue([s for s in segments if not s.excluded], visible, width, height, max_chars)
        return head + "\n".join(lines) + ("\n" if lines else "")
    for s in segments:
        if s.excluded:
            continue
        parts = wrap_vi(s.vi, max_chars)
        if not parts:
            continue
        text = "\\N".join(_ass_escape(p) for p in parts)
        lines.append(f"Dialogue: 0,{_ass_time(s.start_ms)},{_ass_time(s.end_ms)},Default,,0,0,0,,{text}")
    return head + "\n".join(lines) + ("\n" if lines else "")


def _tracked_dialogue(
    segments: list[Segment], tracked: list[tuple[int, int, Box]], width: int, height: int, max_chars: int
) -> list[str]:
    lines = []
    centers = []
    for start, end, box in tracked:
        left = max(0, round((box.x - 0.015) * width))
        top = max(0, round((box.y - 0.015) * height))
        right = min(width, round((box.x + box.width + 0.015) * width))
        bottom = min(height, round((box.y + box.height + 0.015) * height))
        w, h = right - left, bottom - top
        lines.append(
            f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Overlay,,0,0,0,,"
            rf"{{\an7\pos({left},{top})\bord0\shad0\1c&H000000&\p1}}m 0 0 l {w} 0 {w} {h} 0 {h}{{\p0}}"
        )
        x = round(min(0.75, max(0.25, box.x + box.width / 2)) * width)
        y = round(min(0.9, box.y + box.height / 2) * height)
        centers.append((start, end, x, y))

    def caption(start: int, end: int, text: str) -> str:
        return f"Dialogue: 1,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{text}"

    cursor = 0
    for seg in segments:
        text = "\\N".join(_ass_escape(p) for p in wrap_vi(seg.vi, max_chars))
        if not text:
            continue
        while cursor < len(centers) and centers[cursor][1] <= seg.start_ms:
            cursor += 1
        next_start = seg.start_ms
        for i in range(cursor, len(centers)):
            start, end, x, y = centers[i]
            if start >= seg.end_ms:
                break
            a, b = max(start, seg.start_ms), min(end, seg.end_ms)
            if next_start < a:
                lines.append(caption(next_start, a, text))
            lines.append(caption(a, b, rf"{{\an5\pos({x},{y})}}{text}"))
            next_start = b
        if next_start < seg.end_ms:
            lines.append(caption(next_start, seg.end_ms, text))
    return lines
