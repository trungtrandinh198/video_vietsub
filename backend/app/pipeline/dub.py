import hashlib
import json
import logging
import os
import subprocess
import sys
import wave
from collections import deque
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from ..config import Settings
from ..errors import AppError
from . import audio, render, steps, subtitle
from .types import Segment, contains_han
from .vieneu_cloud import SrtPlacement, VieNeuCloud

log = logging.getLogger(__name__)

DUB_OUTPUT = "dubbed.mp4"
DUB_REPORT = "dub_report.json"
DUB_CACHE = "dub_cache"
MIN_SPEED, MAX_SPEED = 1.0, 3.0
BACKGROUND_FILE = "background.wav"
BACKGROUNDS = ("separate", "duck", "none")
DEFAULT_BACKGROUND = "separate"
DEFAULT_BACKGROUND_VOLUME = 25
DUCK_FADE_S = 0.15
DUB_VOICES = {
    "Thiện Minh": "Nam miền Bắc · kể chuyện",
    "Trúc Ly": "Nữ miền Bắc · tự nhiên",
    "Quang Sơn": "Nam miền Trung · tự nhiên",
    "Ngọc Trân": "Nữ miền Trung · tự nhiên",
    "Thái Sơn": "Nam miền Nam · kể chuyện",
    "Thục Đoan": "Nữ miền Nam · kể chuyện",
    "Adam": "Miền Nam · VieNeu v3",
    "Minh Triết": "Miền Nam · VieNeu v3",
    "Mỹ Duyên": "Miền Nam · VieNeu v3",
    "Đức Trí": "Miền Nam · VieNeu v3",
    "Kim Thanh": "Miền Nam · VieNeu v3",
    "Thùy Dung": "Miền Nam · VieNeu v3",
}
DEFAULT_VOICE = "Thiện Minh"
RATE = 48_000


def tts_cache() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "models" / "vieneu"


def synthesize(work: Path, lines: list[Segment], voice: str, on_progress: Callable[[int], None]) -> None:
    project = Path(__file__).resolve().parents[2]
    manifest = work / "lines.json"
    manifest.write_text(json.dumps([line.vi.strip() for line in lines], ensure_ascii=False), encoding="utf-8")
    command = [
        "uv", "run", "--no-project", "--python", "3.12", "--with-requirements",
        str(project / "requirements-tts.txt"), "python", "-P", str(Path(__file__).with_name("tts_worker.py")),
        str(manifest), voice,
    ]
    cache = tts_cache()
    env = {**os.environ, "HF_HOME": str(cache), "HF_HUB_CACHE": str(cache / "hub"),
           "HF_XET_CACHE": str(cache / "xet"), "HF_HUB_DISABLE_TELEMETRY": "1"}
    tail: deque[str] = deque(maxlen=12)
    empty_row: int | None = None
    try:
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace", env=env) as proc:
            assert proc.stdout is not None
            for line in proc.stdout:
                marker, _, count = line.strip().partition(" ")
                if marker in ("TTS_PROGRESS", "TTS_EMPTY") and count.isascii() and count.isdigit():
                    number = int(count)
                    if marker == "TTS_EMPTY" and 1 <= number <= len(lines):
                        empty_row = lines[number - 1].idx + 1
                    elif marker == "TTS_PROGRESS":
                        on_progress(min(70, round(70 * number / len(lines))))
                else:
                    tail.append(line.rstrip())
            if proc.wait() != 0:
                if empty_row is not None:
                    raise AppError(
                        "TTS_EMPTY", f"VieNeu không đọc được dòng {empty_row}. Hãy sửa câu rồi lồng tiếng lại.", 422,
                    )
                log.error("VieNeu subprocess failed:\n%s", "\n".join(tail))
                reason = next((line for line in reversed(tail) if line), "không có thông tin lỗi")
                raise AppError("TTS_FAILED", f"VieNeu không tạo được giọng: {reason[-400:]}", 500)
    except FileNotFoundError as e:
        raise AppError("TTS_UNAVAILABLE", "Lồng tiếng cần uv. Hãy chạy ./start.sh --models hoặc cài uv.", 500) from e


def _separate(src: Path, job_dir: Path, work: Path) -> Path:
    """Tách nhạc nền + tiếng động (bỏ giọng nói) bằng Demucs; mỗi video chỉ tách một lần."""
    background = job_dir / BACKGROUND_FILE
    if background.is_file():
        return background
    project = Path(__file__).resolve().parents[2]
    mix = work / "mix.wav"
    _ffmpeg(["-i", str(src), "-vn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(mix)])
    out = work / BACKGROUND_FILE
    command = [
        "uv", "run", "--no-project", "--python", "3.12", "--with-requirements",
        str(project / "requirements-separate.txt"), "python", "-P",
        str(Path(__file__).with_name("separate_worker.py")), str(mix), str(out),
    ]
    env = {**os.environ, "TORCH_HOME": str(project / "data" / "models" / "demucs")}
    try:
        result = subprocess.run(command, check=False, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", env=env)
    except FileNotFoundError as e:
        raise AppError("SEPARATE_UNAVAILABLE", "Tách nhạc nền cần uv.", 500) from e
    if result.returncode != 0 or not out.is_file():
        log.error("Demucs failed:\n%s", result.stdout[-2000:] + result.stderr[-2000:])
        reason = next((line for line in reversed((result.stderr or result.stdout).splitlines()) if line.strip()), "")
        raise AppError("SEPARATE_FAILED", f"Demucs lỗi: {reason[-200:]}", 500)
    os.replace(out, background)
    return background


def _speech_intervals(report: list[dict], duration_s: float) -> list[tuple[float, float]]:
    spans = sorted((r["start_ms"] / 1000, min(duration_s, (r["start_ms"] + r["voice_ms"]) / 1000)) for r in report)
    merged: list[tuple[float, float]] = []
    for a, b in spans:
        if b <= a:
            continue
        if merged and a - merged[-1][1] < 2 * DUCK_FADE_S + 0.1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def duck_expression(intervals: list[tuple[float, float]], level: float, fade: float = DUCK_FADE_S) -> str:
    """Hệ số âm lượng theo thời gian: 1 khi im lặng, `level` khi có lời, chuyển mượt trong `fade` giây."""
    if not intervals:
        return "1"
    # Các khoảng đã gộp cách nhau > 2*fade nên các "bướu" không chồng nhau và cộng lại không quá 1.
    bumps = "+".join(f"clip((t-{a - fade:.3f})/{fade},0,1)*clip(({b + fade:.3f}-t)/{fade},0,1)"
                     for a, b in intervals)
    return f"1-{1 - level:.3f}*({bumps})"


def _ffmpeg(args: list[str], *, cwd: Path | None = None) -> bytes:
    try:
        result = subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", *args],
                                capture_output=True, check=True, cwd=cwd)
    except FileNotFoundError as e:
        raise AppError("FFMPEG_MISSING", "Không tìm thấy FFmpeg trong PATH.", 500) from e
    except subprocess.CalledProcessError as e:
        raise AppError("DUB_FAILED", f"Ghép lồng tiếng lỗi: {e.stderr.decode(errors='replace')[-300:]}", 500) from e
    return result.stdout


def _clip_pcm(path: Path, speed: float, idx: int) -> tuple[bytes, int]:
    """PCM 16-bit mono ở tốc độ đã chọn và độ dài khi đọc tự nhiên (số mẫu)."""
    with wave.open(str(path), "rb") as clip:
        natural = round(clip.getnframes() * RATE / clip.getframerate())
    args = ["-i", str(path)]
    if speed != 1:
        args += ["-af", f"atempo={speed:.5f}"]
    pcm = _ffmpeg([*args, "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"])
    if not pcm:
        raise AppError("TTS_FAILED", f"Giọng ở dòng {idx + 1} không có âm thanh.", 500)
    return pcm, natural


def _mix(track: bytearray, start: int, pcm: bytes, written_until: int) -> int:
    """Chèn câu đọc vào track; phần đè lên câu trước được cộng (không cắt lời)."""
    n = min(len(pcm) // 2, len(track) // 2 - start)
    if n <= 0:
        return written_until
    overlap = max(0, min(written_until, start + n) - start)
    if overlap:
        dst, src = memoryview(track).cast("h"), memoryview(pcm).cast("h")
        for k in range(overlap):
            v = dst[start + k] + src[k]
            dst[start + k] = min(32767, max(v, -32768))
        dst.release()
        src.release()
    track[(start + overlap) * 2:(start + n) * 2] = pcm[overlap * 2:n * 2]
    return max(written_until, start + n)


def _voice_key(voice: str, text: str) -> str:
    return hashlib.sha1(f"{voice}\n{text.strip()}".encode()).hexdigest()


def _synthesize_cached(
    cache: Path, work: Path, lines: list[Segment], voice: str, on_progress: Callable[[int], None],
    cloud: VieNeuCloud | None = None,
) -> list[Path]:
    """Chỉ tạo giọng cho câu chưa có trong cache; đổi tốc độ rồi lồng lại không cần chạy TTS."""
    if cloud:
        cache = cache / "vieneu-v4"
    cache.mkdir(parents=True, exist_ok=True)
    paths = [cache / f"{_voice_key(voice, line.vi)}.wav" for line in lines]
    missing: dict[Path, Segment] = {}
    for path, line in zip(paths, lines):
        if not path.is_file():
            missing.setdefault(path, line)
    if missing and cloud:
        with cloud.client() as client:
            for i, (path, line) in enumerate(missing.items(), 1):
                clip = work / "cloud.wav"
                cloud.speak(client, line.vi, voice, clip)
                os.replace(clip, path)
                on_progress(round(70 * i / len(missing)))
    elif missing:
        synthesize(work, list(missing.values()), voice, on_progress)
        for i, path in enumerate(missing):
            os.replace(work / f"line-{i}.wav", path)
    on_progress(70)
    return paths


def _spoken_segments(segments: list[Segment]) -> list[Segment]:
    spoken = []
    untranslated = []
    for seg in segments:
        if seg.excluded:
            continue
        if contains_han(seg.vi):
            untranslated.append(seg.idx + 1)
        elif any(c.isalpha() or c.isdecimal() for c in seg.vi):
            spoken.append(seg)
    if untranslated:
        rows = ", ".join(str(idx) for idx in untranslated[:10])
        more = f" và {len(untranslated) - 10} dòng khác" if len(untranslated) > 10 else ""
        raise AppError(
            "DUB_UNTRANSLATED",
            f"Cột Tiếng Việt còn chữ Hán ở dòng {rows}{more}. Hãy dịch các dòng này, "
            "hoặc để trống nếu không cần đọc, rồi chọn Xuất & tải MP4.",
            422,
        )
    if not spoken:
        raise AppError("NO_DUB_TEXT", "Không có phụ đề tiếng Việt để tạo giọng.", 422)
    return spoken


def _srt_track(cache: Path, work: Path, lines: list[Segment], voice: str, voice_id: str,
               cloud: VieNeuCloud) -> tuple[Path, list[dict]]:
    chars = sum(len(" ".join(line.vi.split())) for line in lines)
    if chars > 50_000:
        raise AppError("SRT_LIMIT", "VieNeu SRT chỉ nhận tối đa 50.000 ký tự. Hãy chọn Từng câu.", 422)
    content = subtitle.to_srt(lines, max_chars=50_000).encode()
    if len(content) > 10_000_000:
        raise AppError("SRT_LIMIT", "Tệp SRT vượt 10 MB. Hãy chọn Từng câu.", 422)
    folder = cache / "vieneu-v4-srt" / _voice_key(voice_id, content.decode())
    if folder.is_dir():
        data = json.loads((folder / "placements.json").read_text(encoding="utf-8"))
        placements = [SrtPlacement.model_validate(p) for p in data]
    else:
        staging = work / "srt"
        staging.mkdir()
        placements = cloud.speak_srt(content, voice_id, [s.start_ms for s in lines], staging / "voice.wav")
        (staging / "placements.json").write_text(json.dumps([p.model_dump() for p in placements]), encoding="utf-8")
        folder.parent.mkdir(parents=True, exist_ok=True)
        staging.replace(folder)
    report = [
        {"idx": line.idx, "vi": line.vi, "voice": voice, "speed": p.speed, "start_ms": p.actualStartMs,
         "slot_ms": p.windowMs, "natural_ms": round(p.durationMs * p.speed), "voice_ms": p.durationMs,
         "delay_ms": p.actualStartMs - p.scheduledStartMs}
        for line, p in zip(lines, placements, strict=True)
    ]
    return folder / "voice.wav", report


def render_dub(
    src: Path, segments: list[Segment], voice: str, on_progress: Callable[[int], None],
    speeds: dict[int, float] | None = None, background: str = DEFAULT_BACKGROUND,
    background_volume: int = DEFAULT_BACKGROUND_VOLUME,
    *, options: dict, settings: Settings, fast: bool = True,
    cloud: VieNeuCloud | None = None,
) -> Path:
    """Ghép track SRT đã căn thời gian hoặc tạo từng câu theo tốc độ riêng."""
    if sys.byteorder != "little":
        raise AppError("DUB_FAILED", "Ghép lồng tiếng cần máy little-endian.", 500)
    src = src.resolve()
    speeds = speeds or {}
    spoken = _spoken_segments(segments)
    info = audio.probe(src)
    ass, mask = steps.video_overlay(src.parent, segments, options, settings, info)
    duration_ms = info["duration_ms"]
    total_samples = round(duration_ms * RATE / 1000)
    report = []
    with TemporaryDirectory(prefix="dub-", dir=src.parent) as tmp:
        work = Path(tmp)
        cache = src.parent / DUB_CACHE
        if cloud and options.get("dub_srt_voice"):
            voice_track, report = _srt_track(cache, work, spoken, voice, options["dub_srt_voice"], cloud)
            on_progress(90)
        else:
            clips = _synthesize_cached(cache, work, spoken, voice, on_progress, cloud)
            track = bytearray(total_samples * 2)
            written_until = 0
            for i, (seg, clip) in enumerate(zip(spoken, clips)):
                start = min(total_samples, round(seg.start_ms * RATE / 1000))
                end = round(spoken[i + 1].start_ms * RATE / 1000) if i + 1 < len(spoken) else total_samples
                speed = speeds.get(seg.idx) or MIN_SPEED
                pcm, natural = _clip_pcm(clip, speed, seg.idx)
                written_until = _mix(track, start, pcm, written_until)
                report.append({
                    "idx": seg.idx, "vi": seg.vi, "voice": voice, "speed": speed,
                    "start_ms": round(start * 1000 / RATE),
                    "slot_ms": round(max(0, min(end, total_samples) - start) * 1000 / RATE),
                    "natural_ms": round(natural * 1000 / RATE), "voice_ms": round(len(pcm) / 2 * 1000 / RATE),
                })
                on_progress(70 + round(20 * (i + 1) / len(spoken)))
            voice_track = work / "voice.wav"
            with wave.open(str(voice_track), "wb") as out:
                out.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                out.writeframes(track)
        used, note = background if info["has_audio"] else "none", None
        if used == "separate":
            try:
                bed = _separate(src, src.parent, work)
            except AppError as e:
                log.warning("Background separation failed (%s); keeping the original audio ducked.", e.message)
                used, note = "duck", f"Không tách được nhạc nền ({e.message}). Đã giữ âm thanh gốc và giảm khi có lời."
        on_progress(93)
        inputs = ["-i", str(src), "-i", str(voice_track)]
        stereo = "aformat=sample_rates=48000:channel_layouts=stereo"
        voice_filter = stereo
        if cloud and options.get("dub_srt_voice"):
            voice_filter += f",apad,atrim=duration={duration_ms / 1000}"
        if used == "none":
            graph = f"[1:a]{voice_filter}[a]"
        else:
            if used == "separate":
                inputs += ["-i", str(bed)]
            level = duck_expression(_speech_intervals(report, duration_ms / 1000), background_volume / 100)
            graph = (f"[{2 if used == 'separate' else 0}:a]{stereo},volume='{level}':eval=frame[bed];"
                     f"[1:a]{voice_filter}[voice];"
                     "[bed][voice]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95[a]")
        final = src.parent / DUB_OUTPUT
        out_mp4 = work / DUB_OUTPUT
        video_filter = []
        if ass:
            (work / "vi.ass").write_text(ass, encoding="utf-8")
            video_filter = ["-vf", render.video_filter("vi.ass", mask)]

        def mux(encoder: tuple[str, ...]) -> None:
            _ffmpeg([*inputs, "-filter_complex", graph, "-map", "0:v:0", "-map", "[a]", *video_filter,
                     *encoder, "-c:a", "aac", "-movflags", "+faststart", str(out_mp4)], cwd=work)

        render.encode(mux, fast=fast, copy_video=not ass and info["copy_h264"])
        out_mp4.replace(final)
    summary = {"voice": voice, "background": background, "background_volume": background_volume,
               "background_used": used, "background_note": note, "lines": report}
    (src.parent / DUB_REPORT).write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    return final


def load_report(job_dir: Path) -> dict:
    try:
        return json.loads((job_dir / DUB_REPORT).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"voice": None, "background": None, "background_volume": None, "background_used": None,
                "background_note": None, "lines": []}
