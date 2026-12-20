"""Các bước xử lý dựa trên file, dùng chung cho worker và CLI. Bước nào có file kết quả thì bỏ qua."""
import json
import logging
import os
import re
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

from ..config import Settings
from ..errors import AppError
from . import audio, ocr, render, subtitle
from .asr.base import ASRBackend
from .segment import normalize
from .translate.base import Translator, context_for
from .types import DEFAULT_SUBTITLE_BOTTOM_PCT, DEFAULT_WATERMARK, Segment

log = logging.getLogger(__name__)
Progress = Callable[[int], None]
JOINT_CHUNK = 40


def recognition_dir(job_dir: Path, generation: str | None) -> Path:
    if generation is None:
        return job_dir
    if not re.fullmatch(r"[0-9a-f]{32}", generation):
        raise ValueError("Mã nhận dạng không hợp lệ")
    return job_dir / "recognition" / generation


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
    translate_segments(segs, translator, glossary, joint=joint, path=path, on_progress=on_progress)
    write_json(path, [s.to_dict() for s in segs])
    return segs


def translate_joint_chunks(
    segs: list[Segment], translator: Translator, glossary: dict[str, str], *,
    path: Path | None = None, on_progress: Progress | None = None,
) -> bool:
    translate_all = getattr(translator, "translate_all", None)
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
                s.vi = s.vi or vi.strip()
            if path is not None:
                write_json(path, [x.to_dict() for x in segs])
            if on_progress:
                on_progress(round(min(start + JOINT_CHUNK, len(segs)) / len(segs) * 90))
    return bool(translate_all)


def translate_segments(
    segs: list[Segment], translator: Translator, glossary: dict[str, str], *, joint: bool,
    path: Path | None = None, on_progress: Progress | None = None,
) -> None:
    used_joint = joint and translate_joint_chunks(segs, translator, glossary, path=path, on_progress=on_progress)
    for n, s in enumerate(segs, 1):
        if not s.vi:
            s.vi = translator.translate(s.zh, glossary, context_for(segs, n - 1))
            if path is not None:
                write_json(path, [x.to_dict() for x in segs])
        if on_progress:
            on_progress(90 + round(n / len(segs) * 10) if used_joint else round(n / len(segs) * 100))


def video_overlay(job_dir: Path, segs: list[Segment], options: dict, settings: Settings,
                  info: dict) -> tuple[str, dict | None]:
    layers = options.get("render_layers", {})
    captions = layers.get("subtitles", options.get("render_mode") != "dub")
    watermark = options.get("watermark", DEFAULT_WATERMARK) if layers.get("logo", True) else ""
    if not captions and not watermark:
        return "", None
    use_tracking = captions and uses_subtitle_tracking(options)
    tracked = load_subtitle_tracking(recognition_dir(job_dir, options.get("recognition_generation"))) if use_tracking else None
    ass = subtitle.to_ass(
        segs if captions else [], info["width"], info["height"], settings.font_name,
        int(options.get("font_size", 20)), settings.max_line_chars,
        subtitle_bottom_pct=options.get("subtitle_bottom_pct", DEFAULT_SUBTITLE_BOTTOM_PCT),
        tracked=tracked,
    ) + subtitle.watermark_event(watermark, info)
    return ass, options.get("mask") if captions and not use_tracking else None


def do_render(
    job_dir: Path, segs: list[Segment], options: dict, settings: Settings, on_progress: Progress | None = None,
    *, fast: bool = True,
) -> Path:
    src = find_input(job_dir)
    info = audio.probe(src)
    write_json(job_dir / "segments.json", [s.to_dict() for s in segs])
    (job_dir / "vi.srt").write_text(subtitle.to_srt(segs, settings.max_line_chars), encoding="utf-8")
    ass, mask = video_overlay(job_dir, segs, options, settings, info)
    (job_dir / "vi.ass").write_text(ass, encoding="utf-8")
    return render.render(job_dir, src.name, info["duration_ms"], mask, on_progress, fast=fast)
