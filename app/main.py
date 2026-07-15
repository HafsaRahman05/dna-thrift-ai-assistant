"""
FastAPI application entrypoint.

Run locally with:
    uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.orm import Session

from app.config import get_settings
from app.inventory.db import get_engine, get_session_factory, init_db
from app.inventory.seed_data import seed_inventory
from app.utils.logger import configure_logging
from app.webhook.router import router as webhook_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    init_db(settings)

    # Auto-seed an empty DB so a fresh clone "just works" for the demo.
    session_factory = get_session_factory()
    db: Session = session_factory()
    try:
        from app.inventory.models_db import InventoryItemDB

        if db.query(InventoryItemDB).count() == 0:
            seed_inventory(db, reset=False)
    finally:
        db.close()

    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="DNA Thrift Shoes — WhatsApp AI Automation",
        description="Multimodal WhatsApp shopping assistant for DNA Thrift.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.include_router(webhook_router)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
