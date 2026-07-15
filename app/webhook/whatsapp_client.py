"""
Thin client around the WhatsApp Cloud API (Graph API) for sending text
messages and downloading inbound media (photos).

Kept intentionally small and swappable: `WhatsAppClient` is the only place
in the codebase that knows about Graph API URLs/auth, so the webhook router
and conversation engine never touch HTTP directly.
"""
from __future__ import annotations

import logging
from pathlib import Path

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class WhatsAppClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._base_url = (
            f"{settings.whatsapp_graph_base_url}/{settings.whatsapp_api_version}"
        )
        self._headers = {
            "Authorization": f"Bearer {settings.whatsapp_access_token}",
            "Content-Type": "application/json",
        }

    def send_text_message(self, to: str, body: str) -> dict:
        """Send a plain text WhatsApp message. Returns the raw Graph API response."""
        if not self._settings.whatsapp_access_token or not self._settings.whatsapp_phone_number_id:
            logger.info("[SIMULATED SEND] to=%s body=%s", to, body)
            return {"simulated": True, "to": to, "body": body}

        url = f"{self._base_url}/{self._settings.whatsapp_phone_number_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": to,
            "type": "text",
            "text": {"body": body},
        }
        with httpx.Client(timeout=15.0) as client:
            response = client.post(url, headers=self._headers, json=payload)
            response.raise_for_status()
            return response.json()

    def download_media(self, media_id: str, dest_dir: str | Path) -> Path:
        """
        Two-step Graph API media download: first resolve the media_id to a
        temporary URL, then fetch the bytes.
        """
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)

        if not self._settings.whatsapp_access_token:
            raise RuntimeError(
                "Cannot download real WhatsApp media without WHATSAPP_ACCESS_TOKEN configured. "
                "Use the local simulation harness (run_local_demo.py) instead."
            )

        with httpx.Client(timeout=30.0) as client:
            meta_resp = client.get(
                f"{self._base_url}/{media_id}",
                headers={"Authorization": self._headers["Authorization"]},
            )
            meta_resp.raise_for_status()
            media_url = meta_resp.json()["url"]

            file_resp = client.get(media_url, headers={"Authorization": self._headers["Authorization"]})
            file_resp.raise_for_status()

            dest_path = dest_dir / f"{media_id}.jpg"
            dest_path.write_bytes(file_resp.content)
            return dest_path
