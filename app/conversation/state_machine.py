"""
Deterministic conversation state machine (spec 3.3).

This is the ONLY thing that decides what state a conversation is in and what
happens next. An LLM may be used upstream (nlp/text_parser.py's optional
llm_assisted_parse) to turn a message into a structured ShoeQuery, but once
that ShoeQuery reaches this module, all branching is plain, auditable Python
-- no free-form LLM "decide what to say/do next" calls happen here.

Explicit states (spec 3.3):
    AWAITING_QUERY
    IDENTIFYING_SHOE               (transient / internal)
    AWAITING_SIZE_CONFIRMATION
    AWAITING_MODEL_CLARIFICATION   (extra state: brand/model itself unclear)
    PRESENTING_RESULT
    AWAITING_PURCHASE_INTENT
    HANDOFF_TO_HUMAN               (loop-prevention fallback)
    CATEGORY_BROWSE                (loop-prevention fallback, alternative)
    ENDED

Valid transitions are documented next to each handler method below and
summarised in ALLOWED_TRANSITIONS for tests/README to assert against.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.inventory.repository import InventoryRepository
from app.models.conversation import BotReply, ConversationSession, ConversationStateName
from app.models.inventory import InventoryItem, InventoryMatchResult, MatchType, StockStatus
from app.models.shoe import ShoeQuery

State = ConversationStateName

# Documents the state graph. Used by tests to assert the engine never emits
# an undocumented transition.
ALLOWED_TRANSITIONS: dict[State, set[State]] = {
    State.AWAITING_QUERY: {
        State.AWAITING_MODEL_CLARIFICATION,
        State.AWAITING_SIZE_CONFIRMATION,
        State.PRESENTING_RESULT,
        State.HANDOFF_TO_HUMAN,
        State.CATEGORY_BROWSE,
    },
    State.AWAITING_MODEL_CLARIFICATION: {
        State.AWAITING_MODEL_CLARIFICATION,
        State.AWAITING_SIZE_CONFIRMATION,
        State.PRESENTING_RESULT,
        State.HANDOFF_TO_HUMAN,
        State.CATEGORY_BROWSE,
    },
    State.AWAITING_SIZE_CONFIRMATION: {
        State.AWAITING_SIZE_CONFIRMATION,
        State.PRESENTING_RESULT,
        State.HANDOFF_TO_HUMAN,
        State.CATEGORY_BROWSE,
    },
    State.PRESENTING_RESULT: {
        State.AWAITING_PURCHASE_INTENT,
        State.AWAITING_QUERY,
    },
    State.AWAITING_PURCHASE_INTENT: {
        State.ENDED,
        State.AWAITING_QUERY,
    },
    State.HANDOFF_TO_HUMAN: {State.ENDED},
    State.CATEGORY_BROWSE: {State.AWAITING_QUERY, State.ENDED},
    State.ENDED: {State.AWAITING_QUERY},
}


@dataclass
class EngineResult:
    replies: list[BotReply]
    session: ConversationSession


class ConversationEngine:
    def __init__(self, repository: InventoryRepository, max_clarification_attempts: int = 2) -> None:
        self._repo = repository
        self._max_attempts = max_clarification_attempts

    # ------------------------------------------------------------------ #
    # Entry point
    # ------------------------------------------------------------------ #
    def handle_query(self, session: ConversationSession, query: ShoeQuery) -> EngineResult:
        """
        Main entry point: a new (or merged) ShoeQuery just came in from the
        NLP/vision layer while `session` is in whatever state it was in.
        """
        merged = self._merge_with_pending(session, query)

        if session.state in (
            State.AWAITING_PURCHASE_INTENT,
            State.HANDOFF_TO_HUMAN,
            State.CATEGORY_BROWSE,
            State.ENDED,
        ):
            # A fresh product query while we were mid-checkout/ended -> start over.
            session.state = State.AWAITING_QUERY
            session.clarification_attempts = 0
            session.last_clarification_kind = None

        return self._route(session, merged)

    def handle_purchase_intent_reply(self, session: ConversationSession, affirmative: bool) -> EngineResult:
        """Handle a yes/no reply while in AWAITING_PURCHASE_INTENT."""
        if affirmative:
            reply = self._reply(
                session, State.ENDED,
                "Awesome! I've flagged this for our team to confirm and arrange payment/shipping. "
                "Thank you for shopping DNA Thrift! 👟",
            )
        else:
            session.pending_query = None
            reply = self._reply(
                session, State.AWAITING_QUERY,
                "No problem! Let me know if you'd like to look for something else.",
            )
        session.clarification_attempts = 0
        session.last_clarification_kind = None
        return EngineResult(replies=[reply], session=session)

    # ------------------------------------------------------------------ #
    # Internal routing
    # ------------------------------------------------------------------ #
    def _route(self, session: ConversationSession, query: ShoeQuery) -> EngineResult:
        session.state = State.IDENTIFYING_SHOE  # transient/internal marker

        if not query.brand and not query.model_name:
            return self._handle_missing_model(session, query)

        if not query.size.is_usable:
            return self._handle_missing_size(session, query)

        # We have brand/model AND a usable size -> attempt inventory lookup.
        session.clarification_attempts = 0
        session.last_clarification_kind = None
        match = self._repo.find_match(query)
        return self._present_match(session, query, match)

    # ------------------------------------------------------------------ #
    # Clarification branches (with loop prevention)
    # ------------------------------------------------------------------ #
    def _handle_missing_model(self, session: ConversationSession, query: ShoeQuery) -> EngineResult:
        return self._ask_or_fallback(
            session, query, kind="model",
            question=(
                "I couldn't tell which shoe you're after 👟 Could you tell me the brand "
                "and model (e.g. \"Nike Air Force 1\"), or send a clear photo of the shoe?"
            ),
        )

    def _handle_missing_size(self, session: ConversationSession, query: ShoeQuery) -> EngineResult:
        shoe_desc = " ".join(filter(None, [query.brand, query.model_name])) or "that shoe"
        return self._ask_or_fallback(
            session, query, kind="size",
            question=(
                f"Got it, {shoe_desc}! What size is it (e.g. \"US 9\")? "
                "If it's a photo, I couldn't clearly read the size tag, so please confirm it."
            ),
        )

    def _ask_or_fallback(
        self, session: ConversationSession, query: ShoeQuery, *, kind: str, question: str
    ) -> EngineResult:
        session.pending_query = query

        is_repeat = session.last_clarification_kind == kind
        if is_repeat:
            session.clarification_attempts += 1
        else:
            session.clarification_attempts = 1
        session.last_clarification_kind = kind

        if session.clarification_attempts > self._max_attempts:
            return self._fallback(session)

        target_state = State.AWAITING_MODEL_CLARIFICATION if kind == "model" else State.AWAITING_SIZE_CONFIRMATION
        reply = self._reply(session, target_state, question)
        return EngineResult(replies=[reply], session=session)

    def _fallback(self, session: ConversationSession) -> EngineResult:
        """
        Loop-prevention fallback (spec 3.3): after too many identical
        clarification attempts, stop asking the same question and offer a
        human handoff or a category browse instead.
        """
        session.pending_query = None
        session.clarification_attempts = 0
        session.last_clarification_kind = None
        message = (
            "I'm having trouble pinning down the exact shoe from what you've shared so far. "
            "I'll connect you with a DNA Thrift team member who can help directly 🙋 "
            "Or, reply BROWSE to see our shoe categories instead."
        )
        reply = self._reply(session, State.HANDOFF_TO_HUMAN, message)
        return EngineResult(replies=[reply], session=session)

    def enter_category_browse(self, session: ConversationSession) -> EngineResult:
        brands, models = self._repo.get_known_catalogue_terms()
        listing = ", ".join(sorted(set(models))) or "our current catalogue"
        reply = self._reply(
            session, State.CATEGORY_BROWSE,
            f"Here's what we currently carry: {listing}. Just tell me which one you'd like to check!",
        )
        session.clarification_attempts = 0
        session.last_clarification_kind = None
        return EngineResult(replies=[reply], session=session)

    # ------------------------------------------------------------------ #
    # Presenting inventory results
    # ------------------------------------------------------------------ #
    def _present_match(
        self, session: ConversationSession, query: ShoeQuery, match: InventoryMatchResult
    ) -> EngineResult:
        if match.match_type == MatchType.EXACT:
            item = match.exact_matches[0]
            session.pending_query = query
            session.last_match_summary = self._format_item_line(item)
            body = (
                f"Found it! 🎉\n\n{self._format_item_full(item)}\n\n"
                "Would you like to proceed with this pair? (yes/no)"
            )
            reply = self._reply(session, State.AWAITING_PURCHASE_INTENT, body)
            return EngineResult(replies=[reply], session=session)

        if match.match_type == MatchType.PARTIAL_SIZE:
            sizes = ", ".join(
                f"US {item.size_value:g} ({item.condition_score}/10, ${item.condition_adjusted_price})"
                for item in match.alternative_sizes
            )
            shoe_desc = " ".join(filter(None, [query.brand, query.model_name])) or "that model"
            body = (
                f"We don't have {shoe_desc} in that exact size right now, but we do have it in: "
                f"{sizes}. Want one of these instead? Reply with the size."
            )
            session.pending_query = query
            reply = self._reply(session, State.AWAITING_QUERY, body)
            return EngineResult(replies=[reply], session=session)

        if match.match_type == MatchType.PARTIAL_MODEL:
            options = ", ".join(sorted({item.model_name for item in match.alternative_models}))
            body = (
                f"I couldn't find that exact model, but here's what we have from {query.brand}: "
                f"{options}. Which one would you like?"
            )
            session.pending_query = None
            reply = self._reply(session, State.AWAITING_QUERY, body)
            return EngineResult(replies=[reply], session=session)

        body = (
            "Sorry, we don't currently have anything matching that description in stock. "
            "Want to try a different brand/model, or reply BROWSE to see our categories?"
        )
        session.pending_query = None
        reply = self._reply(session, State.AWAITING_QUERY, body)
        return EngineResult(replies=[reply], session=session)

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _merge_with_pending(session: ConversationSession, query: ShoeQuery) -> ShoeQuery:
        """
        Merge a newly-parsed query with whatever we already knew from a
        prior turn (e.g. customer gave brand/model, we asked for size, they
        now reply with just "size 10" -- that reply's ShoeQuery has no brand,
        so we carry the brand/model forward from session.pending_query).
        """
        pending = session.pending_query
        if pending is None:
            return query

        merged_size = query.size if query.size.is_usable else pending.size
        return ShoeQuery(
            source=query.source,
            brand=query.brand or pending.brand,
            model_name=query.model_name or pending.model_name,
            size=merged_size,
            condition_score=query.condition_score
            if query.condition_score is not None
            else pending.condition_score,
            raw_input=query.raw_input,
        )

    @staticmethod
    def _format_item_line(item: InventoryItem) -> str:
        return f"{item.brand} {item.model_name} (US {item.size_value:g}, {item.condition_score}/10)"

    @staticmethod
    def _format_item_full(item: InventoryItem) -> str:
        stock_text = {
            StockStatus.IN_STOCK: "In stock",
            StockStatus.LOW_STOCK: "Low stock -- hurry!",
            StockStatus.OUT_OF_STOCK: "Out of stock",
        }[item.stock_status]
        return (
            f"{item.brand} {item.model_name}\n"
            f"Size: US {item.size_value:g}\n"
            f"Condition: {item.condition_score}/10\n"
            f"Price: ${item.condition_adjusted_price:.2f} (base ${item.base_price:.2f})\n"
            f"Status: {stock_text}\n"
            f"{item.description}"
        )

    def _reply(self, session: ConversationSession, new_state: State, body: str) -> BotReply:
        self._assert_valid_transition(session.state, new_state)
        session.state = new_state
        return BotReply(to=session.wa_id, body=body, new_state=new_state)

    @staticmethod
    def _assert_valid_transition(current: State, target: State) -> None:
        # IDENTIFYING_SHOE is a transient internal state we route through
        # synchronously, so any state is reachable from it.
        if current == State.IDENTIFYING_SHOE:
            return
        allowed = ALLOWED_TRANSITIONS.get(current, set())
        if target not in allowed and target != current:
            raise ValueError(f"Illegal conversation transition: {current} -> {target}")
