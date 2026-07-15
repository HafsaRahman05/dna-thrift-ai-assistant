"""
Parses a free-text WhatsApp message into a structured ShoeQuery (spec 3.1/3.3).

Two layers:
1. `TextQueryParser` -- deterministic, rule-based extraction (brand keyword
   matching against the known catalogue + the shared size regex from
   app/vision/ocr.py + simple condition keyword spotting). This always runs
   and is what the state machine relies on for flow control.
2. Optional LLM assist (`use_llm_for_text_parsing=True`) -- if enabled and an
   OpenAI key is present, an LLM call can *propose* brand/model/condition
   for messages the rule-based parser can't handle (e.g. slangy phrasing).
   Its output is still funnelled through the same Pydantic ShoeQuery model
   and the conversation state machine still decides what happens next --
   per spec 3.3, "the flow control... must be deterministic, not left
   entirely to freeform LLM improvisation."
"""
from __future__ import annotations

import logging
import re

from app.models.shoe import ShoeQuery, SizeReading
from app.vision.ocr import parse_size_from_text

logger = logging.getLogger(__name__)

# Known catalogue brands/models -- in production this would be pulled live
# from the inventory DB (see inventory/repository.py: get_known_catalogue_terms),
# but is duplicated here as a static fallback list so the parser has zero
# hard dependency on the DB being reachable.
_KNOWN_BRANDS = ["Nike", "Adidas", "New Balance", "Converse", "Vans", "Puma", "Reebok"]
_KNOWN_MODELS = [
    "Air Jordan 1", "Air Jordan 4", "Air Force 1", "Dunk Low", "Air Max 90",
    "Stan Smith", "Ultraboost", "Samba", "Chuck Taylor", "Old Skool", "990", "550",
]

# "Jordan" is colloquially used as its own brand name by customers even though
# our catalogue stores these under brand="Nike" (as DNA Thrift's real
# inventory does). This maps model families to their catalogue brand so a
# message like "do you have any Jordans" or "Air Jordan 1" resolves to the
# correct brand for inventory lookup, instead of inventing a fake "Jordan"
# brand that would never match a DB row.
_MODEL_TO_BRAND: dict[str, str] = {
    "Air Jordan 1": "Nike", "Air Jordan 4": "Nike", "Air Force 1": "Nike",
    "Dunk Low": "Nike", "Air Max 90": "Nike",
    "Stan Smith": "Adidas", "Ultraboost": "Adidas", "Samba": "Adidas",
    "Chuck Taylor": "Converse", "Old Skool": "Vans", "990": "New Balance", "550": "New Balance",
}
_JORDAN_ALIAS_PATTERN = re.compile(r"\bjordans?\b", re.IGNORECASE)

_CONDITION_KEYWORDS = {
    # More specific phrases must come before their shorter substrings
    # (e.g. "heavily worn" before the bare "worn") since lookup is first-match.
    "brand new": 10, "deadstock": 10, "like new": 9, "barely worn": 9,
    "light wear": 8, "lightly used": 8, "gently used": 7,
    "moderate wear": 6, "used": 6,
    "heavily worn": 3, "heavy wear": 3, "beat up": 2, "rough shape": 2,
    "worn": 5,
}


class TextQueryParser:
    def parse(self, text: str, source: str = "text") -> ShoeQuery:
        text_norm = text.strip()
        lower = text_norm.lower()

        brand = self._find_first(lower, _KNOWN_BRANDS, text_norm)
        model_name = self._find_first(lower, _KNOWN_MODELS, text_norm)

        if not brand and model_name:
            brand = _MODEL_TO_BRAND.get(model_name)
        if not brand and not model_name and _JORDAN_ALIAS_PATTERN.search(lower):
            brand = "Nike"  # customer said "Jordans" generically -> our Jordan stock is under Nike

        size_reading = self._extract_size(text_norm)
        condition_score = self._extract_condition(lower)

        return ShoeQuery(
            source=source,
            brand=brand,
            model_name=model_name,
            size=size_reading,
            condition_score=condition_score,
            raw_input=text_norm,
        )

    @staticmethod
    def _find_first(lower_text: str, candidates: list[str], original: str) -> str | None:
        for candidate in candidates:
            if candidate.lower() in lower_text:
                return candidate
        return None

    @staticmethod
    def _extract_size(text: str) -> SizeReading:
        # "size 10", "US 9", "sz9.5" etc, via the shared parser
        reading = parse_size_from_text(text)
        if reading.value is not None:
            return reading
        # bare number fallback, e.g. "jordan 1 10.5" -- lower confidence since
        # there's no explicit unit/keyword anchoring it as a size.
        bare = re.search(r"\b([3-9]|1[0-5])(\.5)?\b", text)
        if bare:
            return SizeReading(
                value=float(bare.group(0)), system=reading.system,
                confidence=0.4, raw_text=bare.group(0),
            )
        return SizeReading()

    @staticmethod
    def _extract_condition(lower_text: str) -> int | None:
        for phrase, score in _CONDITION_KEYWORDS.items():
            if phrase in lower_text:
                return score
        match = re.search(r"(\d{1,2})\s*/\s*10", lower_text)
        if match:
            score = int(match.group(1))
            return max(1, min(10, score))
        return None


def llm_assisted_parse(text: str, api_key: str, model: str = "gpt-4o-mini") -> ShoeQuery | None:
    """
    Optional LLM-assisted extraction for messages the rule-based parser
    can't confidently handle. Returns None on any failure so the caller can
    fall back to the deterministic parser's result -- this function is never
    allowed to be the sole source of truth for conversation flow.
    """
    try:
        from openai import OpenAI
    except ImportError:
        logger.warning("use_llm_for_text_parsing=True but 'openai' package is not installed")
        return None

    try:
        client = OpenAI(api_key=api_key)
        prompt = (
            "Extract shoe shopping intent from this customer message as ONLY a JSON object "
            'with keys "brand", "model_name", "size_value" (number or null), '
            '"size_system" ("US"/"UK"/"EU"/null), "condition_score" (1-10 or null). '
            f"Message: {text!r}"
        )
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
            max_tokens=200,
        )
        import json

        raw = (response.choices[0].message.content or "{}").strip()
        raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        data = json.loads(raw)
    except Exception as exc:  # noqa: BLE001 -- any LLM/network failure just disables the assist
        logger.warning("LLM-assisted parsing failed, falling back to rule-based parser: %s", exc)
        return None

    from app.models.shoe import SizeSystem

    size_value = data.get("size_value")
    size_system_str = (data.get("size_system") or "UNKNOWN").upper()
    size_reading = SizeReading(
        value=float(size_value) if size_value is not None else None,
        system=SizeSystem(size_system_str) if size_system_str in SizeSystem.__members__ else SizeSystem.UNKNOWN,
        confidence=0.7 if size_value is not None else 0.0,
    )
    return ShoeQuery(
        source="text",
        brand=data.get("brand"),
        model_name=data.get("model_name"),
        size=size_reading,
        condition_score=data.get("condition_score"),
        raw_input=text,
    )
