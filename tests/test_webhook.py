from __future__ import annotations

import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("VISION_PROVIDER", "heuristic")
os.environ.setdefault("OCR_PROVIDER", "heuristic")
os.environ.setdefault("WHATSAPP_VERIFY_TOKEN", "test-verify-token")

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture()
def client():
    app = create_app()
    with TestClient(app) as c:
        yield c


class TestWebhookVerification:
    def test_correct_token_returns_challenge(self, client):
        response = client.get(
            "/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": "test-verify-token", "hub.challenge": "12345"},
        )
        assert response.status_code == 200
        assert response.text == "12345"

    def test_wrong_token_rejected(self, client):
        response = client.get(
            "/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "12345"},
        )
        assert response.status_code == 403

    def test_missing_params_returns_400(self, client):
        response = client.get("/webhook")
        assert response.status_code == 400


class TestWebhookReceive:
    def _text_payload(self, body: str, wa_id: str = "15550001111"):
        return {
            "object": "whatsapp_business_account",
            "entry": [{
                "id": "1",
                "changes": [{
                    "field": "messages",
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {"phone_number_id": "123"},
                        "messages": [{
                            "from": wa_id, "id": "wamid.1", "timestamp": "1",
                            "type": "text", "text": {"body": body},
                        }],
                    },
                }],
            }],
        }

    def test_valid_text_message_returns_200(self, client):
        response = client.post("/webhook", json=self._text_payload("hi, Nike Air Force 1 size 9"))
        assert response.status_code == 200

    def test_malformed_payload_dropped_gracefully(self, client):
        response = client.post("/webhook", json={"totally": "invalid"})
        assert response.status_code == 200  # Graph API requires 200 even for rejected payloads
        assert "invalid" in response.text

    def test_health_check(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
