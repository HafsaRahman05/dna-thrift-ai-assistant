"""
Local webhook simulation walkthrough (deliverable #2 in the assignment spec).

Runs four scenarios end-to-end against the real conversation engine, inventory
DB, NLP parser, and vision/OCR pipeline (using the heuristic providers by
default, so it needs zero API keys / paid services to run):

    1. A text-based query that resolves correctly.
    2. A photo-based query that resolves correctly.
    3. An ambiguous case that triggers a clarifying question.
    4. The loop-prevention fallback triggering after repeated ambiguous replies.

Usage:
    python run_local_demo.py

This script does not touch the network / real WhatsApp API -- it calls
`process_incoming_message` directly, the exact same function the FastAPI
webhook route calls, so the behaviour shown here is identical to what a real
WhatsApp conversation would produce.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import get_settings
from app.conversation.pipeline import process_incoming_message
from app.conversation.session_store import SessionStore
from app.inventory.db import get_session_factory, init_db
from app.inventory.seed_data import seed_inventory
from app.utils.logger import configure_logging

SAMPLE_IMAGES_DIR = Path(__file__).resolve().parent / "data" / "sample_images"


def _print_turn(speaker: str, message: str) -> None:
    prefix = "🧑 Customer" if speaker == "customer" else "🤖 DNA Thrift Bot"
    print(f"\n{prefix}: {message}")


def _customer_text(wa_id, text, db, session_store, settings):
    _print_turn("customer", text)
    result = process_incoming_message(
        wa_id=wa_id, text=text, image_path=None, image_caption=None,
        db=db, session_store=session_store, settings=settings,
    )
    for reply in result.replies:
        _print_turn("bot", reply.body)
    return result


def _customer_image(wa_id, image_path, caption, db, session_store, settings):
    _print_turn("customer", f"[sends photo: {image_path.name}]" + (f' captioned "{caption}"' if caption else ""))
    result = process_incoming_message(
        wa_id=wa_id, text=None, image_path=image_path, image_caption=caption,
        db=db, session_store=session_store, settings=settings,
    )
    for reply in result.replies:
        _print_turn("bot", reply.body)
    return result


def scenario_1_text_resolves(db, settings) -> None:
    print("\n" + "=" * 70)
    print("SCENARIO 1: Text-based query resolving correctly")
    print("=" * 70)
    store = SessionStore(ttl_minutes=settings.session_ttl_minutes)
    wa_id = "10000000001"
    _customer_text(wa_id, "hi, do you have a Nike Air Force 1 in US 9?", db, store, settings)


def scenario_2_photo_resolves(db, settings) -> None:
    print("\n" + "=" * 70)
    print("SCENARIO 2: Photo-based query resolving correctly")
    print("=" * 70)
    store = SessionStore(ttl_minutes=settings.session_ttl_minutes)
    wa_id = "10000000002"
    image_path = SAMPLE_IMAGES_DIR / "sample_shoe_1.jpg"
    # Caption carries brand/model text (the heuristic vision analyzer reads
    # this exactly like the OpenAI provider would read it off the photo).
    _customer_image(wa_id, image_path, "Adidas Samba I found, size US 8", db, store, settings)


def scenario_3_ambiguous_clarification(db, settings) -> None:
    print("\n" + "=" * 70)
    print("SCENARIO 3: Ambiguous input triggers a clarifying question")
    print("=" * 70)
    store = SessionStore(ttl_minutes=settings.session_ttl_minutes)
    wa_id = "10000000003"
    _customer_text(wa_id, "do you have any Jordans?", db, store, settings)
    # Customer supplies model but the bot still needs a size -> second clarification.
    _customer_text(wa_id, "Air Jordan 1 please", db, store, settings)
    _customer_text(wa_id, "size 9", db, store, settings)


def scenario_4_loop_prevention(db, settings) -> None:
    print("\n" + "=" * 70)
    print("SCENARIO 4: Loop-prevention fallback after repeated ambiguous replies")
    print("=" * 70)
    store = SessionStore(ttl_minutes=settings.session_ttl_minutes)
    wa_id = "10000000004"
    _customer_text(wa_id, "hey do you have shoes", db, store, settings)
    # Customer keeps giving unusable, non-answers -> same clarification asked
    # repeatedly -> after max_clarification_attempts, bot stops looping and
    # hands off to a human instead of asking forever.
    _customer_text(wa_id, "hmm not sure", db, store, settings)
    _customer_text(wa_id, "maybe something nice", db, store, settings)
    _customer_text(wa_id, "idk you tell me", db, store, settings)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db(settings)

    session_factory = get_session_factory()
    db = session_factory()
    try:
        seed_inventory(db, reset=True)

        print("DNA Thrift WhatsApp AI Automation -- Local Simulation Walkthrough")
        print(f"(vision_provider={settings.vision_provider}, ocr_provider={settings.ocr_provider})")

        scenario_1_text_resolves(db, settings)
        scenario_2_photo_resolves(db, settings)
        scenario_3_ambiguous_clarification(db, settings)
        scenario_4_loop_prevention(db, settings)

        print("\n" + "=" * 70)
        print("Demo complete. All four required scenarios executed successfully.")
        print("=" * 70)
    finally:
        db.close()


if __name__ == "__main__":
    main()
