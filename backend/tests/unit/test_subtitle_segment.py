import itertools

import httpx
import pytest

from app.errors import AppError
from app.pipeline.segment import normalize, wrap_vi
from app.pipeline.subtitle import to_ass, to_srt
from app.pipeline.translate.llama_backend import LlamaTranslator, build_prompt
from app.pipeline.types import Segment


def test_u1_srt_time():
    out = to_srt([Segment(0, 3_723_004, 3_725_000, "", "Xin chào")])
    assert "01:02:03,004 --> 01:02:05,000" in out


def test_u2_ass_vietnamese_and_braces():
    out = to_ass([Segment(0, 0, 2000, "", "Chào {\\an8} bạn đẹp trời ơi")], 320, 240)
    line = next(x for x in out.splitlines() if x.startswith("Dialogue"))
    assert "Chào" in line and "đẹp" in line
    assert "{" not in line and "\\an8" not in line


def test_excluded_ocr_line_does_not_mask_original():
    from app.pipeline.ocr import Box

    segments = [Segment(0, 0, 1000, "甲", "Một"), Segment(1, 1000, 2000, "乙", "Hai", True)]
    out = to_ass(segments, 320, 240, tracked=[(0, 2000, Box(0.2, 0.7, 0.3, 0.1))])
    assert "Dialogue: 0,0:00:00.00,0:00:01.00" in out
    assert "0:00:02.00" not in out
    assert "Một" in out and "Hai" not in out


def test_u3_wrap_keeps_all_words():
    text = "Hôm nay chúng ta sẽ học cách làm một chiếc bánh thật ngon và đẹp mắt cho gia đình"
    lines = wrap_vi(text, 42)
    assert len(lines) <= 2
    assert " ".join(lines) == text
    long = " ".join(["từ"] * 60)
    assert " ".join(wrap_vi(long, 20)) == long


def test_u4_normalize():
    segs = [
        Segment(5, 3000, 5000, "第二句", ""),
        Segment(1, 0, 3500, "第一句", ""),
        Segment(2, 100, 200, "   ", ""),
    ]
    out = normalize(segs)
    assert [s.zh for s in out] == ["第一句", "第二句"]
    assert [s.idx for s in out] == [0, 1]
    assert all(a.end_ms <= b.start_ms for a, b in itertools.pairwise(out))
    assert all(s.end_ms > s.start_ms for s in out)


def test_u5_split_long_keeps_duration():
    text = "这是一个很长的句子，" * 5 + "结束了。"
    out = normalize([Segment(0, 1000, 21000, text, "")])
    assert len(out) > 1
    assert out[0].start_ms == 1000 and out[-1].end_ms == 21000
    assert "".join(s.zh for s in out) == text


def test_u6_glossary_only_hits():
    p = build_prompt("张三来了", {"张三": "Trương Tam", "李四": "Lý Tứ"})
    assert "张三 翻译成 Trương Tam" in p
    assert "李四" not in p
    assert "参考" not in build_prompt("你好", {"张三": "Trương Tam"})


def test_u7_llama_fails_after_retries():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(500)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    t = LlamaTranslator("http://x/v1", retries=3, backoff=0, client=client)
    with pytest.raises(AppError) as e:
        t.translate("你好", {})
    assert e.value.code == "TRANSLATE_FAILED" and calls["n"] == 3


def test_llama_success():
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": " Xin chào "}}]})

    t = LlamaTranslator("http://x/v1", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert t.translate("你好", {}) == "Xin chào"
