import json

import httpx
import pytest

from app.errors import AppError
from app.pipeline import steps
from app.pipeline.translate.base import TranslationContext
from app.pipeline.translate.llama_backend import (
    TranslateGemmaTranslator,
    build_translategemma_joint_prompt,
    parse_joint_reply,
)
from app.pipeline.types import Segment

CONTEXT = TranslationContext((("今天天气好哦", "Thời tiết hôm nay đẹp quá"),))


def gemma(replies):
    prompts = []

    def handler(request):
        prompts.append(json.loads(request.content)["prompt"])
        return httpx.Response(200, json={"response": replies[len(prompts) - 1]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return TranslateGemmaTranslator("http://x/v1", backoff=0, client=client), prompts


def test_context_is_sent_but_only_the_target_line_is_translated():
    t, prompts = gemma(["Hôm nay đi chợ"])
    assert t.translate("今天赶集", {}, CONTEXT) == "Hôm nay đi chợ"
    assert len(prompts) == 1
    assert "今天天气好哦 => Thời tiết hôm nay đẹp quá" in prompts[0]
    assert prompts[0].endswith("Target line:\n\n\n今天赶集<end_of_turn>\n<start_of_turn>model\n")


@pytest.mark.parametrize("leak", ["Hôm nay đi chợ\nThời tiết hôm nay đẹp quá", "Thời tiết hôm nay đẹp quá!"])
def test_copied_context_falls_back_to_translating_the_line_alone(leak):
    t, prompts = gemma([leak, "Hôm nay đi chợ"])
    assert t.translate("今天赶集", {}, CONTEXT) == "Hôm nay đi chợ"
    assert "Target line" in prompts[0] and "Target line" not in prompts[1]


def test_quotes_added_by_the_model_are_removed():
    t, _ = gemma(['"Hôm nay đi chợ" với "con chó"'])
    assert t.translate("今天赶集", {}, CONTEXT) == "Hôm nay đi chợ với con chó"


def test_short_interjections_are_translated_without_context():
    t, prompts = gemma(["Ồ"])
    assert t.translate("哎", {}, CONTEXT) == "Ồ"
    assert "Target line" not in prompts[0]


def test_do_translate_gives_each_line_the_previous_translations(tmp_path):
    lines = ["醒醒", "今天赶集", "你去不去", "我这种怎么去得", "你们自己去啊"]
    steps.write_json(tmp_path / "asr.json", [Segment(i, i * 1000, i * 1000 + 900, zh).to_dict()
                                            for i, zh in enumerate(lines)])
    seen = []

    class Recorder:
        def translate(self, text, glossary, context=None):
            seen.append(context)
            return f"vi{len(seen)}"

    steps.do_translate(tmp_path, Recorder(), {})
    assert seen[0] == TranslationContext()
    assert seen[4] == TranslationContext((("今天赶集", "vi2"), ("你去不去", "vi3"), ("我这种怎么去得", "vi4")))


def test_joint_reply_keeps_numbering_and_blanks_lines_to_translate_again():
    lines = [Segment(i, i * 1000, i * 1000 + 800, zh) for i, zh in enumerate(["醒醒韦", "今天赶集", "你去不去", "快点"])]
    reply = '[1] 醒醒韦\n[2] 00:01.0-00:01.8 "Hôm nay chợ phiên"\n[4] Nhanh lên\n[4] Bản trùng'
    assert parse_joint_reply(reply, lines) == ["", "Hôm nay chợ phiên", "", "Nhanh lên"]


def test_joint_prompt_sends_times_terms_and_previous_lines():
    lines = [Segment(0, 66_600, 67_200, "你们两个狗吊"), Segment(1, 111_200, 112_800, "还能去哪里粉店喽")]
    prompt = build_translategemma_joint_prompt(lines, {"粉店": "quán bún", "龙": "rồng"}, CONTEXT)
    assert "[1] 01:06.6-01:07.2 你们两个狗吊\n[2] 01:51.2-01:52.8 还能去哪里粉店喽<end_of_turn>" in prompt
    assert "粉店 = quán bún" in prompt and "龙 = rồng" not in prompt
    assert "今天天气好哦 => Thời tiết hôm nay đẹp quá" in prompt


def test_joint_translation_chunks_and_translates_left_over_lines_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(steps, "JOINT_CHUNK", 2)
    lines = ["醒醒", "今天赶集", "你去不去", "我这种怎么去得", "你们自己去啊"]
    steps.write_json(tmp_path / "asr.json", [Segment(i, i * 1000, i * 1000 + 900, zh).to_dict()
                                            for i, zh in enumerate(lines)])
    chunks, singles = [], []

    class Joint:
        def translate_all(self, chunk, glossary, context=None):
            chunks.append(([x.zh for x in chunk], context))
            if len(chunks) == 2:
                raise AppError("TRANSLATE_FAILED", "x", 502)
            return ["" if x.zh == "醒醒" else "chung " + x.zh for x in chunk]

        def translate(self, text, glossary, context=None):
            singles.append(text)
            return "riêng " + text

    segs = steps.do_translate(tmp_path, Joint(), {}, joint=True)
    assert [c for c, _ in chunks] == [lines[:2], lines[2:4], lines[4:]]
    assert chunks[2][1] == TranslationContext((("今天赶集", "chung 今天赶集"),))
    assert singles == ["醒醒", "你去不去", "我这种怎么去得"]
    assert [s.vi for s in segs] == ["riêng 醒醒", "chung 今天赶集", "riêng 你去不去", "riêng 我这种怎么去得",
                                    "chung 你们自己去啊"]
