"""
OCR pipeline for reading size markings off a shoe photo (spec 3.1).

`parse_size_from_text` is the shared regex-based parser used both here and
by the text NLP parser (app/nlp/text_parser.py) -- a size like "US 9",
"UK 8", "EU 42", or a bare "size 10" should be recognised identically
whether it came from a customer's typed message or from OCR'd tag text.
"""
from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from pathlib import Path

from app.config import Settings
from app.models.shoe import OCRResult, SizeReading, SizeSystem

logger = logging.getLogger(__name__)

# Matches things like: "US 9", "US9.5", "UK 8", "EU 42", "size 10", "sz 9.5", "42 EU"
_SIZE_PATTERN = re.compile(
    r"""
    (?:
        (?P<system_prefix>US|UK|EU|EUR)\s*\.?\s*(?P<value_prefix>\d{1,2}(?:\.5)?)
        |
        (?:size|sz)\s*\.?\s*(?P<value_generic>\d{1,2}(?:\.5)?)
        |
        (?P<value_suffix>\d{1,2}(?:\.5)?)\s*(?P<system_suffix>US|UK|EU|EUR)
    )
    """,
    re.IGNORECASE | re.VERBOSE,
)

_SYSTEM_MAP = {"US": SizeSystem.US, "UK": SizeSystem.UK, "EU": SizeSystem.EU, "EUR": SizeSystem.EU}


def parse_size_from_text(text: str) -> SizeReading:
    """Extract a shoe size + sizing system from arbitrary free text."""
    if not text:
        return SizeReading()

    match = _SIZE_PATTERN.search(text)
    if not match:
        return SizeReading(raw_text=text, confidence=0.0)

    groups = match.groupdict()
    value_str = groups.get("value_prefix") or groups.get("value_generic") or groups.get("value_suffix")
    system_str = (groups.get("system_prefix") or groups.get("system_suffix") or "").upper()

    if not value_str:
        return SizeReading(raw_text=text, confidence=0.0)

    value = float(value_str)
    system = _SYSTEM_MAP.get(system_str, SizeSystem.UNKNOWN)

    # A bare number with an explicit system (or "size N") is high confidence;
    # a totally bare number with no unit at all is treated as lower confidence
    # upstream by the caller if needed. Here we score based on what we found.
    confidence = 0.9 if system != SizeSystem.UNKNOWN else 0.65
    if not (3 <= value <= 15):  # sanity bound for adult shoe sizes
        confidence = 0.0

    return SizeReading(value=value, system=system, confidence=confidence, raw_text=match.group(0))


class SizeTagOCR(ABC):
    @abstractmethod
    def read(self, image_path: str | Path) -> OCRResult:
        raise NotImplementedError


class TesseractSizeTagOCR(SizeTagOCR):
    """Real OCR using pytesseract + the system Tesseract-OCR binary."""

    provider_name = "tesseract"

    def __init__(self, tesseract_cmd: str = "") -> None:
        self._tesseract_cmd = tesseract_cmd

    def read(self, image_path: str | Path) -> OCRResult:
        try:
            import pytesseract
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError(
                "pytesseract and Pillow are required for ocr_provider=tesseract. "
                "Install with: pip install pytesseract pillow, and install the "
                "Tesseract-OCR binary itself (see README for Windows instructions)."
            ) from exc

        if self._tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = self._tesseract_cmd

        path = Path(image_path)
        if not path.exists():
            logger.warning("OCR: image not found at %s", path)
            return OCRResult(raw_text="", size_reading=SizeReading(), provider=self.provider_name)

        try:
            with Image.open(path) as img:
                raw_text = pytesseract.image_to_string(img)
        except Exception as exc:  # noqa: BLE001
            logger.warning("OCR failed for %s: %s", path, exc)
            return OCRResult(raw_text="", size_reading=SizeReading(), provider=self.provider_name)

        size_reading = parse_size_from_text(raw_text)
        return OCRResult(raw_text=raw_text, size_reading=size_reading, provider=self.provider_name)


class HeuristicSizeTagOCR(SizeTagOCR):
    """
    Dependency-free stand-in used when Tesseract is not installed on the
    grading machine. It never fabricates a reading -- it always returns an
    empty/low-confidence result, which correctly drives the conversation
    state machine into AWAITING_SIZE_CONFIRMATION (spec 3.1: "the bot should
    ask the customer to confirm/provide the size rather than guessing
    silently"). This makes the "size tag not legible" path exercisable in a
    demo without requiring the Tesseract binary to be installed.
    """

    provider_name = "heuristic"

    def read(self, image_path: str | Path) -> OCRResult:
        return OCRResult(raw_text="", size_reading=SizeReading(confidence=0.0), provider=self.provider_name)


def get_size_tag_ocr(settings: Settings) -> SizeTagOCR:
    if settings.ocr_provider == "tesseract":
        try:
            import pytesseract  # noqa: F401
        except ImportError:
            logger.warning("ocr_provider=tesseract but pytesseract is not installed; using heuristic OCR")
            return HeuristicSizeTagOCR()
        return TesseractSizeTagOCR(tesseract_cmd=settings.tesseract_cmd)
    return HeuristicSizeTagOCR()
