"""
Standalone script to create the database and seed it with sample inventory.

Run from the project root:
    python scripts/init_db.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings
from app.inventory.db import get_session_factory, init_db
from app.inventory.seed_data import seed_inventory
from app.utils.logger import configure_logging
import logging

logger = logging.getLogger(__name__)


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db(settings)

    session_factory = get_session_factory()
    db = session_factory()
    try:
        count = seed_inventory(db, reset=True)
        logger.info("Seeded %d inventory items into %s", count, settings.database_url)
        print(f"Database ready at {settings.database_url} with {count} inventory items.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
