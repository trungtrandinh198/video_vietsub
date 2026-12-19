import io
import json
import subprocess

import pytest

from app.errors import AppError
from app.pipeline import ocr, tesseract_ocr
from app.pipeline.ocr import Box, Detection, merge_detections


def test_same_caption_is_merged_across_one_missed_ocr_sample():
    left = Box(0.20, 0.60, 0.30, 0.10)
    right = Box(0.35, 0.70, 0.30, 0.10)
    segments, positions = merge_detections(
        [Detection("镇上有靓狗哦", left), None] + [Detection("镇上有靓狗哦", right)] * 5, 1400,
    )
    assert [(s.zh, s.start_ms, s.end_ms) for s in segments] == [("镇上有靓狗哦", 0, 1400)]
    assert positions[:3] == [(0, 200, left), (200, 400, left), (400, 600, right)]


def test_different_captions_and_repeats_after_longer_gaps_stay_separate():
    box = Box(0.20, 0.60, 0.30, 0.10)
    first, second = Detection("你好", box), Detection("再见", box)
    segments, _ = merge_detections([first, None, None, first, None, second], 1200)
    assert [(s.zh, s.start_ms, s.end_ms) for s in segments] == [
        ("你好", 0, 200), ("你好", 600, 800), ("再见", 1000, 1200),
    ]


def test_ocr_suffix_flicker_is_merged_without_losing_frame_positions():
    left = Box(0.20, 0.60, 0.30, 0.10)
    right = Box(0.35, 0.70, 0.30, 0.10)
    prefix = "我明天准备去附近市场"
    full = prefix + "逛。"
    hits = (
        [Detection(prefix, left)] * 2 + [Detection(full, right)] * 3
        + [Detection(prefix, left), Detection(full, right), Detection(prefix, left)]
        + [Detection(full, right)] * 5 + [Detection("商店已经关门", left)]
    )
    segments, positions = merge_detections(hits, 2800)

    assert [(s.idx, s.zh, s.start_ms, s.end_ms) for s in segments] == [
        (0, full, 0, 2600), (1, "商店已经关门", 2600, 2800),
    ]
    assert positions == [(i * 200, (i + 1) * 200, hit.box) for i, hit in enumerate(hits)]


def test_ocr_dropping_a_middle_character_is_merged():
    box = Box(0.20, 0.60, 0.30, 0.10)
    full, missing = "都还在做梦433斤的田鸡", "都还在做梦433斤田鸡"
    hits = [Detection(full, box)] * 8 + [Detection(missing, box)] * 3 + [Detection(full, box)] * 5
    segments, _ = merge_detections(hits, 3200)

    assert [(s.zh, s.start_ms, s.end_ms) for s in segments] == [(full, 0, 3200)]


def test_different_or_short_neighbouring_captions_stay_separate():
    box = Box(0.20, 0.60, 0.30, 0.10)
    lines = ["我明天准备去附近市场", "今天镇上赶集真热闹", "我爱你", "我恨你"]
    segments, _ = merge_detections([Detection(t, box) for t in lines], 800)

    assert [s.zh for s in segments] == lines


def test_long_line_variants_are_merged_across_a_few_missed_samples():
    box = Box(0.20, 0.60, 0.30, 0.10)
    a, b = "还能去哪里粉店喽", "还能去哪里粉店唆"
    segments, _ = merge_detections(
        [Detection(a, box), None, None, Detection(b, box), Detection(a, box), None, None, Detection(a, box)], 1600,
    )
    assert [(s.zh, s.start_ms, s.end_ms) for s in segments] == [(a, 0, 1600)]


def test_windows_requires_tesseract_and_chinese_data(monkeypatch, tmp_path):
    monkeypatch.setattr(ocr.shutil, "which", lambda _: None)
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    with pytest.raises(AppError, match="cần Tesseract OCR") as error:
        ocr._windows_ocr_command()
    assert error.value.code == "OCR_UNAVAILABLE"

    monkeypatch.setattr(ocr.shutil, "which", lambda _: "tesseract")
    monkeypatch.setattr(
        ocr.subprocess, "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, "List of languages:\neng\n", ""),
    )
    with pytest.raises(AppError, match="chưa có dữ liệu tiếng Trung"):
        ocr._windows_ocr_command()


def test_windows_finds_user_chinese_data_when_prefix_is_not_inherited(monkeypatch, tmp_path):
    data_dir = tmp_path / "Tesseract-OCR" / "tessdata"
    data_dir.mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    monkeypatch.setattr(ocr.shutil, "which", lambda _: "tesseract")

    def list_languages(args, **kwargs):
        assert kwargs["env"]["TESSDATA_PREFIX"] == str(data_dir)
        return subprocess.CompletedProcess(args[0], 0, "Languages:\nchi_sim\nchi_tra\n", "")

    monkeypatch.setattr(
        ocr.subprocess, "run",
        list_languages,
    )
    command, env = ocr._windows_ocr_command()
    assert command[-2:] == ["tesseract", "chi_sim+chi_tra"]
    assert env["TESSDATA_PREFIX"] == str(data_dir)


def test_tesseract_worker_crops_frames_and_maps_grouped_lines(monkeypatch):
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t2\t1\t2\t2\t90\t你好\n"
        "5\t1\t1\t1\t1\t2\t5\t1\t3\t2\t80\t世界\n"
        "5\t1\t1\t1\t2\t1\t1\t0\t1\t1\t20\t错\n"
    ).encode()
    calls = []

    def run(command, *, input, **kwargs):
        calls.append((command, input))
        return subprocess.CompletedProcess(command, 0, tsv, b"")

    monkeypatch.setattr(tesseract_ocr.subprocess, "run", run)
    pixels = bytes(range(120))
    frame = b"P6\n10 4\n255\n" + pixels
    output = io.BytesIO()
    tesseract_ocr.main("tesseract", "chi_sim", io.BytesIO(frame + frame), output)

    assert len(calls) == 2
    assert calls[0][1] == b"P6\n10 2\n255\n" + pixels[60:]
    assert [json.loads(row) for row in output.getvalue().splitlines()] == [[{
        "text": "你好世界", "x": 0.2, "y": 0.75, "width": 0.6, "height": 0.5,
    }]] * 2


def test_tesseract_worker_rejects_truncated_frames():
    with pytest.raises(ValueError, match="thiếu dữ liệu"):
        list(tesseract_ocr.read_frames(io.BytesIO(b"P6\n2 2\n255\n" + b"\x00" * 11)))


def test_tesseract_worker_rejects_invalid_tsv():
    with pytest.raises(ValueError, match="TSV không hợp lệ"):
        tesseract_ocr.parse_tsv("你好世界".encode(), 640, 360)
