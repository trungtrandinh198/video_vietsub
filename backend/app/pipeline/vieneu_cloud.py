import time
import wave
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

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


class SrtPlacement(BaseModel):
    index: Count
    scheduledStartMs: Count
    actualStartMs: Count
    windowMs: Count
    durationMs: Count
    speed: float = Field(gt=0, allow_inf_nan=False)


class SrtResult(BaseModel):
    success: Literal[True]
    cuesCount: Count
    audioUrl: str
    placements: list[SrtPlacement]


class VieNeuCloud:
    def __init__(self, key: SecretStr | None):
        self.key = key
        self._voices: dict[str, str] = {}
        self._voice_ids: dict[str, str] = {}
        self._expires = 0.0

    def client(self) -> httpx.Client:
        key = self.key.get_secret_value().strip() if self.key else ""
        if not key or not key.isascii() or not key.isprintable():
            raise AppError("VIENEU_KEY", "Kiểm tra VIENEU_KEY trong backend/.env và khởi động lại.", 422)
        return httpx.Client(base_url=BASE_URL, headers={"Authorization": f"Bearer {key}"},
                            timeout=httpx.Timeout(120, connect=10), trust_env=False)

    @staticmethod
    def _request(client: httpx.Client, path: str, body: dict | None = None, *, srt: bytes | None = None) -> httpx.Response:
        try:
            if srt is not None:
                response = client.post(path, data=body, files={"file": ("video.srt", srt, "application/x-subrip")},
                                       timeout=httpx.Timeout(1800, connect=10))
            else:
                response = client.post(path, json=body) if body else client.get(path, timeout=10)
        except httpx.HTTPError as exc:
            raise AppError("VIENEU_CONNECTION", "Không kết nối được VieNeu Cloud. Kiểm tra mạng.", 502) from exc
        if response.status_code != (201 if srt is not None else 200):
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
                voice_ids = {}
                for item in data["voices"]:
                    if item["engine"] != "v4":
                        continue
                    name = item["id"] if item.get("kind") == "cloned" else item["name"]
                    if not isinstance(name, str) or not name or len(name) > 100:
                        raise ValueError
                    voices[name] = item.get("description") or item["name"]
                    if item.get("kind") != "cloned" and isinstance(item.get("id"), str):
                        voice_ids[name] = item["id"]
                if not voices:
                    raise ValueError
            except (ValueError, TypeError, KeyError) as exc:
                raise AppError("VIENEU_VOICES", "Không đọc được danh mục giọng VieNeu v4.", 502) from exc
        self._voices = voices
        self._voice_ids = voice_ids
        self._expires = time.monotonic() + 600
        return voices

    def srt_voice_id(self, voice: str) -> str:
        self.voices()
        voice_id = self._voice_ids.get(voice)
        if not voice_id or voice_id.startswith("clone_"):
            raise AppError("BAD_VOICE", "SRT cần giọng thư viện. Chọn giọng khác hoặc chế độ Từng câu.", 422)
        return voice_id

    def speak_srt(self, content: bytes, voice_id: str, starts: list[int], output: Path) -> list[SrtPlacement]:
        with self.client() as client:
            response = self._request(client, "srt", {"voiceId": voice_id, "engine": "v4"}, srt=content)
        try:
            result = SrtResult.model_validate_json(response.content)
            url = httpx.URL(result.audioUrl)
            placements = sorted(result.placements, key=lambda p: p.index)
            if (url.scheme != "https" or not url.host or url.userinfo or result.cuesCount != len(starts)
                    or len(placements) != len(starts)
                    or any(p.index != i or p.scheduledStartMs != start or not p.durationMs
                           for i, (p, start) in enumerate(zip(placements, starts), 1))):
                raise ValueError
        except (ValueError, httpx.InvalidURL) as exc:
            raise AppError("VIENEU_SRT", "VieNeu trả về thiếu hoặc sai mốc lời thoại SRT.", 502) from exc
        # The signed download URL must never receive the API client's Authorization header.
        try:
            with httpx.stream("GET", url, timeout=120, trust_env=False) as audio:
                audio.raise_for_status()
                with output.open("wb") as target:
                    for chunk in audio.iter_bytes():
                        target.write(chunk)
        except httpx.HTTPError:
            raise AppError("VIENEU_AUDIO", "Không tải được WAV lồng tiếng từ VieNeu.", 502) from None
        try:
            with wave.open(str(output), "rb") as wav:
                if not wav.getnframes():
                    raise ValueError
                wav.setpos(wav.getnframes() - 1)
                if len(wav.readframes(1)) != wav.getnchannels() * wav.getsampwidth():
                    raise ValueError
        except (ValueError, EOFError, wave.Error) as exc:
            raise AppError("VIENEU_AUDIO", "VieNeu trả về WAV trống hoặc không hợp lệ.", 502) from exc
        return placements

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
