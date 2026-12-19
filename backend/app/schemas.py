from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .pipeline.types import DEFAULT_SUBTITLE_BOTTOM_PCT


class MaskOptions(BaseModel):
    enabled: bool = False
    y: float = Field(0.83, ge=0, le=1)
    height: float = Field(0.15, gt=0, le=1)

    @model_validator(mode="after")
    def _fits(self):
        if self.y + self.height > 1.0001:
            raise ValueError("y + height phải <= 1")
        return self


class Options(BaseModel):
    mask: MaskOptions = MaskOptions()
    font_size: int = Field(20, ge=10, le=60)
    subtitle_bottom_pct: int = Field(DEFAULT_SUBTITLE_BOTTOM_PCT, ge=4, le=70)
    subtitle_source: Literal["audio", "ocr", "compare"] = "audio"
    subtitle_placement: Literal["normal", "tracked"] | None = None
    translation_mode: Literal["separate", "joint"] = "separate"


class SourceChoice(BaseModel):
    source: Literal["audio", "ocr"]
    translation_mode: Literal["separate", "joint"] | None = None


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    filename: str
    status: str
    progress: int
    failed_step: str | None
    error: str | None
    options: dict
    outputs: list[Literal["mp4", "dub"]] = Field(default_factory=list)
    dub_voices: dict[str, str] = Field(default_factory=dict)
    default_dub_voice: str | None = None
    created_at: datetime
    updated_at: datetime


class SegmentIO(BaseModel):
    idx: int
    start_ms: int = Field(ge=0)
    end_ms: int
    zh: str
    vi: str = ""
    edited: bool = False
    dub_speed: float | None = Field(None, ge=1.0, le=3.0)
    dub_character: str | None = Field(None, min_length=1, max_length=64)
    excluded: bool = False


class DubCharacter(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=50)
    voice: str = Field(min_length=1, max_length=100)


class CharacterSegments(BaseModel):
    segments: list[SegmentIO]
    characters: list[DubCharacter] = Field(max_length=50)


class SpeakerTurn(BaseModel):
    speaker: str = Field(min_length=1, max_length=128)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)

    @model_validator(mode="after")
    def _valid_times(self):
        if self.end_ms <= self.start_ms:
            raise ValueError("Thời gian kết thúc phải sau bắt đầu.")
        return self


class TranslationOut(BaseModel):
    vi: str


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    message: str
    detail: str | None
    created_at: datetime


class MediaOut(BaseModel):
    size_bytes: int
    duration_ms: int
    width: int
    height: int
    has_audio: bool


class VideoDetails(BaseModel):
    job: JobOut
    media: MediaOut | None
    media_error: str | None
    transcript_sources: list[Literal["audio", "ocr"]]
    segment_count: int
    events: list[ActivityOut]


class GlossaryIn(BaseModel):
    zh: str = Field(min_length=1, max_length=200)
    vi: str = Field(min_length=1, max_length=200)


class GlossaryOut(GlossaryIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
