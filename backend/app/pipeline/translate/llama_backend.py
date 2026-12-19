import logging
import re
import time
from collections.abc import Callable, Sequence

import httpx

from ...errors import AppError
from ..types import contains_han
from .base import Cue, TranslationContext

log = logging.getLogger(__name__)
GEMMA_CTX = 8192  # Một giá trị cho mọi yêu cầu để Ollama không nạp lại model giữa dịch chung và dịch riêng.
JOINT_LINE = re.compile(r"^\s*\[(\d+)\]\s*(.*)$", re.MULTILINE)
ECHOED_TIME = re.compile(r"^\d+:\d+(?:\.\d+)?\s*[-–]\s*\d+:\d+(?:\.\d+)?\s*")
# Câu cảm thán 1-2 chữ (哎, 得, 捏...) dịch kèm ngữ cảnh dễ bị model chép lại câu trước.
MIN_CONTEXT_HAN = 3
BASE_PROMPT = "将以下文本翻译为越南语，注意只需要输出翻译后的结果，不要额外解释：\n\n{text}"


def build_prompt(text: str, glossary: dict[str, str]) -> str:
    hits = [(zh, vi) for zh, vi in glossary.items() if zh and zh in text]
    prefix = ""
    if hits:
        prefix = "参考下面的翻译：\n" + "\n".join(f"{zh} 翻译成 {vi}" for zh, vi in hits) + "\n\n"
    return prefix + BASE_PROMPT.format(text=text)


def build_translategemma_prompt(
    text: str, glossary: dict[str, str], *, repair: bool = False, context: TranslationContext | None = None,
) -> str:
    terms = [f"{zh} = {vi}" for zh, vi in glossary.items() if zh and zh in text]
    if context and context.previous and not repair:
        reference = " Use these term translations: " + "; ".join(terms) + "." if terms else ""
        previous = "\n".join(f"{zh} => {vi}" for zh, vi in context.previous)
        return (
            "<start_of_turn>user\n"
            "You are a professional Chinese (zh-Hans) to Vietnamese (vi) translator for video subtitles. "
            "The lines are consecutive dialogue from the same video. Use the context so names, pronouns, "
            "tone and meaning stay consistent, but translate ONLY the target line."
            f"{reference}\n"
            "Produce only the Vietnamese translation of the target line, without any explanations.\n\n"
            f"Previous lines (already translated):\n{previous}\n\n"
            f"Target line:\n\n\n{text}<end_of_turn>\n<start_of_turn>model\n"
        )
    if repair:
        reference = " Dùng bảng thuật ngữ: " + "; ".join(terms) + "." if terms else ""
        return (
            "<start_of_turn>user\n"
            "Dịch câu thoại tiếng Trung sau sang tiếng Việt tự nhiên. Trả lời duy nhất bằng chữ Quốc ngữ. "
            f"Nếu có tên người, dùng âm Hán Việt. Không chép lại chữ Hán.{reference}\n\n\n"
            f"{text}<end_of_turn>\n<start_of_turn>model\n"
        )
    reference = " Use these term translations: " + "; ".join(terms) + "." if terms else ""
    return (
        "<start_of_turn>user\n"
        "You are a professional Chinese (zh-Hans) to Vietnamese (vi) translator. Your goal is to "
        "accurately convey the meaning and nuances of the original Chinese text while adhering to "
        f"Vietnamese grammar, vocabulary, and cultural sensitivities.{reference}\n"
        "Produce only the Vietnamese translation, without any additional explanations or commentary. "
        "Please translate the following Chinese text into Vietnamese:\n\n\n"
        f"{text}<end_of_turn>\n<start_of_turn>model\n"
    )


def _clock(ms: int) -> str:
    return f"{ms // 60000:02d}:{ms % 60000 / 1000:04.1f}"


def build_translategemma_joint_prompt(
    lines: Sequence[Cue], glossary: dict[str, str], context: TranslationContext | None = None,
) -> str:
    # TranslateGemma giữ đúng định dạng [số] với hướng dẫn tiếng Việt; bản tiếng Anh hay gộp dòng và chép mốc giờ.
    terms = [f"{zh} = {vi}" for zh, vi in glossary.items() if zh and any(zh in line.zh for line in lines)]
    reference = " Dùng bảng thuật ngữ: " + "; ".join(terms) + "." if terms else ""
    previous = ""
    if context and context.previous:
        previous = "\n\nCác câu ngay trước (đã dịch, không dịch lại):\n" + "\n".join(
            f"{zh} => {vi}" for zh, vi in context.previous)
    body = "\n".join(f"[{n}] {_clock(x.start_ms)}-{_clock(x.end_ms)} {x.zh}" for n, x in enumerate(lines, 1))
    return (
        "<start_of_turn>user\n"
        "Bạn là người dịch phụ đề tiếng Trung sang tiếng Việt chuyên nghiệp. Dưới đây là các dòng phụ đề liên tiếp "
        "của một video, mỗi dòng dạng [số] bắt đầu-kết thúc câu tiếng Trung. Dịch từng dòng sang tiếng Việt tự "
        "nhiên, dựa vào cả đoạn hội thoại. Trả về đúng một dòng cho mỗi số theo dạng [số] bản dịch, không giải thích."
        f"{reference}{previous}\n\n\n{body}<end_of_turn>\n<start_of_turn>model\n"
    )


def parse_joint_reply(reply: str, lines: Sequence[Cue]) -> list[str]:
    found: dict[int, str] = {}
    for number, text in JOINT_LINE.findall(reply):
        found.setdefault(int(number), text)
    out = []
    for n, line in enumerate(lines, 1):
        vi = _strip_added_quotes(ECHOED_TIME.sub("", found.get(n, "")), line.zh)
        out.append("" if contains_han(vi) or not any(c.isalpha() for c in vi) else vi)
    return out


class LlamaTranslator:
    def __init__(self, base_url: str, retries: int = 3, backoff: float = 1.0, client: httpx.Client | None = None,
                 *, model: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.retries = retries
        self.backoff = backoff
        self.client = client or httpx.Client(timeout=120)
        self.model = model

    def translate(self, text: str, glossary: dict[str, str], context: TranslationContext | None = None) -> str:
        body = {
            "messages": [{"role": "user", "content": build_prompt(text, glossary)}],
            "temperature": 0.7, "top_p": 0.6, "top_k": 20, "repeat_penalty": 1.05,
            "max_tokens": 1024,
        }
        return self._request(f"{self.base_url}/chat/completions", body,
                             lambda r: r.json()["choices"][0]["message"]["content"])

    def _request(self, url: str, body: dict, get_content: Callable[[httpx.Response], str]) -> str:
        last = ""
        for attempt in range(self.retries):
            try:
                r = self.client.post(url, json=body)
                r.raise_for_status()
                content = get_content(r)
                out = content.strip() if isinstance(content, str) else ""
                if out:
                    return out
                last = "kết quả rỗng"
            except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as e:
                last = str(e)
            if attempt < self.retries - 1 and self.backoff:
                time.sleep(self.backoff)
        raise AppError("TRANSLATE_FAILED", f"Dịch lỗi sau {self.retries} lần thử: {last}", 502)


def _plain(text: str) -> str:
    return re.sub(r"[\W_]+", " ", text).strip().lower()


QUOTES = ('"', '"'), ("“", "”"), ("「", "」"), ("『", "』")


def _strip_added_quotes(out: str, text: str) -> str:
    """Model hay bọc câu hoặc vài từ trong ngoặc kép dù câu gốc không có."""
    for left, right in QUOTES:
        if left not in text and right not in text:
            out = out.replace(left, "").replace(right, "")
    return re.sub(r"\s{2,}", " ", out).strip()


def _copied_context(out: str, text: str, context: TranslationContext) -> bool:
    if "\n" in out.strip():
        return True
    plain = _plain(out)
    return any(zh != text and plain == _plain(vi) for zh, vi in context.previous)


class TranslateGemmaTranslator(LlamaTranslator):
    def translate(self, text: str, glossary: dict[str, str], context: TranslationContext | None = None) -> str:
        first = None
        if context and context.previous and sum(map(contains_han, text)) >= MIN_CONTEXT_HAN:
            first = _strip_added_quotes(self._translate(text, glossary, context=context), text)
            if _copied_context(first, text, context):
                log.info("Context translation copied other lines; translating the line on its own.")
                first = None
        if first is None:
            first = self._translate(text, glossary)
        if not contains_han(first):
            return first
        try:
            repaired = self._translate(text, glossary, repair=True)
        except AppError as e:
            if e.code != "TRANSLATE_FAILED":
                raise
            log.warning("TranslateGemma retry failed (%s); keeping the line for review.", e.code)
            return first
        if contains_han(repaired) or not any(c.isalpha() for c in repaired):
            log.warning("TranslateGemma did not produce a readable Vietnamese retry; keeping the line for review.")
            return first
        return repaired

    def translate_all(
        self, lines: Sequence[Cue], glossary: dict[str, str], context: TranslationContext | None = None,
    ) -> list[str]:
        if not lines:
            return []
        reply = self._generate(build_translategemma_joint_prompt(lines, glossary, context),
                               temperature=0.1, num_predict=64 * len(lines) + 64)
        return parse_joint_reply(reply, lines)

    def _translate(
        self, text: str, glossary: dict[str, str], *, repair: bool = False, context: TranslationContext | None = None,
    ) -> str:
        return self._generate(build_translategemma_prompt(text, glossary, repair=repair, context=context),
                              temperature=0.0 if repair else 0.1, num_predict=256)

    def _generate(self, prompt: str, *, temperature: float, num_predict: int) -> str:
        body = {
            "model": self.model or "translategemma:4b-it-q4_K_M",
            "prompt": prompt,
            "raw": True, "stream": False,
            "options": {
                "temperature": temperature, "top_p": 0.95, "top_k": 64,
                "stop": ["<end_of_turn>"], "num_predict": num_predict, "num_ctx": GEMMA_CTX,
            },
        }
        url = f"{self.base_url.removesuffix('/v1')}/api/generate"
        return self._request(url, body, lambda r: r.json()["response"])


class OllamaTranslator(LlamaTranslator):
    def translate(self, text: str, glossary: dict[str, str], context: TranslationContext | None = None) -> str:
        body = {
            "model": self.model, "stream": False,
            "messages": [{"role": "user", "content": build_prompt(text, glossary)}],
            "options": {"temperature": 0.1, "num_ctx": 2048, "num_predict": 256},
        }
        return self._request(f"{self.base_url}/api/chat", body, lambda r: r.json()["message"]["content"])
