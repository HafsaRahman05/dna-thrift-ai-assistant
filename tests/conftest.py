from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.inventory.models_db import Base
from app.inventory.seed_data import seed_inventory


@pytest.fixture()
def settings() -> Settings:
    return Settings(
        vision_provider="heuristic",
        ocr_provider="heuristic",
        database_url="sqlite:///:memory:",
        max_clarification_attempts=2,
        whatsapp_access_token="",
        whatsapp_phone_number_id="",
    )


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    seed_inventory(session, reset=False)
    try:
        yield session
    finally:
        session.close()
