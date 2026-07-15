from __future__ import annotations

from app.conversation.session_store import SessionStore
from app.conversation.state_machine import ConversationEngine
from app.inventory.repository import InventoryRepository
from app.models.conversation import ConversationStateName
from app.models.shoe import ShoeQuery, SizeReading, SizeSystem


def _query(**kwargs) -> ShoeQuery:
    defaults = dict(source="text", raw_input="test")
    defaults.update(kwargs)
    return ShoeQuery(**defaults)


class TestConversationEngineHappyPath:
    def test_full_match_goes_straight_to_purchase_intent(self, db_session):
        engine = ConversationEngine(InventoryRepository(db_session), max_clarification_attempts=2)
        store = SessionStore()
        session = store.get_or_create("wa1")

        query = _query(
            brand="Nike", model_name="Air Force 1",
            size=SizeReading(value=9.0, system=SizeSystem.US, confidence=0.9),
        )
        result = engine.handle_query(session, query)
        assert result.session.state == ConversationStateName.AWAITING_PURCHASE_INTENT
        assert "Found it" in result.replies[0].body

    def test_affirmative_purchase_intent_ends_conversation(self, db_session):
        engine = ConversationEngine(InventoryRepository(db_session))
        session = SessionStore().get_or_create("wa2")
        session.state = ConversationStateName.AWAITING_PURCHASE_INTENT
        result = engine.handle_purchase_intent_reply(session, affirmative=True)
        assert result.session.state == ConversationStateName.ENDED

    def test_negative_purchase_intent_returns_to_awaiting_query(self, db_session):
        engine = ConversationEngine(InventoryRepository(db_session))
        session = SessionStore().get_or_create("wa3")
        session.state = ConversationStateName.AWAITING_PURCHASE_INTENT
        result = engine.handle_purchase_intent_reply(session, affirmative=False)
        assert result.session.state == ConversationStateName.AWAITING_QUERY


class TestConversationEngineClarification:
    def test_missing_model_triggers_clarification(self, db_session):
        engine = ConversationEngine(InventoryRepository(db_session))
        session = SessionStore().get_or_create("wa4")
        result = engine.handle_query(session, _query())
        assert result.session.state == ConversationStateName.AWAITING_MODEL_CLARIFICATION

    def test_missing_size_triggers_size_clarification(self, db_session):
        engine = ConversationEngine(InventoryRepository(db_session))
        session = SessionStore().get_or_create("wa5")
        result = engine.handle_query(session, _query(brand="Nike", model_name="Air Force 1"))
        assert result.session.state == ConversationStateName.AWAITING_SIZE_CONFIRMATION

    def test_size_only_reply_merges_with_prior_brand_model(self, db_session):
        engine = ConversationEngine(InventoryRepository(db_session))
        session = SessionStore().get_or_create("wa6")
        engine.handle_query(session, _query(brand="Nike", model_name="Air Force 1"))
        result = engine.handle_query(
            session, _query(size=SizeReading(value=9.0, system=SizeSystem.US, confidence=0.9))
        )
        assert result.session.state == ConversationStateName.AWAITING_PURCHASE_INTENT


class TestConversationEngineLoopPrevention:
    def test_repeated_ambiguous_model_queries_trigger_fallback(self, db_session):
        engine = ConversationEngine(InventoryRepository(db_session), max_clarification_attempts=2)
        session = SessionStore().get_or_create("wa7")

        # 1st ambiguous message -> ask
        r1 = engine.handle_query(session, _query())
        assert r1.session.state == ConversationStateName.AWAITING_MODEL_CLARIFICATION

        # 2nd identical-kind ambiguous message -> ask again (attempt 2, still <= max)
        r2 = engine.handle_query(session, _query())
        assert r2.session.state == ConversationStateName.AWAITING_MODEL_CLARIFICATION

        # 3rd identical-kind ambiguous message -> exceeds max_clarification_attempts -> fallback
        r3 = engine.handle_query(session, _query())
        assert r3.session.state == ConversationStateName.HANDOFF_TO_HUMAN

    def test_fallback_never_asks_the_same_question_forever(self, db_session):
        """Regression guard: the bot must not loop past the configured max attempts."""
        engine = ConversationEngine(InventoryRepository(db_session), max_clarification_attempts=2)
        session = SessionStore().get_or_create("wa8")

        states_seen = []
        for _ in range(6):
            result = engine.handle_query(session, _query())
            states_seen.append(result.session.state)
            if result.session.state == ConversationStateName.HANDOFF_TO_HUMAN:
                break

        assert ConversationStateName.HANDOFF_TO_HUMAN in states_seen
        # Fallback must occur at or before the 4th turn given max_attempts=2.
        assert states_seen.index(ConversationStateName.HANDOFF_TO_HUMAN) <= 3

    def test_switching_clarification_kind_resets_attempt_counter(self, db_session):
        engine = ConversationEngine(InventoryRepository(db_session), max_clarification_attempts=2)
        session = SessionStore().get_or_create("wa9")

        engine.handle_query(session, _query())  # model clarification, attempt 1
        r2 = engine.handle_query(session, _query(brand="Nike", model_name="Air Force 1"))
        # Now brand/model resolved -> size clarification is a *different* kind,
        # so its own attempt counter starts fresh at 1, not continuing model's count.
        assert r2.session.state == ConversationStateName.AWAITING_SIZE_CONFIRMATION
        assert session.clarification_attempts == 1


class TestConversationEnginePartialMatches:
    def test_partial_size_match_stays_in_awaiting_query(self, db_session):
        engine = ConversationEngine(InventoryRepository(db_session))
        session = SessionStore().get_or_create("wa10")
        query = _query(
            brand="Nike", model_name="Air Force 1",
            size=SizeReading(value=13.0, system=SizeSystem.US, confidence=0.9),
        )
        result = engine.handle_query(session, query)
        assert result.session.state == ConversationStateName.AWAITING_QUERY
        assert "don't have" in result.replies[0].body


class TestConversationEngineCategoryBrowse:
    def test_category_browse_lists_models(self, db_session):
        engine = ConversationEngine(InventoryRepository(db_session))
        session = SessionStore().get_or_create("wa11")
        result = engine.enter_category_browse(session)
        assert result.session.state == ConversationStateName.CATEGORY_BROWSE
        assert "Air Force 1" in result.replies[0].body or "Samba" in result.replies[0].body
