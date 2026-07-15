"""
Pydantic models for the WhatsApp Cloud API webhook payload.

Every inbound webhook POST is parsed into `WhatsAppWebhookPayload` before any
business logic runs (spec 3.4). If parsing fails, Pydantic raises a
`ValidationError`, which the webhook router catches and turns into a clean
HTTP 200 + internal log entry (WhatsApp requires webhooks to ack with 200 even
on rejection, otherwise it will keep retrying the same malformed payload).

Reference shape (trimmed to what we use):

{
  "object": "whatsapp_business_account",
  "entry": [{
    "id": "...",
    "changes": [{
      "value": {
        "messaging_product": "whatsapp",
        "metadata": {"display_phone_number": "...", "phone_number_id": "..."},
        "contacts": [{"profile": {"name": "..."}, "wa_id": "..."}],
        "messages": [{
          "from": "1555...",
          "id": "wamid...",
          "timestamp": "1234567890",
          "type": "text" | "image",
          "text": {"body": "..."},
          "image": {"id": "...", "mime_type": "image/jpeg", "sha256": "...", "caption": "..."}
        }]
      },
      "field": "messages"
    }]
  }]
}
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class WhatsAppTextBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    body: str = Field(min_length=1, max_length=4096)


class WhatsAppImageBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    mime_type: str
    sha256: str | None = None
    caption: str | None = None

    @field_validator("mime_type")
    @classmethod
    def must_be_image(cls, v: str) -> str:
        if not v.startswith("image/"):
            raise ValueError(f"Expected an image mime type, got '{v}'")
        return v


class WhatsAppMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    from_: str = Field(alias="from")
    timestamp: str
    type: Literal["text", "image", "interactive", "button", "unknown"] = "unknown"
    text: WhatsAppTextBody | None = None
    image: WhatsAppImageBody | None = None

    @field_validator("type", mode="before")
    @classmethod
    def default_unknown(cls, v: object) -> str:
        allowed = {"text", "image", "interactive", "button"}
        return v if v in allowed else "unknown"


class WhatsAppContactProfile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str | None = None


class WhatsAppContact(BaseModel):
    model_config = ConfigDict(extra="ignore")
    wa_id: str
    profile: WhatsAppContactProfile | None = None


class WhatsAppMetadata(BaseModel):
    model_config = ConfigDict(extra="ignore")
    display_phone_number: str | None = None
    phone_number_id: str


class WhatsAppValue(BaseModel):
    model_config = ConfigDict(extra="ignore")
    messaging_product: Literal["whatsapp"]
    metadata: WhatsAppMetadata
    contacts: list[WhatsAppContact] = Field(default_factory=list)
    messages: list[WhatsAppMessage] = Field(default_factory=list)


class WhatsAppChange(BaseModel):
    model_config = ConfigDict(extra="ignore")
    value: WhatsAppValue
    field: str


class WhatsAppEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    changes: list[WhatsAppChange] = Field(default_factory=list)


class WhatsAppWebhookPayload(BaseModel):
    """Top-level object WhatsApp posts to our webhook."""

    model_config = ConfigDict(extra="ignore")
    object: Literal["whatsapp_business_account"]
    entry: list[WhatsAppEntry] = Field(default_factory=list)

    def iter_messages(self) -> list[tuple[WhatsAppMessage, str]]:
        """Flatten to a list of (message, phone_number_id) tuples."""
        out: list[tuple[WhatsAppMessage, str]] = []
        for entry in self.entry:
            for change in entry.changes:
                if change.field != "messages":
                    continue
                phone_number_id = change.value.metadata.phone_number_id
                for msg in change.value.messages:
                    out.append((msg, phone_number_id))
        return out


class WebhookVerificationQuery(BaseModel):
    """Query params WhatsApp sends on GET during webhook subscription setup."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    hub_mode: str = Field(alias="hub.mode")
    hub_verify_token: str = Field(alias="hub.verify_token")
    hub_challenge: str = Field(alias="hub.challenge")
