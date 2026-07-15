"""
Session storage for conversation state, keyed by WhatsApp ID.

This ships with a simple in-memory store, which is sufficient for the 1-week
build/demo (and for unit tests). It's isolated behind `SessionStore` so a
production deployment can swap in Redis/DB-backed storage without touching
the state machine at all.
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

from app.models.conversation import ConversationSession, ConversationStateName


class SessionStore:
    def __init__(self, ttl_minutes: int = 60) -> None:
        self._sessions: dict[str, ConversationSession] = {}
        self._lock = threading.Lock()
        self._ttl = timedelta(minutes=ttl_minutes)

    def get_or_create(self, wa_id: str) -> ConversationSession:
        with self._lock:
            session = self._sessions.get(wa_id)
            if session is None or self._is_expired(session):
                session = ConversationSession(wa_id=wa_id)
                self._sessions[wa_id] = session
            return session

    def save(self, session: ConversationSession) -> None:
        session.touch()
        with self._lock:
            self._sessions[session.wa_id] = session

    def reset(self, wa_id: str) -> ConversationSession:
        with self._lock:
            session = ConversationSession(wa_id=wa_id)
            self._sessions[wa_id] = session
            return session

    def _is_expired(self, session: ConversationSession) -> bool:
        if session.state == ConversationStateName.ENDED:
            return True
        return datetime.now(timezone.utc) - session.updated_at > self._ttl

    def all_sessions(self) -> list[ConversationSession]:
        with self._lock:
            return list(self._sessions.values())


_default_store: SessionStore | None = None


def get_session_store(ttl_minutes: int = 60) -> SessionStore:
    global _default_store
    if _default_store is None:
        _default_store = SessionStore(ttl_minutes=ttl_minutes)
    return _default_store
