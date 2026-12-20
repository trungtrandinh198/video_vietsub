import logging
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from ..errors import AppError

log = logging.getLogger(__name__)
CPU = ("-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p")
APPLE = ("-c:v", "h264_videotoolbox", "-allow_sw", "0", "-q:v", "65", "-pix_fmt", "yuv420p")


def encode(run: Callable[[tuple[str, ...]], None], *, fast: bool, copy_video: bool = False) -> None:
    if fast and (copy_video or sys.platform == "darwin"):
        encoder = ("-c:v", "copy") if copy_video else APPLE
        try:
            run(encoder)
            return
        except AppError as exc:
            if exc.code not in {"RENDER_FAILED", "DUB_FAILED"}:
                raise
            log.warning("Xuất bằng %s lỗi, thử lại bằng CPU: %s", encoder[1], exc)
    run(CPU)


def video_filter(ass: str, mask: dict | None) -> str:
    if mask and mask.get("enabled"):
        y, h = float(mask["y"]), float(mask["height"])
        return (
            f"split[base][region];[region]crop=iw:ih*{h}:0:ih*{y},gblur=sigma=12[blur];"
            f"[base][blur]overlay=0:main_h*{y},ass={ass}"
        )
    return f"ass={ass}"


def build_command(src: str, ass: str, out: str, mask: dict | None, encoder: tuple[str, ...] = CPU) -> list[str]:
    base = ["ffmpeg", "-y", "-v", "error", "-progress", "pipe:1", "-nostats", "-i", src]
    if mask and mask.get("enabled"):
        base += ["-map", "0:v:0", "-map", "0:a?"]
    return base + ["-vf", video_filter(ass, mask), *encoder, "-c:a", "aac", out]


def render(
    job_dir: Path,
    src_name: str,
    duration_ms: int,
    mask: dict | None,
    on_progress: Callable[[int], None] | None = None,
    *, fast: bool = True,
) -> Path:
    """Chạy FFmpeg với cwd là thư mục job để tránh lỗi đường dẫn trong filter."""
    out_tmp = "output.tmp.mp4"

    def run(encoder: tuple[str, ...]) -> None:
        cmd = build_command(src_name, "vi.ass", out_tmp, mask, encoder)
        _run(cmd, job_dir, duration_ms, on_progress)

    encode(run, fast=fast)
    final = job_dir / "output.mp4"
    (job_dir / out_tmp).replace(final)
    return final


def _run(cmd: list[str], job_dir: Path, duration_ms: int, on_progress: Callable[[int], None] | None) -> None:
    try:
        proc = subprocess.Popen(
            cmd, cwd=job_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
        )
    except FileNotFoundError as e:
        raise AppError("FFMPEG_MISSING", "Không tìm thấy FFmpeg trong PATH.", 500) from e
    assert proc.stdout is not None
    for line in proc.stdout:
        if line.startswith("out_time_us=") and duration_ms > 0 and on_progress:
            try:
                us = int(line.split("=")[1])
            except ValueError:
                continue
            on_progress(min(99, round(us / 1000 / duration_ms * 100)))
    err = proc.stderr.read() if proc.stderr else ""
    if proc.wait() != 0:
        raise AppError("RENDER_FAILED", f"Chèn phụ đề lỗi: {err[-300:]}", 500)
