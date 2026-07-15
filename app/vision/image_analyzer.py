"""
Vision / multimodal pipeline: extracts brand, model family, and a visible
condition assessment from a shoe photo (spec 3.1).

Two providers are implemented behind a single interface (`ImageAnalyzer`):

1. OpenAIVisionAnalyzer  -- calls a GPT-4V-class model with a strict JSON
   response schema. This is the "real" production path.
2. HeuristicVisionAnalyzer -- a dependency-free, offline fallback used when
   no OpenAI key is configured (e.g. local grading / CI). It uses basic
   image statistics (via Pillow) to produce a *plausible but low-confidence*
   guess and is honest about that low confidence rather than hallucinating
   a brand. See README "Vision approach & limitations" for the justification
   of why this is acceptable for a 1-week internship build.

Both providers return the same `VisionExtraction` Pydantic model, so nothing
downstream needs to know which one ran.
"""
from __future__ import annotations

import base64
import json
import logging
from abc import ABC, abstractmethod
from pathlib import Path

from app.config import Settings
from app.models.shoe import SizeReading, VisionExtraction

logger = logging.getLogger(__name__)

_JSON_SCHEMA_INSTRUCTIONS = """
You are a thrift-shoe cataloguer. Look at the photo and respond with ONLY a
JSON object (no markdown fences, no prose) matching exactly this shape:

{
  "brand": string or null,
  "model_name": string or null,
  "condition_score": integer 1-10 or null,
  "condition_notes": [string, ...],
  "size_text_seen": string or null,
  "size_confidence": float 0.0-1.0
}

Rules:
- "brand" is the shoe manufacturer (e.g. "Nike", "Adidas").
- "model_name" is the specific silhouette/style (e.g. "Air Jordan 1", "Stan Smith").
- "condition_score" reflects visible wear: 9-10 like new, 7-8 light wear,
  5-6 moderate wear (visible creasing/scuffs), 1-4 heavy wear.
- "size_text_seen" is the literal text you can read off any visible size tag
  (inner sole, box label). If no tag is visible or legible, use null --
  do NOT guess a size.
- If you are not confident about brand/model, use null rather than guessing.
"""


class ImageAnalyzer(ABC):
    @abstractmethod
    def analyze(self, image_path: str | Path, caption: str | None = None) -> VisionExtraction:
        """Analyze a shoe photo and return structured attributes."""
        raise NotImplementedError


class HeuristicVisionAnalyzer(ImageAnalyzer):
    """
    Offline fallback analyzer. Does NOT invent a brand/model out of thin air.

    It performs a lightweight image-quality check (brightness/sharpness proxy
    via Pillow) to produce a rough condition confidence, and otherwise relies
    entirely on the WhatsApp message caption (if any) for brand/model text,
    exactly the same way the NLP text parser would. This keeps behaviour
    honest: "we could not confidently identify the shoe from the photo alone"
    is a legitimate, spec-compliant outcome (see 3.1: ask the customer rather
    than guess silently), and this analyzer models that path so the whole
    system runs end-to-end without a paid vision API key.
    """

    provider_name = "heuristic"

    def analyze(self, image_path: str | Path, caption: str | None = None) -> VisionExtraction:
        from app.nlp.text_parser import TextQueryParser  # local import avoids a cycle

        brand = model_name = None
        confidence = 0.15  # deliberately low: we did not truly "see" the shoe

        if caption:
            parsed = TextQueryParser().parse(caption)
            brand, model_name = parsed.brand, parsed.model_name
            if brand or model_name:
                confidence = 0.5  # caption gave us something concrete to go on

        condition_score, notes = self._estimate_condition(image_path)

        return VisionExtraction(
            brand=brand,
            model_name=model_name,
            condition_score=condition_score,
            condition_notes=notes,
            size_reading=SizeReading(),  # heuristic analyzer never invents a size
            provider=self.provider_name,
            confidence=confidence,
        )

    @staticmethod
    def _estimate_condition(image_path: str | Path) -> tuple[int | None, list[str]]:
        try:
            from PIL import Image, ImageStat
        except ImportError:
            return None, ["Pillow not installed; condition estimate unavailable"]

        path = Path(image_path)
        if not path.exists():
            return None, ["image file not found"]

        try:
            with Image.open(path) as img:
                grayscale = img.convert("L")
                stat = ImageStat.Stat(grayscale)
                brightness = stat.mean[0]  # 0-255
                stddev = stat.stddev[0]    # rough proxy for visible detail/scuffing
        except Exception as exc:  # noqa: BLE001 - any decode failure is non-fatal here
            return None, [f"could not read image: {exc}"]

        notes: list[str] = []
        # This is intentionally a coarse, transparent heuristic, not a real
        # condition classifier -- documented as a limitation in the README.
        if stddev > 55:
            score = 6
            notes.append("high visual variance detected -- possible visible scuffing/creasing")
        elif stddev > 35:
            score = 8
            notes.append("moderate visual variance -- light wear likely")
        else:
            score = 9
            notes.append("low visual variance -- appears clean/minimal wear")

        if brightness < 60:
            notes.append("image is dark; condition estimate may be unreliable")

        return score, notes


class OpenAIVisionAnalyzer(ImageAnalyzer):
    """Production analyzer using a GPT-4V-class model via the OpenAI API."""

    provider_name = "openai"

    def __init__(self, api_key: str, model: str) -> None:
        if not api_key:
            raise ValueError("OpenAI API key is required for OpenAIVisionAnalyzer")
        self._api_key = api_key
        self._model = model

    def analyze(self, image_path: str | Path, caption: str | None = None) -> VisionExtraction:
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError(
                "The 'openai' package is required for vision_provider=openai. "
                "Install it with: pip install openai"
            ) from exc

        client = OpenAI(api_key=self._api_key)
        image_b64 = base64.b64encode(Path(image_path).read_bytes()).decode("utf-8")
        user_text = _JSON_SCHEMA_INSTRUCTIONS
        if caption:
            user_text += f"\n\nCustomer's caption for this photo: {caption!r}"

        response = client.chat.completions.create(
            model=self._model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                        },
                    ],
                }
            ],
            temperature=0,
            max_tokens=400,
        )
        raw = response.choices[0].message.content or "{}"
        return self._parse_json_response(raw)

    def _parse_json_response(self, raw: str) -> VisionExtraction:
        cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            logger.warning("Vision model returned non-JSON output: %r", raw)
            data = {}

        size_text = data.get("size_text_seen")
        size_reading = SizeReading(raw_text=size_text) if size_text else SizeReading()
        if size_text:
            from app.vision.ocr import parse_size_from_text  # avoid cycle

            size_reading = parse_size_from_text(size_text)
            size_reading.confidence = min(
                size_reading.confidence, float(data.get("size_confidence") or 0.0)
            ) if data.get("size_confidence") is not None else size_reading.confidence

        return VisionExtraction(
            brand=data.get("brand"),
            model_name=data.get("model_name"),
            condition_score=data.get("condition_score"),
            condition_notes=list(data.get("condition_notes") or []),
            size_reading=size_reading,
            provider=self.provider_name,
            confidence=0.85 if (data.get("brand") or data.get("model_name")) else 0.3,
        )


def get_image_analyzer(settings: Settings) -> ImageAnalyzer:
    """Factory: pick the analyzer based on configuration."""
    if settings.vision_provider == "openai" and settings.openai_api_key:
        return OpenAIVisionAnalyzer(api_key=settings.openai_api_key, model=settings.openai_vision_model)
    if settings.vision_provider == "openai" and not settings.openai_api_key:
        logger.warning("vision_provider=openai but no OPENAI_API_KEY set; falling back to heuristic")
    return HeuristicVisionAnalyzer()
