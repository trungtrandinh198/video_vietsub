import json
import subprocess
from pathlib import Path

from ..errors import AppError


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    except FileNotFoundError as e:
        raise AppError("FFMPEG_MISSING", "Không tìm thấy FFmpeg trong PATH.", 500) from e


def probe(path: Path) -> dict:
    r = _run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]
    )
    if r.returncode != 0:
        raise AppError("BAD_VIDEO", "File không phải video hợp lệ.", 400)
    info = json.loads(r.stdout or "{}")
    streams = info.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise AppError("BAD_VIDEO", "File không có luồng hình ảnh.", 400)
    duration = float(info.get("format", {}).get("duration") or video.get("duration") or 0)
    return {
        "duration_ms": round(duration * 1000),
        "width": int(video["width"]),
        "height": int(video["height"]),
        "copy_h264": video.get("codec_name") == "h264" and video.get("pix_fmt") == "yuv420p",
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
    }


def extract_audio(src: Path, dst: Path) -> None:
    if not probe(src)["has_audio"]:
        raise AppError("NO_AUDIO", "Video không có âm thanh.", 422)
    tmp = dst.with_name(dst.stem + ".tmp.wav")
    r = _run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000",
         "-c:a", "pcm_s16le", str(tmp)]
    )
    if r.returncode != 0:
        raise AppError("EXTRACT_FAILED", f"Tách âm thanh lỗi: {r.stderr[-300:]}", 500)
    tmp.replace(dst)
