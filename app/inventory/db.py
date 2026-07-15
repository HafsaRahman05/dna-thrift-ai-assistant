"""
Database engine + session management (SQLAlchemy). Defaults to SQLite so the
project runs with zero external services, but `DATABASE_URL` can point at
Postgres/MySQL/etc per spec 2 ("Any structured database").
"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.inventory.models_db import Base


def _ensure_sqlite_dir_exists(database_url: str) -> None:
    if database_url.startswith("sqlite:///"):
        db_path = database_url.replace("sqlite:///", "", 1)
        if db_path not in (":memory:",):
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)


def get_engine(settings: Settings | None = None):
    settings = settings or get_settings()
    _ensure_sqlite_dir_exists(settings.database_url)
    connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
    return create_engine(settings.database_url, connect_args=connect_args)


_engine = None
_SessionLocal: sessionmaker | None = None


def init_db(settings: Settings | None = None) -> None:
    """Create all tables if they don't already exist."""
    global _engine, _SessionLocal
    _engine = get_engine(settings)
    Base.metadata.create_all(bind=_engine)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False)


def get_session_factory() -> sessionmaker:
    if _SessionLocal is None:
        init_db()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Iterator[Session]:
    """FastAPI dependency: yields a DB session and always closes it."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
