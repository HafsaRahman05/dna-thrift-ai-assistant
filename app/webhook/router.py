"""
FastAPI routes for the WhatsApp Cloud API webhook (spec 3.3).

GET  /webhook  -- verification handshake WhatsApp performs when you subscribe
                  your callback URL (checks hub.verify_token).
POST /webhook  -- receives inbound messages. Every payload is parsed into
                  WhatsAppWebhookPayload (Pydantic) before anything else
                  happens (spec 3.4); malformed payloads are logged and
                  dropped with a 200 (per Graph API requirements) rather than
                  propagated deeper into the system.
"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, Request, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.conversation.pipeline import process_incoming_message
from app.conversation.session_store import SessionStore, get_session_store
from app.inventory.db import get_db
from app.models.webhook import WebhookVerificationQuery, WhatsAppWebhookPayload
from app.webhook.whatsapp_client import WhatsAppClient

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/webhook")
def verify_webhook(request: Request, settings: Settings = Depends(get_settings)) -> Response:
    try:
        query = WebhookVerificationQuery.model_validate(dict(request.query_params))
    except ValidationError as exc:
        logger.warning("Webhook verification request missing expected params: %s", exc)
        return Response(status_code=400, content="Bad verification request")

    if query.hub_mode == "subscribe" and query.hub_verify_token == settings.whatsapp_verify_token:
        return Response(status_code=200, content=query.hub_challenge)

    logger.warning("Webhook verification failed: token mismatch")
    return Response(status_code=403, content="Verification failed")


@router.post("/webhook")
def receive_webhook(
    raw_payload: dict,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    try:
        payload = WhatsAppWebhookPayload.model_validate(raw_payload)
    except ValidationError as exc:
        # Spec 3.4: malformed/unexpected payloads are dropped immediately
        # with a clear internal log, never passed deeper into the system.
        logger.warning("Rejected malformed WhatsApp webhook payload: %s", exc)
        return Response(status_code=200, content="ignored: invalid payload")

    session_store = get_session_store(ttl_minutes=settings.session_ttl_minutes)
    client = WhatsAppClient(settings)

    for message, _phone_number_id in payload.iter_messages():
        try:
            _handle_single_message(message, db, session_store, settings, client)
        except Exception:  # noqa: BLE001 -- one bad message must not break the batch
            logger.exception("Error handling inbound WhatsApp message id=%s", message.id)

    return Response(status_code=200, content="ok")


def _handle_single_message(message, db: Session, session_store: SessionStore, settings: Settings, client: WhatsAppClient) -> None:
    wa_id = message.from_
    text: str | None = None
    image_path: Path | None = None
    image_caption: str | None = None

    if message.type == "text" and message.text is not None:
        text = message.text.body
    elif message.type == "image" and message.image is not None:
        image_caption = message.image.caption
        tmp_dir = Path(tempfile.gettempdir()) / "dna_thrift_media"
        image_path = client.download_media(message.image.id, tmp_dir)
    else:
        client.send_text_message(
            wa_id,
            "I can only understand text messages or photos of shoes right now 🙂",
        )
        return

    result = process_incoming_message(
        wa_id=wa_id,
        text=text,
        image_path=image_path,
        image_caption=image_caption,
        db=db,
        session_store=session_store,
        settings=settings,
    )

    for reply in result.replies:
        client.send_text_message(reply.to, reply.body)
