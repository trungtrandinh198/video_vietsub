import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from tempfile import TemporaryFile

from ..errors import AppError
from .types import Segment

FPS = 5
FRAME_MS = 1000 // FPS
HAN = re.compile(r"[\u3400-\u9fff]")


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True)
class Detection:
    text: str
    box: Box


def subtitle_in_frame(items: list[Detection]) -> Detection | None:
    candidates = [item for item in items if HAN.search(item.text)
                  and 0.15 <= item.box.x + item.box.width / 2 <= 0.85]
    if not candidates:
        return None
    main = max(candidates, key=lambda item: item.box.width)
    m = main.box
    lines = sorted(
        (item for item in candidates
         if abs(item.box.y - m.y) <= 2 * max(item.box.height, m.height)
         and min(m.x + m.width, item.box.x + item.box.width) > max(m.x, item.box.x)),
        key=lambda item: item.box.y,
    )
    x, y = min(item.box.x for item in lines), min(item.box.y for item in lines)
    right = max(item.box.x + item.box.width for item in lines)
    bottom = max(item.box.y + item.box.height for item in lines)
    return Detection(" ".join(item.text for item in lines), Box(x, y, right - x, bottom - y))


def _caption_key(text: str) -> str:
    return re.sub(r"\W+", "", text)


SIMILARITY = 0.5
MIN_FUZZY_HAN = 4


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _same_caption(a: str, b: str) -> bool:
    if a == b:
        return True
    # Very short lines (e.g. 我爱你/我恨你) are too easy to confuse, so they must match exactly.
    if min(len(HAN.findall(a)), len(HAN.findall(b))) < MIN_FUZZY_HAN:
        return False
    return _similarity(a, b) >= SIMILARITY


def _merge_ocr_variants(segments: list[Segment]) -> list[Segment]:
    """Gộp các dòng OCR liền nhau giống nhau từ 50%; dịch bản giống các bản khác nhất."""
    groups: list[list[Segment]] = []
    for seg in segments:
        key = _caption_key(seg.zh)
        if groups:
            group = groups[-1]
            # OCR often misses 2-3 samples of a long line; short lines may really repeat.
            max_gap = 3 * FRAME_MS if len(HAN.findall(key)) >= MIN_FUZZY_HAN else FRAME_MS
            if (seg.start_ms - group[-1].end_ms <= max_gap
                    and any(_same_caption(key, _caption_key(g.zh)) for g in group)):
                group.append(seg)
                continue
        groups.append([seg])

    merged = []
    for group in groups:
        shown: dict[str, list] = {}
        for seg in group:
            variant = shown.setdefault(_caption_key(seg.zh), [0, seg.zh])
            variant[0] += seg.end_ms - seg.start_ms

        def score(key: str, shown: dict[str, list] = shown) -> tuple[float, int]:
            closeness = sum(ms * _similarity(key, other) for other, (ms, _) in shown.items())
            return closeness, shown[key][0]

        text = shown[max(shown, key=score)][1]
        merged.append(Segment(len(merged), group[0].start_ms, group[-1].end_ms, text))
    return merged


def merge_detections(
    hits: Iterable[Detection | None], duration_ms: int,
) -> tuple[list[Segment], list[tuple[int, int, Box]]]:
    segments: list[Segment] = []
    positions: list[tuple[int, int, Box]] = []
    prev_key = ""
    for seq, hit in enumerate(hits):
        start, end = seq * FRAME_MS, min((seq + 1) * FRAME_MS, duration_ms)
        if end <= start:
            break
        if hit is None:
            continue
        key = _caption_key(hit.text)
        if segments and prev_key == key and start - segments[-1].end_ms <= FRAME_MS:
            previous_end = segments[-1].end_ms
            if previous_end < start:
                positions.append((previous_end, start, positions[-1][2]))
            segments[-1].end_ms = end
        else:
            segments.append(Segment(len(segments), start, end, hit.text))
        prev_key = key
        positions.append((start, end, hit.box))
    return _merge_ocr_variants(segments), positions


def _read_detection(row: bytes) -> Detection | None:
    return subtitle_in_frame([
        Detection(d["text"], Box(d["x"], d["y"], d["width"], d["height"])) for d in json.loads(row)
    ])


def _windows_ocr_command() -> tuple[list[str], dict[str, str]]:
    executable = shutil.which("tesseract")
    if not executable:
        default = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tesseract.exe"
        if default.is_file():
            executable = str(default)
    if not executable:
        raise AppError(
            "OCR_UNAVAILABLE",
            "OCR trên Windows cần Tesseract OCR. Hãy cài Tesseract và dữ liệu tiếng Trung theo README.",
            422,
        )
    environment = os.environ.copy()
    data_dirs = []
    if environment.get("TESSDATA_PREFIX"):
        data_dirs.append(Path(environment["TESSDATA_PREFIX"]))
    if environment.get("LOCALAPPDATA"):
        data_dirs.append(Path(environment["LOCALAPPDATA"]) / "Tesseract-OCR" / "tessdata")
    data_dirs.extend((
        Path(executable).resolve().parent / "tessdata",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR" / "tessdata",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Tesseract-OCR" / "tessdata",
    ))
    candidates = []
    seen = set()
    for data_dir in data_dirs:
        key = str(data_dir).casefold()
        if data_dir.is_dir() and key not in seen:
            seen.add(key)
            candidates.append(data_dir)
    if not candidates:
        candidates.append(None)

    failed_to_list = False
    readable_listing = False
    for data_dir in candidates:
        env = environment.copy()
        if data_dir is not None:
            env["TESSDATA_PREFIX"] = str(data_dir)
        try:
            result = subprocess.run(
                [executable, "--list-langs"], capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=30, check=False, env=env,
            )
        except (OSError, subprocess.TimeoutExpired) as e:
            raise AppError("OCR_UNAVAILABLE", "Không thể chạy Tesseract OCR. Hãy kiểm tra cài đặt.", 422) from e
        if result.returncode:
            failed_to_list = True
            continue
        readable_listing = True
        available = set(result.stdout.splitlines())
        languages = [lang for lang in ("chi_sim", "chi_tra") if lang in available]
        if languages:
            return [
                sys.executable, str(Path(__file__).with_name("tesseract_ocr.py")), executable,
                "+".join(languages),
            ], env
    if failed_to_list and not readable_listing:
        raise AppError("OCR_UNAVAILABLE", "Không thể đọc danh sách ngôn ngữ Tesseract OCR.", 422)
    raise AppError(
        "OCR_UNAVAILABLE",
        "Tesseract chưa có dữ liệu tiếng Trung (chi_sim hoặc chi_tra). Hãy cài theo README.",
        422,
    )


def scan(src: Path, duration_ms: int, *, allow_empty: bool = False) -> tuple[list[Segment], list[tuple[int, int, Box]]]:
    ocr_environment = None
    if sys.platform == "darwin":
        ocr_command = ["swift", str(Path(__file__).with_name("vision_ocr.swift"))]
    elif sys.platform == "win32":
        ocr_command, ocr_environment = _windows_ocr_command()
    else:
        raise AppError("OCR_UNAVAILABLE", "OCR phụ đề hiện hỗ trợ macOS và Windows.", 422)

    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(src), "-map", "0:v:0",
               "-vf", f"fps={FPS}:start_time=0:round=up,scale=w='min(iw,1280)':h=-1",
               "-pix_fmt", "rgb24", "-c:v", "ppm", "-f", "image2pipe", "pipe:1"]
    try:
        with TemporaryFile() as ffmpeg_errors, TemporaryFile() as vision_errors, TemporaryFile() as result:
            with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=ffmpeg_errors) as frames:
                try:
                    assert frames.stdout is not None
                    with subprocess.Popen(ocr_command,
                                          stdin=frames.stdout, stdout=result, stderr=vision_errors,
                                          env=ocr_environment) as vision:
                        frames.stdout.close()
                        vision_code = vision.wait()
                finally:
                    frames.stdout.close()
                for code, errors in ((vision_code, vision_errors), (frames.wait(), ffmpeg_errors)):
                    if code:
                        errors.seek(0)
                        detail = errors.read(4096).decode("utf-8", errors="replace").strip()
                        raise AppError("OCR_FAILED", f"Không đọc được chữ trên video: {detail}", 500)
            result.seek(0)
            segments, positions = merge_detections(map(_read_detection, result), duration_ms)
    except FileNotFoundError as e:
        message = ("OCR cần FFmpeg và Swift (Xcode Command Line Tools)." if sys.platform == "darwin"
                   else "OCR cần FFmpeg và Tesseract OCR.")
        raise AppError("OCR_UNAVAILABLE", message, 500) from e

    if not segments and not allow_empty:
        raise AppError("NO_SUBTITLES", "Không tìm thấy phụ đề tiếng Trung ở nửa dưới video.", 422)
    return segments, positions
