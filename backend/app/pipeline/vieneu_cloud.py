import time
import wave
from datetime import datetime
from pathlib import Path
from typing import Annotated

import httpx
from pydantic import BaseModel, Field, SecretStr

from ..errors import AppError

MODEL_ID = "vieneu-v4"
BASE_URL = "https://api.vieneu.io/api/v1"


Count = Annotated[int, Field(ge=0, strict=True)]


class VieNeuPlan(BaseModel):
    totalTokens: Count
    remainingTokens: Count
    dailyRemaining: Count | None = None
    weeklyRemaining: Count | None = None
    dailyResetAt: datetime | None = None
    weeklyResetAt: datetime | None = None
    expiresAt: datetime | None = None


class VieNeuBalance(BaseModel):
    remaining: Count
    spendableTokens: Count
    totalRemainingTokens: Count
    activeGrants: Count
    plan: VieNeuPlan | None = None
    shared: bool = False


class VieNeuCloud:
    def __init__(self, key: SecretStr | None):
        self.key = key
        self._voices: dict[str, str] = {}
        self._expires = 0.0

    def client(self) -> httpx.Client:
        key = self.key.get_secret_value().strip() if self.key else ""
        if not key or not key.isascii() or not key.isprintable():
            raise AppError("VIENEU_KEY", "Kiểm tra VIENEU_KEY trong backend/.env và khởi động lại.", 422)
        return httpx.Client(base_url=BASE_URL, headers={"Authorization": f"Bearer {key}"},
                            timeout=httpx.Timeout(120, connect=10), trust_env=False)

    @staticmethod
    def _request(client: httpx.Client, path: str, body: dict | None = None) -> httpx.Response:
        try:
            response = client.post(path, json=body) if body else client.get(path, timeout=10)
        except httpx.HTTPError as exc:
            raise AppError("VIENEU_CONNECTION", "Không kết nối được VieNeu Cloud. Kiểm tra mạng.", 502) from exc
        if response.status_code != 200:
            message = {
                400: "Kiểm tra nội dung, giọng và giới hạn của khóa thử nghiệm.",
                401: "VIENEU_KEY không hợp lệ hoặc đã hết hạn.",
                402: "Không đủ số dư.", 403: "Kiểm tra quyền và gói API.",
                429: "Đã vượt giới hạn yêu cầu. Hãy thử lại sau.",
            }.get(response.status_code, "Không thực hiện được yêu cầu.")
            raise AppError("VIENEU_API", f"VieNeu Cloud ({response.status_code}): {message}", 502)
        return response

    def balance(self) -> VieNeuBalance:
        with self.client() as client:
            response = self._request(client, "balance")
        try:
            data = response.json()
            balance = VieNeuBalance.model_validate(data)
            balance.shared = data.get("dedicatedCredit") is not None
            return balance
        except ValueError as exc:
            raise AppError("VIENEU_BALANCE", "Không đọc được số dư VieNeu.", 502) from exc

    def voices(self, *, verify: bool = False) -> dict[str, str]:
        if not verify and time.monotonic() < self._expires:
            return self._voices
        with self.client() as client:
            try:
                if verify:
                    ids = self._request(client, "audio/voices?engine=v4").json()["voices"]
                    if not isinstance(ids, list) or not ids:
                        raise ValueError
                data = self._request(client, "voices?engine=v4").json()
                if not isinstance(data, dict) or data.get("error"):
                    raise ValueError
                voices = {}
                for item in data["voices"]:
                    if item["engine"] != "v4":
                        continue
                    name = item["id"] if item.get("kind") == "cloned" else item["name"]
                    if not isinstance(name, str) or not name or len(name) > 100:
                        raise ValueError
                    voices[name] = item.get("description") or item["name"]
                if not voices:
                    raise ValueError
            except (ValueError, TypeError, KeyError) as exc:
                raise AppError("VIENEU_VOICES", "Không đọc được danh mục giọng VieNeu v4.", 502) from exc
        self._voices = voices
        self._expires = time.monotonic() + 600
        return voices

    def speak(self, client: httpx.Client, text: str, voice: str, output: Path) -> None:
        response = self._request(client, "audio/speech", {
            "model": MODEL_ID, "voice": voice, "input": text.strip(), "response_format": "pcm",
            "sample_rate": 48000,
        })
        pcm = response.content
        mime = response.headers.get("content-type", "").split(";")[0]
        if (mime not in ("audio/pcm", "application/octet-stream", "audio/L16") or not pcm or len(pcm) % 2
                or response.headers.get("x-sample-rate", "48000") != "48000"):
            raise AppError("VIENEU_AUDIO", "VieNeu không trả về âm thanh PCM hợp lệ.", 502)
        with wave.open(str(output), "wb") as clip:
            clip.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            clip.writeframes(pcm)
