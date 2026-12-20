import time
from collections.abc import Sequence
from typing import Annotated

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError

from ...errors import AppError
from .base import Cue, TranslationContext

Count = Annotated[int, Field(ge=0, strict=True)]


class DeepLUsage(BaseModel):
    character_count: Count
    character_limit: Count
    api_key_character_count: Count | None = None
    api_key_character_limit: Count | None = None


class DeepLTranslator:
    def __init__(self, api_key: SecretStr | None):
        key = api_key.get_secret_value().strip() if api_key else ""
        if not key or not key.isascii() or not key.isprintable():
            raise AppError("DEEPL_KEY", "Kiểm tra DEEPL_API_KEY trong backend/.env và khởi động lại.", 422)
        self.client = httpx.Client(
            base_url="https://api-free.deepl.com" if key.endswith(":fx") else "https://api.deepl.com",
            headers={"Authorization": f"DeepL-Auth-Key {key}"}, timeout=60, trust_env=False,
        )

    @classmethod
    def usage(cls, key: SecretStr | None) -> DeepLUsage:
        try:
            with cls(key).client as client:
                response = client.get("/v2/usage", timeout=10)
            if response.status_code != 200:
                reason = "Kiểm tra DEEPL_API_KEY." if response.status_code in (401, 403) else "Hãy thử lại sau."
                raise AppError("DEEPL_USAGE", f"DeepL ({response.status_code}): {reason}", 502)
            return DeepLUsage.model_validate_json(response.content)
        except httpx.HTTPError as exc:
            raise AppError("DEEPL_CONNECTION", "Không kết nối được DeepL. Kiểm tra mạng.", 502) from exc
        except ValidationError as exc:
            raise AppError("DEEPL_USAGE", "Không đọc được hạn mức DeepL.", 502) from exc

    def translate(self, text: str, glossary: dict[str, str], context: TranslationContext | None = None) -> str:
        return self._translate([text], glossary, context)[0]

    def translate_all(
        self, lines: Sequence[Cue], glossary: dict[str, str], context: TranslationContext | None = None,
    ) -> list[str]:
        return self._translate([line.zh for line in lines], glossary, context)

    def _translate(self, texts: list[str], glossary: dict[str, str], context: TranslationContext | None) -> list[str]:
        if not texts:
            return []
        hints = [zh for zh, _ in context.previous] if context else []
        if len(texts) > 1:
            hints.extend(texts)
        hints.extend(f"{zh} = {vi}" for zh, vi in glossary.items() if zh and any(zh in text for text in texts))
        body = {"source_lang": "ZH", "target_lang": "VI", "text": texts}
        if hints:
            body["context"] = "\n".join(hints)
        try:
            for attempt in range(3):
                response = self.client.post("/v2/translate", json=body)
                if response.status_code != 429 and response.status_code < 500:
                    break
                if attempt < 2:
                    time.sleep(2 ** attempt)
        except httpx.HTTPError as exc:
            raise AppError("DEEPL_CONNECTION", "Không kết nối được DeepL. Kiểm tra mạng.", 502) from exc
        if response.status_code != 200:
            message = {
                400: "Kiểm tra nội dung và hỗ trợ dịch Trung → Việt.",
                403: "Kiểm tra DEEPL_API_KEY và quyền truy cập API.",
                413: "Nội dung quá dài. Hãy thử dịch từng câu.",
                429: "Quá nhiều yêu cầu. Hãy thử lại sau.",
                456: "Đã hết hạn mức dịch của tài khoản.",
            }.get(response.status_code, "Không dịch được. Hãy thử lại sau.")
            raise AppError("DEEPL_API", f"DeepL ({response.status_code}): {message}", 502)
        try:
            translations = response.json()["translations"]
            if not isinstance(translations, list) or len(translations) != len(texts):
                raise ValueError
            results = [item["text"] for item in translations]
            if any(not isinstance(text, str) or not text.strip() for text in results):
                raise ValueError
        except (ValueError, KeyError, TypeError) as exc:
            raise AppError("DEEPL_RESPONSE", "DeepL trả về bản dịch thiếu hoặc không hợp lệ.", 502) from exc
        return [text.strip() for text in results]
