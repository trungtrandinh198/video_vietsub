import json
import subprocess
import time
import wave

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select

from app.config import Settings
from app.errors import AppError
from app.main import create_app
from app.models import JobEvent
from app.pipeline import diarization, dub
from app.pipeline.asr.fake import FakeASR
from app.pipeline.ocr import Box
from app.pipeline.translate.base import TranslationContext
from app.pipeline.translate.fake import FakeTranslator
from app.pipeline.types import Segment
from app.schemas import SpeakerTurn
from tests.auth_helpers import login


@pytest.fixture
def ctx(data_dir):
    settings = Settings()
    app = create_app(settings, start_worker=False)
    with TestClient(app) as c:
        login(c)
        yield c, app.state.worker, settings


def upload(c, path, options=None, name="clip.mp4"):
    data = {"options": json.dumps(options)} if options is not None else {}
    with open(path, "rb") as f:
        return c.post("/api/jobs", files={"file": (name, f, "video/mp4")}, data=data)


def drain(worker, n=10):
    for _ in range(n):
        if not worker.run_once():
            return


def test_a1_upload_to_review(ctx, media):
    c, w, _ = ctx
    r = upload(c, media["sample"])
    assert r.status_code == 201
    jid = r.json()["id"]
    assert r.json()["status"] == "queued"
    drain(w)
    assert c.get(f"/api/jobs/{jid}").json()["status"] == "review"
    segs = c.get(f"/api/jobs/{jid}/segments").json()
    assert len(segs) == 3 and segs[0]["vi"] == "[VI] 大家好"
    assert [j["id"] for j in c.get("/api/jobs").json()] == [jid]


def test_a2_edit_render_download(ctx, media):
    c, w, _ = ctx
    jid = upload(c, media["sample"], {"mask": {"enabled": True, "y": 0.8, "height": 0.2}, "font_size": 22}).json()["id"]
    drain(w)
    segs = c.get(f"/api/jobs/{jid}/segments").json()
    segs[0]["vi"] = "Xin chào các bạn"
    r = c.put(f"/api/jobs/{jid}/segments", json=segs)
    assert r.status_code == 200 and r.json()[0]["edited"] is True
    assert c.post(f"/api/jobs/{jid}/render").status_code == 202
    drain(w)
    assert c.get(f"/api/jobs/{jid}").json()["status"] == "done"
    srt = c.get(f"/api/jobs/{jid}/download?type=srt")
    assert "Xin chào các bạn" in srt.content.decode("utf-8")
    mp4 = c.get(f"/api/jobs/{jid}/download?type=mp4")
    assert mp4.status_code == 200 and len(mp4.content) > 1000
    # sửa rồi chèn lại từ trạng thái done
    segs[1]["vi"] = "Lần hai"
    assert c.put(f"/api/jobs/{jid}/segments", json=segs).status_code == 200
    assert c.post(f"/api/jobs/{jid}/render").status_code == 202
    drain(w)
    assert "Lần hai" in c.get(f"/api/jobs/{jid}/download?type=srt").content.decode("utf-8")


def test_exclude_and_edit_timing_for_all_exports(ctx, media, monkeypatch):
    c, worker, settings = ctx
    jid = upload(c, media["sample"]).json()["id"]
    drain(worker)
    url = f"/api/jobs/{jid}"
    rows = c.get(f"{url}/segments").json()
    rows[0].update(start_ms=300, end_ms=1600, vi="Câu giữ")
    rows[1].update(vi="Câu bị loại 汉", excluded=True)
    rows[2]["vi"] = "Câu cuối"

    invalid = [dict(row) for row in rows]
    invalid[0]["end_ms"] = invalid[1]["start_ms"] + 1
    assert c.put(f"{url}/segments", json=invalid).status_code == 422
    invalid = [dict(row) for row in rows]
    invalid[2]["end_ms"] = 9000
    assert c.put(f"{url}/segments", json=invalid).status_code == 422
    assert c.put(f"{url}/segments", json=rows).status_code == 200
    assert c.get(f"{url}/segments").json()[1]["excluded"] is True
    srt = c.get(f"{url}/download?type=srt").text
    assert "00:00:00,300 --> 00:00:01,600" in srt and "Câu bị loại" not in srt

    assert c.post(f"{url}/render").status_code == 202
    drain(worker)
    ass = (settings.data_dir / jid / "vi.ass").read_text()
    assert "Câu giữ" in ass and "Câu bị loại" not in ass

    seen = []

    def fake_synthesize(work, lines, _voice, _progress):
        seen.extend((s.idx, s.start_ms, s.vi) for s in lines)
        for i in range(len(lines)):
            with wave.open(str(work / f"line-{i}.wav"), "wb") as clip:
                clip.setparams((1, 2, dub.RATE, 0, "NONE", "not compressed"))
                clip.writeframes(b"\x10\x20" * (dub.RATE // 5))

    monkeypatch.setattr(dub, "synthesize", fake_synthesize)
    assert c.post(f"{url}/render", params={"mode": "dub", "background": "none"}).status_code == 202
    drain(worker)
    assert seen == [(0, 300, "Câu giữ"), (2, rows[2]["start_ms"], "Câu cuối")]
    assert [r["idx"] for r in c.get(f"{url}/dub-report").json()["lines"]] == [0, 2]
    assert c.get(url).json()["outputs"] == ["mp4", "dub"]

    rows[1]["excluded"] = False
    assert c.put(f"{url}/segments", json=rows).status_code == 200
    assert c.get(url).json()["outputs"] == []
    assert "Câu bị loại" in c.get(f"{url}/download?type=srt").text


def test_character_voices_are_saved_and_used_per_line(ctx, media, monkeypatch):
    c, worker, settings = ctx
    jid = upload(c, media["sample"]).json()["id"]
    drain(worker)
    url = f"/api/jobs/{jid}"
    rows = c.get(f"{url}/segments").json()
    for row, text in zip(rows, ["Xin chào", "Chào bạn", "Tạm biệt"]):
        row["vi"] = text
    rows[0]["dub_character"] = "female"
    rows[2]["dub_character"] = "female"
    characters = [{"id": "female", "name": "Nhân vật nữ", "voice": "Ngọc Trân"}]
    saved = c.put(f"{url}/character-segments", json={"segments": rows, "characters": characters})
    assert saved.status_code == 200
    assert c.get(url).json()["options"]["dub_characters"] == characters
    assert [row["dub_character"] for row in c.get(f"{url}/segments").json()] == ["female", None, "female"]
    assert c.put(f"{url}/character-segments", json={"segments": rows, "characters": []}).status_code == 422
    assert c.get(url).json()["options"]["dub_characters"] == characters
    invalid = [{**characters[0], "voice": "Không tồn tại"}]
    assert c.put(f"{url}/character-segments", json={"segments": rows, "characters": invalid}).status_code == 422

    calls = []

    def fake_synthesize(work, lines, voice, _progress):
        calls.append((voice, [line.vi for line in lines]))
        for i in range(len(lines)):
            with wave.open(str(work / f"line-{i}.wav"), "wb") as clip:
                clip.setparams((1, 2, dub.RATE, 0, "NONE", "not compressed"))
                clip.writeframes(b"\x10\x20" * (dub.RATE // 5))

    monkeypatch.setattr(dub, "synthesize", fake_synthesize)
    assert c.post(f"{url}/render", params={"mode": "dub", "voice": "Thiện Minh", "background": "none"}).status_code == 202
    drain(worker)
    assert calls == [("Ngọc Trân", ["Xin chào", "Tạm biệt"]), ("Thiện Minh", ["Chào bạn"])]
    assert [line["voice"] for line in c.get(f"{url}/dub-report").json()["lines"]] == [
        "Ngọc Trân", "Thiện Minh", "Ngọc Trân",
    ]

    subtitle = settings.data_dir / jid / "output.mp4"
    subtitle.write_bytes(b"existing subtitle output")
    characters[0]["voice"] = "Thiện Minh"
    assert c.put(f"{url}/character-segments", json={"segments": rows, "characters": characters}).status_code == 200
    assert subtitle.is_file()
    assert not (settings.data_dir / jid / dub.DUB_OUTPUT).exists()
    assert c.post(f"{url}/render", params={"mode": "dub", "voice": "Thiện Minh", "background": "none"}).status_code == 202
    drain(worker)
    assert calls[-1] == ("Thiện Minh", ["Xin chào", "Tạm biệt"])
    assert [line["voice"] for line in c.get(f"{url}/dub-report").json()["lines"]] == ["Thiện Minh"] * 3


def test_speaker_suggestions_do_not_change_saved_subtitles(ctx, media, monkeypatch):
    c, worker, settings = ctx
    settings.hf_token = SecretStr("test-secret")
    jid = upload(c, media["sample"]).json()["id"]
    url = f"/api/jobs/{jid}"
    assert c.post(f"{url}/speaker-suggestions").status_code == 409
    drain(worker)
    original = c.get(f"{url}/segments").json()
    seen = []
    monkeypatch.setattr(diarization, "analyze", lambda src, *, hf_token: seen.append((src, hf_token)) or [
        SpeakerTurn(speaker="SPEAKER_00", start_ms=100, end_ms=800),
        SpeakerTurn(speaker="SPEAKER_01", start_ms=1000, end_ms=1800),
    ])
    response = c.post(f"{url}/speaker-suggestions")
    assert response.status_code == 200
    assert [turn["speaker"] for turn in response.json()] == ["SPEAKER_00", "SPEAKER_01"]
    assert seen[0][0].name == "input.mp4"
    assert seen[0][1].get_secret_value() == "test-secret"
    assert c.get(f"{url}/segments").json() == original
    assert "dub_characters" not in c.get(url).json()["options"]
    with worker.model_execution:
        assert c.post(f"{url}/speaker-suggestions").status_code == 409


def test_speaker_analysis_reports_silent_video(ctx, media):
    c, worker, _ = ctx
    jid = upload(c, media["silent"], {"subtitle_source": "ocr"}).json()["id"]
    with worker.db.session() as db:
        from app.models import Job

        db.get(Job, jid).status = "review"
    response = c.post(f"/api/jobs/{jid}/speaker-suggestions")
    assert response.status_code == 422 and response.json()["error"]["code"] == "NO_AUDIO"


def test_video_range(ctx, media):
    c, _, _ = ctx
    jid = upload(c, media["sample"]).json()["id"]
    r = c.get(f"/api/jobs/{jid}/video", headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100


def test_translate_one_row_uses_saved_source_and_glossary_without_overwriting(ctx, media, monkeypatch):
    c, w, _ = ctx
    jid = upload(c, media["sample"]).json()["id"]
    url = f"/api/jobs/{jid}/segments"
    assert c.post(f"{url}/0/translate").status_code == 409
    drain(w)
    original = c.get(url).json()
    assert c.post("/api/glossary", json={"zh": "大家", "vi": "mọi người"}).status_code == 201
    assert c.post(f"{url}/42/translate").status_code == 404
    still_han = c.post(f"{url}/0/translate")
    assert still_han.status_code == 422 and still_han.json()["error"]["code"] == "INCOMPLETE_TRANSLATION"

    def translate(text, terms, context):
        assert text == original[0]["zh"]
        assert terms == {"大家": "mọi người"}
        assert context == TranslationContext()
        return "Xin chào mọi người"

    monkeypatch.setattr(w.translator, "translate", translate)
    res = c.post(f"{url}/0/translate")
    assert res.status_code == 200 and res.json() == {"vi": "Xin chào mọi người"}
    assert c.get(url).json() == original

    seen = []
    monkeypatch.setattr(w.translator, "translate", lambda text, terms, context: seen.append(context) or "Câu hai")
    assert c.post(f"{url}/1/translate").status_code == 200
    assert seen == [TranslationContext(((original[0]["zh"], original[0]["vi"]),))]


def test_dub_voice_retry_and_separate_downloads(ctx, media, monkeypatch):
    c, w, settings = ctx
    jid = upload(c, media["sample"]).json()["id"]
    drain(w)
    url = f"/api/jobs/{jid}"
    calls = []

    def synthesize(work, lines, voice, _progress):
        calls.append((voice, [line.vi for line in lines]))
        for i, line in enumerate(lines):
            with wave.open(str(work / f"line-{i}.wav"), "wb") as clip:
                clip.setparams((1, 2, dub.RATE, 0, "NONE", "not compressed"))
                clip.writeframes(b"\x10\x20" * (dub.RATE * (5 if line.vi.startswith("Dài") else 1) // 5))

    monkeypatch.setattr(dub, "synthesize", synthesize)
    assert "Ngọc Trân" in c.get(url).json()["dub_voices"]
    assert c.post(f"{url}/render", params={"mode": "dub", "voice": "invalid"}).status_code == 422
    segs = c.get(f"{url}/segments").json()
    segs[0].update(start_ms=300, end_ms=550, vi="Còn chữ 汉")
    segs[1].update(start_ms=600, end_ms=1000, vi="Câu sau")
    segs[2]["vi"] = "Tạm biệt"
    assert c.put(f"{url}/segments", json=segs).status_code == 200
    assert c.post(f"{url}/render", params={"mode": "dub", "voice": "Ngọc Trân", "background": "none"}).status_code == 202
    drain(w)
    failed = c.get(url).json()
    assert failed["status"] == "failed" and "DUB_UNTRANSLATED" in failed["error"]
    assert c.get(f"{url}/download?type=dub").status_code == 404

    # Câu dài hơn khung không còn bị chặn: đọc tự nhiên và nói đè lên câu sau.
    segs[0]["vi"] = "Dài hơn khung"
    assert c.put(f"{url}/segments", json=segs).status_code == 200
    assert c.post(f"{url}/retry").status_code == 202
    drain(w)
    assert calls[-1] == ("Ngọc Trân", ["Dài hơn khung", "Câu sau", segs[2]["vi"]])
    assert c.get(url).json()["outputs"] == ["dub"]
    assert c.get(f"{url}/download?type=mp4").status_code == 404
    output = settings.data_dir / jid / dub.DUB_OUTPUT
    pcm = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(output), "-map", "0:a:0", "-ac", "1", "-f", "s16le", "pipe:1",
    ])
    assert not any(pcm[:dub.RATE * 2 // 5])
    assert any(pcm[dub.RATE * 2 * 35 // 100:dub.RATE * 2 * 45 // 100])
    assert c.get(f"{url}/download?type=dub").content == output.read_bytes()
    report = c.get(f"{url}/dub-report").json()
    assert report["voice"] == "Ngọc Trân"
    assert {k: report["lines"][0][k] for k in ("idx", "speed", "slot_ms", "natural_ms", "voice_ms")} == {
        "idx": 0, "speed": 1.0, "slot_ms": 300, "natural_ms": 1000, "voice_ms": 1000,
    }

    segs[0]["dub_speed"] = 2.0
    assert c.put(f"{url}/segments", json=segs).status_code == 200
    assert c.get(url).json()["outputs"] == []
    assert c.post(f"{url}/render", params={"mode": "dub", "voice": "Ngọc Trân"}).status_code == 202
    drain(w)
    assert len(calls) == 1, "đổi tốc độ dùng lại giọng đã tạo, không chạy TTS lại"
    sped_up = c.get(f"{url}/dub-report").json()["lines"][0]
    assert sped_up["speed"] == 2.0 and abs(sped_up["voice_ms"] - 500) <= 30
    assert c.get(f"{url}/segments").json()[0]["dub_speed"] == 2.0

    assert c.post(f"{url}/render").status_code == 202
    drain(w)
    assert c.get(url).json()["outputs"] == ["mp4", "dub"]
    assert c.get(f"{url}/download?type=mp4").content != output.read_bytes()
    assert c.patch(f"{url}/options", json={"subtitle_bottom_pct": 35}).status_code == 200
    assert c.get(url).json()["outputs"] == ["dub"]
    segs[0]["vi"] = "Đã sửa"
    assert c.put(f"{url}/segments", json=segs).status_code == 200
    assert c.get(url).json()["outputs"] == []

    details = c.get(f"{url}/details").json()
    events = list(reversed(details["events"]))
    assert [event["kind"] for event in events] == [
        "uploaded", "extracting", "transcribing", "translating", "review", "subtitles_saved", "export_queued",
        "export_started", "failed", "subtitles_saved", "retried", "export_started", "export_finished",
        "subtitles_saved", "export_queued", "export_started", "export_finished",
        "export_queued", "export_started", "export_finished", "options_saved", "subtitles_saved",
    ]
    assert "DUB_UNTRANSLATED" in events[8]["detail"]
    assert events[12]["detail"] == "MP4 lồng tiếng · Ngọc Trân · VieNeu-TTS v3 Turbo"
    assert events[19]["detail"] == "MP4 phụ đề"
    assert details["job"]["options"]["dub_voice"] == "Ngọc Trân"
    assert details["media"]["has_audio"] and details["media"]["size_bytes"] == media["sample"].stat().st_size
    assert details["segment_count"] == 3 and details["transcript_sources"] == ["audio"]
    assert c.get(f"{url}/transcripts/ocr").status_code == 404


def test_legacy_video_details_and_history_deletion(ctx, media):
    c, w, _ = ctx
    jid = upload(c, media["sample"]).json()["id"]
    drain(w)
    with w.db.session() as db:
        db.execute(delete(JobEvent).where(JobEvent.job_id == jid))

    url = f"/api/jobs/{jid}"
    details = c.get(f"{url}/details").json()
    assert details["events"] == [] and details["segment_count"] == 3
    assert c.get(f"{url}/transcripts/audio").json()[0]["zh"] == "大家好"
    assert c.patch(f"{url}/options", json={"subtitle_bottom_pct": 35}).status_code == 200
    assert c.get(f"{url}/details").json()["events"][0]["kind"] == "options_saved"
    assert c.delete(url).status_code == 204
    assert c.get(f"{url}/details").status_code == 404
    with w.db.session() as db:
        assert db.scalar(select(JobEvent).where(JobEvent.job_id == jid)) is None


def test_dub_flags_untranslated_rows_before_loading_model(ctx, media, monkeypatch):
    c, w, _ = ctx
    jid = upload(c, media["sample"]).json()["id"]
    drain(w)
    url = f"/api/jobs/{jid}"
    segs = c.get(f"{url}/segments").json()
    for seg, vi in zip(segs, ["… 🎵", "嗯", "Chào 中文"]):
        seg["vi"] = vi
    assert c.put(f"{url}/segments", json=segs).status_code == 200

    def unexpected_synthesis(*_args):
        pytest.fail("Không được chạy VieNeu khi bản dịch còn chữ Hán")

    monkeypatch.setattr(dub, "synthesize", unexpected_synthesis)
    assert c.post(f"{url}/render", params={"mode": "dub"}).status_code == 202
    drain(w)
    failed = c.get(url).json()
    assert failed["status"] == "failed"
    assert "[DUB_UNTRANSLATED]" in failed["error"] and "dòng 2, 3" in failed["error"]
    assert c.get(f"{url}/download?type=dub").status_code == 404

    for seg, vi in zip(segs, ["… 🎵", "Ừ!", "123"]):
        seg["vi"] = vi
    assert c.put(f"{url}/segments", json=segs).status_code == 200

    def synthesize(work, lines, _voice, _progress):
        assert [(line.idx, line.vi) for line in lines] == [(1, "Ừ!"), (2, "123")]
        for i in range(len(lines)):
            with wave.open(str(work / f"line-{i}.wav"), "wb") as clip:
                clip.setparams((1, 2, dub.RATE, 0, "NONE", "not compressed"))
                clip.writeframes(b"\x10\x20" * (dub.RATE // 5))

    monkeypatch.setattr(dub, "synthesize", synthesize)
    assert c.post(f"{url}/retry").status_code == 202
    drain(w)
    assert c.get(f"{url}/download?type=dub").status_code == 200


@pytest.mark.parametrize("chosen", ["audio", "ocr"])
def test_compare_sources_before_translating(ctx, media, monkeypatch, chosen):
    c, w, settings = ctx
    tracked = [(0, 1000, Box(0.20, 0.60, 0.3, 0.1)), (1000, 2000, Box(0.45, 0.80, 0.3, 0.1))]
    ocr_calls = []

    def scan(path, duration, *, allow_empty):
        ocr_calls.append(path)
        return [Segment(0, 0, 2000, "画面上的文字")], tracked

    monkeypatch.setattr("app.pipeline.ocr.scan", scan)
    jid = upload(c, media["sample"], {"subtitle_source": "compare"}).json()["id"]
    drain(w)
    url = f"/api/jobs/{jid}"
    assert c.get(url).json()["status"] == "source_review"
    assert c.get(f"{url}/segments").json() == []
    assert c.post(f"{url}/render").status_code == 409
    sources = c.get(f"{url}/sources").json()
    assert sources["audio"][0]["zh"] == "大家好"
    assert sources["ocr"][0]["zh"] == "画面上的文字"
    assert c.post(f"{url}/sources", json={"source": chosen}).status_code == 202
    assert c.post(f"{url}/sources", json={"source": chosen}).status_code == 409
    drain(w)
    assert len(ocr_calls) == 1
    assert c.get(f"{url}/segments").json()[0]["vi"] == "[VI] " + sources[chosen][0]["zh"]
    assert c.post(f"{url}/render").status_code == 202
    drain(w)
    assert c.get(url).json()["status"] == "done"
    details = c.get(f"{url}/details").json()
    assert details["transcript_sources"] == ["audio", "ocr"]
    assert c.get(f"{url}/transcripts/ocr").json()[0]["zh"] == "画面上的文字"
    assert c.get(f"{url}/transcripts/audio").json()[0]["zh"] == "大家好"
    source_event = next(event for event in details["events"] if event["kind"] == "source_selected")
    assert ("OCR" if chosen == "ocr" else "ASR") in source_event["detail"]
    ass = (settings.data_dir / jid / "vi.ass").read_text(encoding="utf-8")
    if chosen == "ocr":
        assert r"\p1" in ass
        assert r"\pos(112,156)" in ass and r"\pos(192,204)" in ass
    else:
        assert r"\p1" not in ass


def test_dub_keeps_background_ducked_or_separated(ctx, media, monkeypatch):
    c, w, settings = ctx
    jid = upload(c, media["sample"]).json()["id"]
    drain(w)
    url = f"/api/jobs/{jid}"

    def synthesize(work, lines, voice, _progress):
        for i in range(len(lines)):
            with wave.open(str(work / f"line-{i}.wav"), "wb") as clip:
                clip.setparams((1, 2, dub.RATE, 0, "NONE", "not compressed"))
                clip.writeframes(bytes(dub.RATE // 5 * 2))

    def fail(*_args):
        raise AppError("SEPARATE_FAILED", "Demucs lỗi: thiếu bộ nhớ", 500)

    monkeypatch.setattr(dub, "synthesize", synthesize)
    monkeypatch.setattr(dub, "_separate", fail)
    segs = c.get(f"{url}/segments").json()
    for seg in segs:
        seg["vi"] = f"Câu {seg['idx'] + 1}"
    assert c.put(f"{url}/segments", json=segs).status_code == 200
    assert c.post(f"{url}/render", params={"mode": "dub", "background_volume": 101}).status_code == 422
    assert c.post(f"{url}/render", params={"mode": "dub", "background_volume": 40}).status_code == 202
    drain(w)
    assert c.get(url).json()["options"]["dub_background_volume"] == 40
    report = c.get(f"{url}/dub-report").json()
    assert report["background"] == "separate" and report["background_used"] == "duck"
    assert "thiếu bộ nhớ" in report["background_note"]
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(settings.data_dir / jid / dub.DUB_OUTPUT),
                                   "-map", "0:a:0", "-ac", "1", "-f", "s16le", "pipe:1"])
    assert any(pcm[dub.RATE * 2 * 5:dub.RATE * 2 * 55 // 10]), "âm thanh gốc vẫn còn khi không có lời"

    bed = settings.data_dir / "bed.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "6",
                    str(bed)], check=True)
    monkeypatch.setattr(dub, "_separate", lambda *_args: bed)
    assert c.post(f"{url}/render", params={"mode": "dub", "background": "separate"}).status_code == 202
    drain(w)
    report = c.get(f"{url}/dub-report").json()
    assert report["background_used"] == "separate" and report["background_note"] is None
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(settings.data_dir / jid / dub.DUB_OUTPUT),
                                   "-map", "0:a:0", "-ac", "1", "-f", "s16le", "pipe:1"])
    assert not any(pcm[dub.RATE * 2 * 5:dub.RATE * 2 * 55 // 10]), "chỉ còn nhạc nền đã tách (ở đây là im lặng)"


def test_translation_mode_is_chosen_before_translating(ctx, media, monkeypatch):
    c, w, _ = ctx

    def no_single_lines(*_args, **_kw):
        raise AssertionError("joint mode should not translate line by line")

    monkeypatch.setattr(w.translator, "translate", no_single_lines)
    joint = upload(c, media["sample"], {"translation_mode": "joint"}).json()
    assert joint["options"]["translation_mode"] == "joint"
    drain(w)
    assert c.get(f"/api/jobs/{joint['id']}").json()["status"] == "review"
    assert c.get(f"/api/jobs/{joint['id']}/segments").json()[0]["vi"] == "[VI] 大家好"

    monkeypatch.setattr("app.pipeline.ocr.scan", lambda *_a, **_kw: ([Segment(0, 0, 2000, "画面上的文字")], []))
    url = f"/api/jobs/{upload(c, media['sample'], {'subtitle_source': 'compare'}).json()['id']}"
    drain(w)
    assert c.get(url).json()["options"]["translation_mode"] == "separate"
    chosen = c.post(f"{url}/sources", json={"source": "ocr", "translation_mode": "joint"})
    assert chosen.status_code == 202 and chosen.json()["options"]["translation_mode"] == "joint"
    drain(w)
    assert c.get(f"{url}/segments").json()[0]["vi"] == "[VI] 画面上的文字"


def test_ocr_only_can_render_at_fixed_position(ctx, media, monkeypatch):
    c, w, settings = ctx
    monkeypatch.setattr("app.pipeline.ocr.scan", lambda *_args, **_kw: (
        [Segment(0, 0, 2000, "画面上的文字")], [(600, 1600, Box(0.20, 0.60, 0.30, 0.10))],
    ))
    jid = upload(c, media["silent"], {"subtitle_source": "ocr"}).json()["id"]
    drain(w)
    url = f"/api/jobs/{jid}"
    assert c.get(url).json()["status"] == "review"
    assert c.get(f"{url}/tracking").json()[0]["box"]["x"] == 0.20
    assert c.post(f"{url}/render").status_code == 202
    drain(w)
    ass_path = settings.data_dir / jid / "vi.ass"
    ass = ass_path.read_text(encoding="utf-8")
    assert r"\p1" in ass
    assert "Dialogue: 1,0:00:00.00,0:00:00.60,Default,,0,0,0,,[VI]" in ass
    assert "Dialogue: 1,0:00:01.60,0:00:02.00,Default,,0,0,0,,[VI]" in ass

    updated = c.patch(f"{url}/options", json={"subtitle_placement": "normal", "subtitle_bottom_pct": 35})
    assert updated.status_code == 200 and updated.json()["status"] == "review"
    assert c.get(f"{url}/download?type=mp4").status_code == 404
    assert c.post(f"{url}/render").status_code == 202
    drain(w)
    ass = ass_path.read_text(encoding="utf-8")
    assert r"\p1" not in ass and r"\pos" not in ass
    assert "Dialogue: 0,0:00:00.00,0:00:02.00,Default,,0,0,0,,[VI]" in ass
    assert c.get(f"{url}/download?type=mp4").status_code == 200


def test_subtitle_position_is_used_when_rendering(ctx, media):
    c, w, settings = ctx
    jid = upload(c, media["sample"]).json()["id"]
    drain(w)
    job_url = f"/api/jobs/{jid}"
    assert c.post(f"{job_url}/render").status_code == 202
    drain(w)
    original_srt = c.get(f"{job_url}/download?type=srt").content

    options = c.get(job_url).json()["options"]
    assert c.patch(f"{job_url}/options", json={**options, "subtitle_bottom_pct": 71}).status_code == 422
    updated = c.patch(f"{job_url}/options", json={**options, "subtitle_bottom_pct": 40})
    assert updated.status_code == 200 and updated.json()["status"] == "review"
    assert c.get(job_url).json()["options"]["subtitle_bottom_pct"] == 40
    assert c.get(f"{job_url}/download?type=mp4").status_code == 404

    assert c.post(f"{job_url}/render").status_code == 202
    drain(w)
    ass = (settings.data_dir / jid / "vi.ass").read_text(encoding="utf-8")
    style = next(line for line in ass.splitlines() if line.startswith("Style: Default,"))
    assert style.split(",")[-2] == "96"  # 40% of the 240px video
    assert c.get(f"{job_url}/download?type=mp4").status_code == 200
    assert c.get(f"{job_url}/download?type=srt").content == original_srt


def test_a3_errors(ctx, media, tmp_path):
    c, w, s = ctx
    assert upload(c, media["sample"], name="x.exe").status_code == 400
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not a video")
    assert upload(c, bad).status_code == 400
    assert not any(p.is_dir() for p in s.data_dir.iterdir() if p.name != "app.db" and not p.name.startswith("app.db"))
    assert c.get("/api/jobs/nope").status_code == 404
    assert c.get("/api/jobs/nope/segments").status_code == 404
    jid = upload(c, media["sample"]).json()["id"]
    assert c.post(f"/api/jobs/{jid}/render").status_code == 409
    assert c.put(f"/api/jobs/{jid}/segments", json=[]).status_code == 409
    assert c.post(f"/api/jobs/{jid}/retry").status_code == 409
    assert c.delete(f"/api/jobs/{jid}").status_code == 409
    assert upload(c, media["sample"], {"mask": {"enabled": True, "y": 0.9, "height": 0.3}}).status_code == 422
    r = c.get("/api/jobs/nope")
    assert r.json()["error"]["code"] == "NOT_FOUND"
    drain(w)
    segs = c.get(f"/api/jobs/{jid}/segments").json()
    segs[0]["end_ms"] = segs[0]["start_ms"]
    assert c.put(f"/api/jobs/{jid}/segments", json=segs).status_code == 422
    segs = c.get(f"/api/jobs/{jid}/segments").json()
    segs[1]["start_ms"] = segs[0]["end_ms"] - 10
    assert c.put(f"/api/jobs/{jid}/segments", json=segs).status_code == 422
    assert c.get(f"/api/jobs/{jid}/download?type=mp4").status_code == 404


def test_too_large(data_dir, media, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "0")
    from app.config import reset_settings_cache

    reset_settings_cache()
    app = create_app(Settings(), start_worker=False)
    with TestClient(app) as c:
        login(c)
        assert upload(c, media["sample"]).status_code == 413


def test_a4_retry_skips_asr(data_dir, media):
    class CountASR(FakeASR):
        n = 0

        def transcribe(self, wav):
            CountASR.n += 1
            return super().transcribe(wav)

    class FailOnce(FakeTranslator):
        failed = False

        def translate(self, text, glossary, context=None):
            if not FailOnce.failed:
                FailOnce.failed = True
                raise AppError("TRANSLATE_FAILED", "mạng lỗi", 502)
            return super().translate(text, glossary)

    app = create_app(Settings(), start_worker=False, asr=CountASR(), translator=FailOnce())
    with TestClient(app) as c:
        login(c)
        w = app.state.worker
        jid = upload(c, media["sample"]).json()["id"]
        drain(w)
        j = c.get(f"/api/jobs/{jid}").json()
        assert j["status"] == "failed" and j["failed_step"] == "translating" and "TRANSLATE_FAILED" in j["error"]
        assert c.post(f"/api/jobs/{jid}/retry").status_code == 202
        drain(w)
        assert c.get(f"/api/jobs/{jid}").json()["status"] == "review"
        assert CountASR.n == 1


def test_a5_recover_after_restart(ctx, media):
    c, w, _ = ctx
    jid = upload(c, media["sample"]).json()["id"]
    with w.db.session() as s:
        from app.models import Job

        s.get(Job, jid).status = "transcribing"
    w.recover()
    assert c.get(f"/api/jobs/{jid}").json()["status"] == "queued"
    drain(w)
    assert c.get(f"/api/jobs/{jid}").json()["status"] == "review"


def test_silent_video_fails_with_no_audio(ctx, media):
    c, w, _ = ctx
    jid = upload(c, media["silent"]).json()["id"]
    drain(w)
    j = c.get(f"/api/jobs/{jid}").json()
    assert j["status"] == "failed" and "NO_AUDIO" in j["error"]


def test_glossary_used_and_crud(ctx, media):
    c, _, _ = ctx
    g = c.post("/api/glossary", json={"zh": "大家", "vi": "mọi người"})
    assert g.status_code == 201
    assert c.post("/api/glossary", json={"zh": "大家", "vi": "x"}).status_code == 409
    assert len(c.get("/api/glossary").json()) == 1
    assert c.delete(f"/api/glossary/{g.json()['id']}").status_code == 204
    assert c.delete("/api/glossary/999").status_code == 404


def test_delete_job_and_options(ctx, media):
    c, w, s = ctx
    jid = upload(c, media["sample"]).json()["id"]
    drain(w)
    r = c.patch(f"/api/jobs/{jid}/options", json={"mask": {"enabled": True, "y": 0.5, "height": 0.2}, "font_size": 30})
    assert r.status_code == 200 and r.json()["options"]["font_size"] == 30
    assert c.patch(f"/api/jobs/{jid}/options", json={"font_size": 999}).status_code == 422
    assert c.delete(f"/api/jobs/{jid}").status_code == 204
    assert not (s.data_dir / jid).exists()
    assert c.get(f"/api/jobs/{jid}").status_code == 404


def test_health(ctx):
    c, _, _ = ctx
    h = c.get("/api/health").json()
    assert h["ffmpeg"] is True and h["asr_backend"] == "fake"


def test_background_worker_thread(data_dir, media):
    app = create_app(Settings(), start_worker=True)
    with TestClient(app) as c:
        login(c)
        jid = upload(c, media["sample"]).json()["id"]
        for _ in range(100):
            if c.get(f"/api/jobs/{jid}").json()["status"] == "review":
                break
            time.sleep(0.1)
        assert c.get(f"/api/jobs/{jid}").json()["status"] == "review"


def test_spa_fallback(data_dir, tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<html>app</html>", encoding="utf-8")
    app = create_app(Settings(), start_worker=False, web_dir=web)
    with TestClient(app) as c:
        login(c)
        assert "app" in c.get("/jobs/abc").text
        assert c.get("/").status_code == 200
        r = c.get("/api/jobs/nope")
        assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
