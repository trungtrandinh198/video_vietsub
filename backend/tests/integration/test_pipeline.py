import json
import subprocess
import wave

import pytest

from app import cli
from app.errors import AppError
from app.pipeline import audio, render, steps
from app.pipeline.types import Segment


def _probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)["streams"]


def test_i1_extract_audio(media, tmp_path):
    out = tmp_path / "audio.wav"
    audio.extract_audio(media["sample"], out)
    with wave.open(str(out)) as w:
        assert w.getnchannels() == 1 and w.getframerate() == 16000
        assert abs(w.getnframes() / 16000 - 6) < 0.2


def test_i2_silent_video(media, tmp_path):
    with pytest.raises(AppError) as e:
        audio.extract_audio(media["silent"], tmp_path / "a.wav")
    assert e.value.code == "NO_AUDIO"


@pytest.mark.parametrize("mask", [None, {"enabled": True, "y": 0.83, "height": 0.15}])
def test_i3_render(media, tmp_path, mask):
    (tmp_path / "input.mp4").write_bytes(media["sample"].read_bytes())
    from app.config import Settings

    segs = [Segment(0, 0, 2500, "你好", "Xin chào các bạn"), Segment(1, 2500, 5000, "再见", "Hẹn gặp lại")]
    out = steps.do_render(tmp_path, segs, {"font_size": 20, "mask": mask}, Settings())
    streams = _probe(out)
    v = next(s for s in streams if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (320, 240)
    assert any(s["codec_type"] == "audio" for s in streams)
    assert "Xin chào" in (tmp_path / "vi.srt").read_text(encoding="utf-8")


def test_caption_background_matches_preview_without_darkening_logo(tmp_path):
    from app.pipeline.subtitle import to_ass, watermark_event

    ass = to_ass([Segment(0, 0, 1000, "", "Xin chào các bạn")], 320, 240)
    ass += watermark_event("Logo", {"width": 320, "height": 240, "duration_ms": 1000})
    (tmp_path / "vi.ass").write_text(ass, encoding="utf-8")
    frame = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=white:s=320x240",
         "-vf", "ass=vi.ass", "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
        cwd=tmp_path, capture_output=True, check=True,
    ).stdout
    assert min(frame[:320 * 120]) >= 250
    # 60% black over white leaves 40% brightness (102/255).
    assert sum(97 <= pixel <= 107 for pixel in frame[320 * 120:]) > 500


def test_encoder_fallback_and_cpu_override(monkeypatch):
    monkeypatch.setattr(render.sys, "platform", "darwin")
    attempts = []

    def run(encoder):
        attempts.append(encoder[1])
        if encoder[1] != "libx264":
            raise AppError("RENDER_FAILED", "Encoder unavailable")

    render.encode(run, fast=True)
    assert attempts == ["h264_videotoolbox", "libx264"]
    attempts.clear()
    render.encode(run, fast=False, copy_video=True)
    assert attempts == ["libx264"]


def test_render_progress(media, tmp_path):
    (tmp_path / "input.mp4").write_bytes(media["sample"].read_bytes())
    from app.pipeline.subtitle import to_ass

    (tmp_path / "vi.ass").write_text(
        to_ass([Segment(0, 0, 3000, "", "Xin chào")], 320, 240), encoding="utf-8")
    seen = []
    render.render(tmp_path, "input.mp4", 6000, None, seen.append)
    assert (tmp_path / "output.mp4").exists() and not (tmp_path / "output.tmp.mp4").exists()
    assert seen and max(seen) <= 99


def test_i4_cli(media, tmp_path, data_dir, capsys):
    out = tmp_path / "out"
    assert cli.main(["run", str(media["sample"]), "--out", str(out)]) == 0
    assert (out / "vi.srt").exists() and (out / "output.mp4").exists()
    assert "[VI] 大家好" in (out / "vi.srt").read_text(encoding="utf-8")


def test_cli_no_render_and_failure(media, tmp_path, data_dir):
    out = tmp_path / "o2"
    assert cli.main(["run", str(media["sample"]), "--out", str(out), "--no-render"]) == 0
    assert (out / "vi.srt").exists() and not (out / "output.mp4").exists()
    assert cli.main(["run", str(media["silent"]), "--out", str(tmp_path / "o3")]) == 1
    assert cli.main(["run", str(tmp_path / "missing.mp4"), "--out", str(tmp_path / "o4")]) == 1


def test_translate_resume(media, tmp_path, data_dir):
    cli.main(["run", str(media["sample"]), "--out", str(tmp_path / "o"), "--no-render"])
    d = tmp_path / "o"

    class Flaky:
        n = 0

        def translate(self, text, glossary, context=None):
            Flaky.n += 1
            if Flaky.n == 2:
                raise AppError("TRANSLATE_FAILED", "x", 502)
            return "ok " + text

    (d / "segments.json").unlink()
    with pytest.raises(AppError):
        steps.do_translate(d, Flaky(), {})
    partial = steps.load_segments(d / "segments.json")
    assert partial[0].vi.startswith("ok") and partial[1].vi == ""
    Flaky.n = 10
    segs = steps.do_translate(d, Flaky(), {})
    assert Flaky.n == 12 and all(s.vi for s in segs)
