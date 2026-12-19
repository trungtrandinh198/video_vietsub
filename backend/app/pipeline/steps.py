"""Các bước xử lý dựa trên file, dùng chung cho worker và CLI. Bước nào có file kết quả thì bỏ qua."""
import json
import logging
import os
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

from ..config import Settings
from ..errors import AppError
from . import audio, ocr, render, subtitle
from .asr.base import ASRBackend
from .segment import normalize
from .translate.base import Translator, context_for
from .types import DEFAULT_SUBTITLE_BOTTOM_PCT, Segment

log = logging.getLogger(__name__)
Progress = Callable[[int], None]
JOINT_CHUNK = 40


def find_input(job_dir: Path) -> Path:
    found = sorted(p for p in job_dir.glob("input.*") if p.suffix != ".tmp")
    if not found:
        raise FileNotFoundError("Không thấy video gốc")
    return found[0]


def write_json(path: Path, data) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def load_segments(path: Path) -> list[Segment]:
    return [Segment.from_dict(d) for d in json.loads(path.read_text(encoding="utf-8"))]


def do_extract(job_dir: Path) -> None:
    if (job_dir / "audio.wav").exists():
        return
    audio.extract_audio(find_input(job_dir), job_dir / "audio.wav")


def do_asr(job_dir: Path, asr: ASRBackend) -> list[Segment]:
    path = job_dir / "asr.json"
    if path.exists():
        return load_segments(path)
    segs = normalize(asr.transcribe(job_dir / "audio.wav"))
    write_json(path, [s.to_dict() for s in segs])
    return segs


def do_ocr(job_dir: Path, *, allow_empty: bool = False) -> None:
    transcript = job_dir / "ocr_transcript.json"
    tracking = job_dir / "ocr.json"
    if transcript.exists() and tracking.exists():
        return
    src = find_input(job_dir)
    segs, boxes = ocr.scan(src, audio.probe(src)["duration_ms"], allow_empty=allow_empty)
    write_json(tracking, [(start, end, asdict(box)) for start, end, box in boxes])
    write_json(transcript, [s.to_dict() for s in segs])


def uses_subtitle_tracking(options: dict) -> bool:
    return options.get("subtitle_source") == "ocr" and options.get("subtitle_placement") != "normal"


def load_subtitle_tracking(job_dir: Path) -> list[tuple[int, int, ocr.Box]]:
    return [(a, b, ocr.Box(**box)) for a, b, box in json.loads(
        (job_dir / "ocr.json").read_text(encoding="utf-8")
    )]


def do_translate(
    job_dir: Path, translator: Translator, glossary: dict[str, str], on_progress: Progress | None = None,
    *, use_ocr: bool = False, joint: bool = False,
) -> list[Segment]:
    """Dịch rồi lưu dần; chạy lại chỉ dịch câu còn trống.

    joint=True gửi từng khối nhiều câu kèm thời gian để model dịch theo cả đoạn; câu nào model bỏ sót
    hoặc còn chữ Hán thì dịch riêng ở vòng sau.
    """
    path = job_dir / "segments.json"
    segs = load_segments(job_dir / ("ocr_transcript.json" if use_ocr else "asr.json"))
    if path.exists():
        prev = {s.idx: s.vi for s in load_segments(path)}
        for s in segs:
            s.vi = prev.get(s.idx, "")
    translate_all = getattr(translator, "translate_all", None) if joint else None
    if translate_all:
        for start in range(0, len(segs), JOINT_CHUNK):
            chunk = segs[start:start + JOINT_CHUNK]
            if all(s.vi for s in chunk):
                continue
            try:
                results = translate_all(chunk, glossary, context_for(segs, start, size=5))
            except AppError as e:
                if e.code != "TRANSLATE_FAILED":
                    raise
                log.warning("Joint translation failed (%s); translating lines one by one.", e.message)
                results = []
            for s, vi in zip(chunk, results):
                s.vi = s.vi or vi
            write_json(path, [x.to_dict() for x in segs])
            if on_progress:
                on_progress(round(min(start + JOINT_CHUNK, len(segs)) / len(segs) * 90))
    for n, s in enumerate(segs, 1):
        if not s.vi:
            s.vi = translator.translate(s.zh, glossary, context_for(segs, n - 1))
            write_json(path, [x.to_dict() for x in segs])
        if on_progress:
            on_progress(90 + round(n / len(segs) * 10) if translate_all else round(n / len(segs) * 100))
    write_json(path, [s.to_dict() for s in segs])
    return segs


def do_render(
    job_dir: Path, segs: list[Segment], options: dict, settings: Settings, on_progress: Progress | None = None
) -> Path:
    src = find_input(job_dir)
    info = audio.probe(src)
    write_json(job_dir / "segments.json", [s.to_dict() for s in segs])
    (job_dir / "vi.srt").write_text(subtitle.to_srt(segs, settings.max_line_chars), encoding="utf-8")
    use_tracking = uses_subtitle_tracking(options)
    tracked = load_subtitle_tracking(job_dir) if use_tracking else None
    (job_dir / "vi.ass").write_text(
        subtitle.to_ass(segs, info["width"], info["height"], settings.font_name,
                        int(options.get("font_size", 20)), settings.max_line_chars,
                        subtitle_bottom_pct=options.get("subtitle_bottom_pct", DEFAULT_SUBTITLE_BOTTOM_PCT),
                        tracked=tracked),
        encoding="utf-8",
    )
    return render.render(job_dir, src.name, info["duration_ms"], None if use_tracking else options.get("mask"), on_progress)
