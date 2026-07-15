"""
Pydantic models describing shoe attributes extracted from either a text
message or a photo, and the resulting structured query used to search
inventory (spec 3.1).
"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SizeSystem(str, Enum):
    US = "US"
    UK = "UK"
    EU = "EU"
    UNKNOWN = "UNKNOWN"


class ConditionLabel(str, Enum):
    """Coarse, human-facing condition bucket. Backed by a numeric score 1-10."""

    LIKE_NEW = "like_new"          # 9-10
    LIGHT_WEAR = "light_wear"      # 7-8
    MODERATE_WEAR = "moderate_wear"  # 5-6
    HEAVY_WEAR = "heavy_wear"      # 1-4
    UNKNOWN = "unknown"

    @classmethod
    def from_score(cls, score: int | None) -> "ConditionLabel":
        if score is None:
            return cls.UNKNOWN
        if score >= 9:
            return cls.LIKE_NEW
        if score >= 7:
            return cls.LIGHT_WEAR
        if score >= 5:
            return cls.MODERATE_WEAR
        return cls.HEAVY_WEAR


class SizeReading(BaseModel):
    """A size as read from text or OCR, with the confidence of that reading."""

    model_config = ConfigDict(extra="forbid")
    value: float | None = Field(default=None, description="Numeric size, e.g. 10 or 9.5")
    system: SizeSystem = SizeSystem.UNKNOWN
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    raw_text: str | None = Field(default=None, description="Original substring the size was parsed from")

    @property
    def is_usable(self) -> bool:
        """A size reading is usable for a lookup only if confident enough."""
        return self.value is not None and self.confidence >= 0.55


class VisionExtraction(BaseModel):
    """Structured output of the vision/multimodal pipeline for a single photo."""

    model_config = ConfigDict(extra="forbid")
    brand: str | None = None
    model_name: str | None = None
    condition_score: int | None = Field(default=None, ge=1, le=10)
    condition_notes: list[str] = Field(default_factory=list)
    size_reading: SizeReading = Field(default_factory=SizeReading)
    provider: str = Field(description="Which vision backend produced this, e.g. 'openai' or 'heuristic'")
    confidence: float = Field(default=0.0, ge=0.0, le=1.0, description="Overall extraction confidence")

    @property
    def condition_label(self) -> ConditionLabel:
        return ConditionLabel.from_score(self.condition_score)


class OCRResult(BaseModel):
    """Result of running OCR over an image region (e.g. an inner-sole size tag)."""

    model_config = ConfigDict(extra="forbid")
    raw_text: str = ""
    size_reading: SizeReading = Field(default_factory=SizeReading)
    provider: str = Field(description="'tesseract' or 'heuristic'")


class ShoeQuery(BaseModel):
    """
    The single, validated structured object used to search inventory,
    regardless of whether it originated from a text message or a photo.
    This is intentionally the *only* shape that ever reaches the inventory layer.
    """

    model_config = ConfigDict(extra="forbid")
    source: str = Field(description="'text' or 'image'")
    brand: str | None = None
    model_name: str | None = None
    size: SizeReading = Field(default_factory=SizeReading)
    condition_score: int | None = Field(default=None, ge=1, le=10)
    raw_input: str = Field(description="Original text or image caption, for logging/debugging")

    @model_validator(mode="after")
    def _at_least_something(self) -> "ShoeQuery":
        if not self.brand and not self.model_name and not self.size.is_usable:
            # Not fatal -- the conversation state machine decides what to do
            # (ask a clarifying question) -- but we flag it structurally.
            pass
        return self

    @property
    def is_sufficient_for_lookup(self) -> bool:
        """We need at least a brand or model name to attempt an inventory match."""
        return bool(self.brand or self.model_name)
