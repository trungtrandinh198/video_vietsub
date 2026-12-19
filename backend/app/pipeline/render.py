import subprocess
from collections.abc import Callable
from pathlib import Path

from ..errors import AppError


def build_command(src: str, ass: str, out: str, mask: dict | None) -> list[str]:
    base = ["ffmpeg", "-y", "-v", "error", "-progress", "pipe:1", "-nostats", "-i", src]
    if mask and mask.get("enabled"):
        y, h = float(mask["y"]), float(mask["height"])
        fc = (
            f"[0:v]split[a][b];[b]crop=iw:ih*{h}:0:ih*{y},gblur=sigma=12[c];"
            f"[a][c]overlay=0:main_h*{y},ass={ass}[v]"
        )
        return base + ["-filter_complex", fc, "-map", "[v]", "-map", "0:a?",
                       "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", out]
    return base + ["-vf", f"ass={ass}", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
                   "-c:a", "aac", out]


def render(
    job_dir: Path,
    src_name: str,
    duration_ms: int,
    mask: dict | None,
    on_progress: Callable[[int], None] | None = None,
) -> Path:
    """Chạy FFmpeg với cwd là thư mục job để tránh lỗi đường dẫn trong filter."""
    out_tmp = "output.tmp.mp4"
    cmd = build_command(src_name, "vi.ass", out_tmp, mask)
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
    final = job_dir / "output.mp4"
    (job_dir / out_tmp).replace(final)
    return final
