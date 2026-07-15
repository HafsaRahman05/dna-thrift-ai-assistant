from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.models.inventory import InventoryItem, MatchType, StockStatus
from app.models.shoe import ConditionLabel, ShoeQuery, SizeReading, SizeSystem
from app.models.webhook import WhatsAppWebhookPayload


class TestSizeReading:
    def test_is_usable_requires_confidence_and_value(self):
        assert SizeReading(value=9.0, confidence=0.9).is_usable is True
        assert SizeReading(value=9.0, confidence=0.2).is_usable is False
        assert SizeReading(value=None, confidence=0.9).is_usable is False


class TestConditionLabel:
    @pytest.mark.parametrize(
        "score,expected",
        [(10, ConditionLabel.LIKE_NEW), (9, ConditionLabel.LIKE_NEW), (8, ConditionLabel.LIGHT_WEAR),
         (7, ConditionLabel.LIGHT_WEAR), (6, ConditionLabel.MODERATE_WEAR), (5, ConditionLabel.MODERATE_WEAR),
         (4, ConditionLabel.HEAVY_WEAR), (1, ConditionLabel.HEAVY_WEAR), (None, ConditionLabel.UNKNOWN)],
    )
    def test_from_score(self, score, expected):
        assert ConditionLabel.from_score(score) == expected


class TestShoeQuery:
    def test_is_sufficient_for_lookup(self):
        assert ShoeQuery(source="text", brand="Nike", raw_input="x").is_sufficient_for_lookup
        assert ShoeQuery(source="text", model_name="Air Force 1", raw_input="x").is_sufficient_for_lookup
        assert not ShoeQuery(source="text", raw_input="x").is_sufficient_for_lookup

    def test_extra_fields_rejected(self):
        with pytest.raises(ValidationError):
            ShoeQuery(source="text", raw_input="x", not_a_field="oops")  # type: ignore[call-arg]

    def test_condition_score_bounds(self):
        with pytest.raises(ValidationError):
            ShoeQuery(source="text", raw_input="x", condition_score=11)
        with pytest.raises(ValidationError):
            ShoeQuery(source="text", raw_input="x", condition_score=0)


class TestInventoryItem:
    def _item(self, **overrides):
        base = dict(
            id=1, brand="Nike", model_name="Air Force 1", size_value=9.0, size_system="US",
            condition_score=9, base_price=100.0, quantity=3, description="",
        )
        base.update(overrides)
        return InventoryItem(**base)

    def test_condition_adjusted_price(self):
        item = self._item(condition_score=10, base_price=100.0)
        assert item.condition_adjusted_price == 100.0
        item6 = self._item(condition_score=6, base_price=100.0)
        assert item6.condition_adjusted_price == 72.0
        # Same model/size, different condition -> different price (spec 3.2).
        item9 = self._item(condition_score=9, base_price=100.0)
        assert item9.condition_adjusted_price != item6.condition_adjusted_price

    def test_stock_status_thresholds(self):
        assert self._item(quantity=0).stock_status == StockStatus.OUT_OF_STOCK
        assert self._item(quantity=2).stock_status == StockStatus.LOW_STOCK
        assert self._item(quantity=5).stock_status == StockStatus.IN_STOCK

    def test_price_and_quantity_must_be_positive(self):
        with pytest.raises(ValidationError):
            self._item(base_price=0)
        with pytest.raises(ValidationError):
            self._item(quantity=-1)


class TestWebhookPayloadValidation:
    def test_valid_text_payload_parses(self):
        raw = {
            "object": "whatsapp_business_account",
            "entry": [{
                "id": "1",
                "changes": [{
                    "field": "messages",
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {"phone_number_id": "123"},
                        "messages": [{
                            "from": "15550001111", "id": "wamid.1", "timestamp": "1",
                            "type": "text", "text": {"body": "hello"},
                        }],
                    },
                }],
            }],
        }
        payload = WhatsAppWebhookPayload.model_validate(raw)
        messages = payload.iter_messages()
        assert len(messages) == 1
        assert messages[0][0].text.body == "hello"

    def test_wrong_object_type_rejected(self):
        with pytest.raises(ValidationError):
            WhatsAppWebhookPayload.model_validate({"object": "not_whatsapp", "entry": []})

    def test_missing_required_field_rejected(self):
        with pytest.raises(ValidationError):
            WhatsAppWebhookPayload.model_validate({"object": "whatsapp_business_account", "entry": [
                {"id": "1", "changes": [{"field": "messages", "value": {"messaging_product": "whatsapp"}}]}
            ]})

    def test_completely_malformed_payload_rejected(self):
        with pytest.raises(ValidationError):
            WhatsAppWebhookPayload.model_validate({"garbage": True})

    def test_image_message_requires_image_mime_type(self):
        raw = {
            "object": "whatsapp_business_account",
            "entry": [{
                "id": "1",
                "changes": [{
                    "field": "messages",
                    "value": {
                        "messaging_product": "whatsapp",
                        "metadata": {"phone_number_id": "123"},
                        "messages": [{
                            "from": "1", "id": "2", "timestamp": "1", "type": "image",
                            "image": {"id": "m1", "mime_type": "application/pdf"},
                        }],
                    },
                }],
            }],
        }
        with pytest.raises(ValidationError):
            WhatsAppWebhookPayload.model_validate(raw)
