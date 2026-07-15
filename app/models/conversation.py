"""
Pydantic models for conversation state (spec 3.3).

The state machine itself lives in app/conversation/state_machine.py; this
module only defines the *data shape* of a session so it can be validated,
logged, and (optionally) persisted the same way everything else in this
project is validated.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from app.models.shoe import ShoeQuery


class ConversationStateName(str, Enum):
    AWAITING_QUERY = "AWAITING_QUERY"
    IDENTIFYING_SHOE = "IDENTIFYING_SHOE"
    AWAITING_SIZE_CONFIRMATION = "AWAITING_SIZE_CONFIRMATION"
    AWAITING_MODEL_CLARIFICATION = "AWAITING_MODEL_CLARIFICATION"
    PRESENTING_RESULT = "PRESENTING_RESULT"
    AWAITING_PURCHASE_INTENT = "AWAITING_PURCHASE_INTENT"
    HANDOFF_TO_HUMAN = "HANDOFF_TO_HUMAN"
    CATEGORY_BROWSE = "CATEGORY_BROWSE"
    ENDED = "ENDED"


class ConversationSession(BaseModel):
    """Full persisted state for one customer's conversation."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    wa_id: str = Field(description="Customer's WhatsApp ID / phone number, the session key")
    state: ConversationStateName = ConversationStateName.AWAITING_QUERY
    pending_query: ShoeQuery | None = None
    last_clarification_kind: str | None = Field(
        default=None,
        description="What we last asked about, e.g. 'size' or 'model' -- used to detect repeats",
    )
    clarification_attempts: int = Field(default=0, ge=0)
    last_match_summary: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def touch(self) -> None:
        self.updated_at = datetime.now(timezone.utc)


class BotReply(BaseModel):
    """A single outbound message the conversation engine wants sent."""

    model_config = ConfigDict(extra="forbid")
    to: str
    body: str
    new_state: ConversationStateName
