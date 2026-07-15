"""
Top-level orchestration: turns one inbound WhatsApp message into a ShoeQuery
(via NLP or vision+OCR) and runs it through the ConversationEngine.

This module is intentionally the single place that wires together:
    text message  -> nlp.text_parser
    image message -> vision.image_analyzer + vision.ocr
    either        -> conversation.state_machine

Both the real webhook router and the local demo harness (run_local_demo.py)
call this same `process_incoming_message` function, so behaviour is
guaranteed identical between "real WhatsApp" and "local simulation" --
exactly what the demo deliverable (spec 4.2) needs to show.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import Settings
from app.conversation.session_store import SessionStore
from app.conversation.state_machine import ConversationEngine, EngineResult
from app.inventory.repository import InventoryRepository
from app.models.conversation import BotReply, ConversationStateName
from app.models.shoe import ShoeQuery
from app.nlp.text_parser import TextQueryParser, llm_assisted_parse
from app.vision.image_analyzer import get_image_analyzer
from app.vision.ocr import get_size_tag_ocr

logger = logging.getLogger(__name__)

_AFFIRMATIVE = {"yes", "y", "yeah", "yep", "sure", "ok", "okay", "confirm", "proceed"}
_NEGATIVE = {"no", "n", "nope", "cancel", "not now"}
_BROWSE = {"browse", "categories", "category"}


def build_shoe_query_from_text(text: str, settings: Settings) -> ShoeQuery:
    if settings.use_llm_for_text_parsing and settings.openai_api_key:
        llm_result = llm_assisted_parse(text, api_key=settings.openai_api_key)
        if llm_result is not None and (llm_result.brand or llm_result.model_name or llm_result.size.is_usable):
            return llm_result
    return TextQueryParser().parse(text)


def build_shoe_query_from_image(image_path: Path, caption: str | None, settings: Settings) -> ShoeQuery:
    analyzer = get_image_analyzer(settings)
    ocr = get_size_tag_ocr(settings)

    vision_result = analyzer.analyze(image_path, caption=caption)
    size_reading = vision_result.size_reading

    if not size_reading.is_usable:
        ocr_result = ocr.read(image_path)
        if ocr_result.size_reading.is_usable:
            size_reading = ocr_result.size_reading

    if not size_reading.is_usable and caption:
        # The size tag wasn't legible in the photo itself, but the customer
        # may have typed the size directly in the photo's caption
        # (e.g. "Adidas Samba, size US 8") -- a legitimate text signal that
        # is independent of (and doesn't substitute for) the vision pipeline.
        from app.vision.ocr import parse_size_from_text

        caption_size = parse_size_from_text(caption)
        if caption_size.is_usable:
            size_reading = caption_size

    return ShoeQuery(
        source="image",
        brand=vision_result.brand,
        model_name=vision_result.model_name,
        size=size_reading,
        condition_score=vision_result.condition_score,
        raw_input=caption or "[image]",
    )


def process_incoming_message(
    *,
    wa_id: str,
    text: str | None,
    image_path: Path | None,
    image_caption: str | None,
    db: Session,
    session_store: SessionStore,
    settings: Settings,
) -> EngineResult:
    """
    Single entry point used by both the webhook router and the local demo.
    Exactly one of `text` / `image_path` should be provided.
    """
    session = session_store.get_or_create(wa_id)
    repo = InventoryRepository(db)
    engine = ConversationEngine(repo, max_clarification_attempts=settings.max_clarification_attempts)

    normalized = (text or "").strip().lower()

    # Loop-prevention fallback commands, available any time.
    if normalized in _BROWSE:
        result = engine.enter_category_browse(session)
        session_store.save(result.session)
        return result

    if session.state == ConversationStateName.AWAITING_PURCHASE_INTENT and text is not None:
        if normalized in _AFFIRMATIVE:
            result = engine.handle_purchase_intent_reply(session, affirmative=True)
            session_store.save(result.session)
            return result
        if normalized in _NEGATIVE:
            result = engine.handle_purchase_intent_reply(session, affirmative=False)
            session_store.save(result.session)
            return result
        # Anything else while awaiting purchase intent: treat as a new query
        # (e.g. "actually show me size 10 instead").

    if session.state in (
        ConversationStateName.HANDOFF_TO_HUMAN,
    ) and text is not None and normalized not in _BROWSE:
        # Once handed off, stop auto-responding with product logic; a human
        # takes over. We still acknowledge, without re-entering the loop.
        result = EngineResult(
            replies=[
                BotReply(
                    to=wa_id,
                    body="Our team has been notified and will reply here shortly. Thanks for your patience!",
                    new_state=ConversationStateName.HANDOFF_TO_HUMAN,
                )
            ],
            session=session,
        )
        session_store.save(result.session)
        return result

    if image_path is not None:
        query = build_shoe_query_from_image(image_path, image_caption, settings)
    else:
        query = build_shoe_query_from_text(text or "", settings)

    result = engine.handle_query(session, query)
    session_store.save(result.session)
    return result


def extract_size_from_free_reply(text: str) -> str | None:
    """Small helper for logging/tests: does this reply look like a size?"""
    return text if re.search(r"\d", text) else None
