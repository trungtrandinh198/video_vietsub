from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .pipeline.types import DEFAULT_SUBTITLE_BOTTOM_PCT, DEFAULT_WATERMARK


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
    watermark: str = Field(DEFAULT_WATERMARK, max_length=80, pattern=r"^[^\r\n\x00]*$")
    mask: MaskOptions = MaskOptions()
    font_size: int = Field(20, ge=10, le=60)
    subtitle_bottom_pct: int = Field(DEFAULT_SUBTITLE_BOTTOM_PCT, ge=4, le=70)
    subtitle_source: Literal["audio", "ocr", "compare"] = "audio"
    subtitle_placement: Literal["normal", "tracked"] | None = None
    translation_mode: Literal["separate", "joint"] | None = None


class SourceChoice(BaseModel):
    source: Literal["audio", "ocr"]
    translation_mode: Literal["separate", "joint"] | None = None


class RecognitionChoice(BaseModel):
    source: Literal["audio", "ocr", "compare"]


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
    dub_cloud: bool = False
    dub_error: str | None = None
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
    excluded: bool = False


class TranslationOut(BaseModel):
    vi: str


class TranslationBatchOut(BaseModel):
    translations: dict[int, str]
    errors: dict[int, str]


class TranslationRequest(BaseModel):
    instructions: str = Field("", max_length=2000)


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
    has_translation: bool
    events: list[ActivityOut]


class GlossaryIn(BaseModel):
    zh: str = Field(min_length=1, max_length=200)
    vi: str = Field(min_length=1, max_length=200)


class GlossaryOut(GlossaryIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class DialectRule(BaseModel):
    source: str = Field(min_length=1, max_length=100)
    target: str = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _trim(self):
        self.source = self.source.strip()
        self.target = self.target.strip()
        if not self.source or not self.target or any(c in self.source + self.target for c in "\r\n"):
            raise ValueError("Từ gốc và từ thay thế phải có nội dung trên một dòng.")
        return self


class DialectPackIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    rules: list[DialectRule] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _validate_pack(self):
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("Tên bộ từ không được để trống.")
        sources = [rule.source.casefold() for rule in self.rules]
        if len(set(sources)) != len(sources):
            raise ValueError("Từ gốc không được trùng nhau.")
        return self


class DialectPackOut(DialectPackIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
