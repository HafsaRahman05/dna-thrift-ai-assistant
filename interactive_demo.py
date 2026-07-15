"""
Interactive DNA Thrift AI Chatbot Demo

Run:
    python interactive_demo.py

Commands:
    exit                -> Quit
    image <path>        -> Send an image
    image <path> | text -> Send image with caption

Examples:
    Nike Air Force 1 size 9
    image data/sample_images/sample_shoe_1.jpg
    image data/sample_images/sample_shoe_1.jpg | Adidas Samba size 8
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import get_settings
from app.conversation.pipeline import process_incoming_message
from app.conversation.session_store import SessionStore
from app.inventory.db import get_session_factory, init_db
from app.inventory.seed_data import seed_inventory
from app.utils.logger import configure_logging


def main():
    settings = get_settings()

    configure_logging(settings.log_level)

    init_db(settings)

    session_factory = get_session_factory()
    db = session_factory()

    seed_inventory(db, reset=True)

    store = SessionStore(
        ttl_minutes=settings.session_ttl_minutes
    )

    wa_id = "interactive-user"

    print("=" * 70)
    print("🤖 DNA Thrift AI Chatbot")
    print("=" * 70)
    print("Type your message.")
    print("Type 'exit' to quit.")
    print()
    print("For image:")
    print("image data/sample_images/sample_shoe_1.jpg")
    print()
    print("Or with caption:")
    print("image data/sample_images/sample_shoe_1.jpg | Adidas Samba size US 8")
    print("=" * 70)

    while True:

        user = input("\n🧑 You: ").strip()

        if not user:
            continue

        if user.lower() == "exit":
            print("\n👋 Goodbye!")
            break

        image_path = None
        image_caption = None
        text = None

        if user.startswith("image "):

            payload = user[6:].strip()

            if "|" in payload:
                img, cap = payload.split("|", 1)
                image_path = Path(img.strip())
                image_caption = cap.strip()
            else:
                image_path = Path(payload)

            if not image_path.exists():
                print("❌ Image not found.")
                continue

        else:
            text = user

        try:

            result = process_incoming_message(
                wa_id=wa_id,
                text=text,
                image_path=image_path,
                image_caption=image_caption,
                db=db,
                session_store=store,
                settings=settings,
            )

            if not result.replies:
                print("\n🤖 Bot: (No reply)")
            else:
                for reply in result.replies:
                    print(f"\n🤖 Bot: {reply.body}")

        except Exception as e:
            print("\n❌ Error:")
            print(e)

    db.close()


if __name__ == "__main__":
    main()
    