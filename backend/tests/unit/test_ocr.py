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
