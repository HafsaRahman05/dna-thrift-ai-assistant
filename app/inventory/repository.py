"""
Inventory lookup + pricing logic (spec 3.2).

Matching strategy, in order:
1. EXACT: brand (if given) + model_name match, and requested size (if given
   and usable) is in stock -> return matching rows, condition-adjusted price.
2. PARTIAL_SIZE: brand + model match but the requested size is not in stock
   (or no size was given) -> return whichever sizes ARE in stock for that
   model, so the bot can say "we don't have that exact size, but we have
   size 9 and 11" per spec 3.2.
3. PARTIAL_MODEL: brand matches but model_name doesn't (or wasn't given) ->
   return other in-stock models from that brand as suggestions.
4. NO_MATCH: nothing usable found.
"""
from __future__ import annotations

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.inventory.models_db import InventoryItemDB
from app.models.inventory import InventoryItem, InventoryMatchResult, MatchType
from app.models.shoe import ShoeQuery


class InventoryRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def get_known_catalogue_terms(self) -> tuple[list[str], list[str]]:
        """Distinct brands/models currently in the DB (used to enrich the NLP parser)."""
        brands = [row[0] for row in self._db.query(InventoryItemDB.brand).distinct().all()]
        models = [row[0] for row in self._db.query(InventoryItemDB.model_name).distinct().all()]
        return brands, models

    def find_match(self, query: ShoeQuery) -> InventoryMatchResult:
        if not query.is_sufficient_for_lookup:
            return InventoryMatchResult(match_type=MatchType.NO_MATCH)

        base_q = self._db.query(InventoryItemDB)
        if query.brand:
            base_q = base_q.filter(func.lower(InventoryItemDB.brand) == query.brand.lower())
        if query.model_name:
            base_q = base_q.filter(func.lower(InventoryItemDB.model_name) == query.model_name.lower())

        model_rows = base_q.all()

        if model_rows and query.model_name:
            return self._match_within_model(query, model_rows)

        if query.brand:
            # No model given (or model didn't match anything) -- suggest other
            # in-stock models from the same brand.
            brand_rows = (
                self._db.query(InventoryItemDB)
                .filter(func.lower(InventoryItemDB.brand) == query.brand.lower())
                .filter(InventoryItemDB.quantity > 0)
                .all()
            )
            if brand_rows:
                return InventoryMatchResult(
                    match_type=MatchType.PARTIAL_MODEL,
                    alternative_models=[InventoryItem.model_validate(r) for r in brand_rows],
                )

        return InventoryMatchResult(match_type=MatchType.NO_MATCH)

    def _match_within_model(self, query: ShoeQuery, rows: list[InventoryItemDB]) -> InventoryMatchResult:
        in_stock_rows = [r for r in rows if r.quantity > 0]

        if query.size.is_usable:
            exact = [
                r for r in in_stock_rows
                if abs(r.size_value - float(query.size.value)) < 1e-6  # type: ignore[arg-type]
                and (query.size.system.value == "UNKNOWN" or r.size_system == query.size.system.value)
            ]
            if exact:
                # Prefer condition closest to what was requested, if given, else best condition first.
                if query.condition_score is not None:
                    exact.sort(key=lambda r: abs(r.condition_score - query.condition_score))
                else:
                    exact.sort(key=lambda r: -r.condition_score)
                return InventoryMatchResult(
                    match_type=MatchType.EXACT,
                    exact_matches=[InventoryItem.model_validate(r) for r in exact],
                )
            # Size requested but not available -- offer alternative sizes of the same model.
            if in_stock_rows:
                return InventoryMatchResult(
                    match_type=MatchType.PARTIAL_SIZE,
                    alternative_sizes=[InventoryItem.model_validate(r) for r in in_stock_rows],
                )
            return InventoryMatchResult(match_type=MatchType.NO_MATCH)

        # No usable size given at all -- this should normally be caught earlier
        # by the state machine (AWAITING_SIZE_CONFIRMATION), but as a safety
        # net we still return whatever is in stock as "alternative sizes".
        if in_stock_rows:
            return InventoryMatchResult(
                match_type=MatchType.PARTIAL_SIZE,
                alternative_sizes=[InventoryItem.model_validate(r) for r in in_stock_rows],
            )
        return InventoryMatchResult(match_type=MatchType.NO_MATCH)
