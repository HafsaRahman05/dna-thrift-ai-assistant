from __future__ import annotations

from app.inventory.repository import InventoryRepository
from app.models.inventory import MatchType
from app.models.shoe import ShoeQuery, SizeReading, SizeSystem


def _query(**kwargs) -> ShoeQuery:
    defaults = dict(source="text", raw_input="test")
    defaults.update(kwargs)
    return ShoeQuery(**defaults)


class TestInventoryRepository:
    def test_exact_match(self, db_session):
        repo = InventoryRepository(db_session)
        query = _query(
            brand="Nike", model_name="Air Force 1",
            size=SizeReading(value=9.0, system=SizeSystem.US, confidence=0.9),
        )
        result = repo.find_match(query)
        assert result.match_type == MatchType.EXACT
        assert result.exact_matches[0].brand == "Nike"
        assert result.exact_matches[0].size_value == 9.0

    def test_exact_match_prefers_condition_closest_to_request(self, db_session):
        # Two Air Jordan 1 size 10 rows exist: condition 7 and condition 6.
        repo = InventoryRepository(db_session)
        query = _query(
            brand="Nike", model_name="Air Jordan 1", condition_score=6,
            size=SizeReading(value=10.0, system=SizeSystem.US, confidence=0.9),
        )
        result = repo.find_match(query)
        assert result.match_type == MatchType.EXACT
        assert result.exact_matches[0].condition_score == 6

    def test_partial_size_match_offers_alternatives(self, db_session):
        repo = InventoryRepository(db_session)
        query = _query(
            brand="Nike", model_name="Air Force 1",
            size=SizeReading(value=13.0, system=SizeSystem.US, confidence=0.9),
        )
        result = repo.find_match(query)
        assert result.match_type == MatchType.PARTIAL_SIZE
        assert len(result.alternative_sizes) > 0

    def test_out_of_stock_size_not_offered_as_exact(self, db_session):
        # Air Jordan 1 size 11 exists but has quantity=0.
        repo = InventoryRepository(db_session)
        query = _query(
            brand="Nike", model_name="Air Jordan 1",
            size=SizeReading(value=11.0, system=SizeSystem.US, confidence=0.9),
        )
        result = repo.find_match(query)
        assert result.match_type != MatchType.EXACT

    def test_partial_model_match_suggests_other_models_of_brand(self, db_session):
        repo = InventoryRepository(db_session)
        query = _query(brand="Adidas", model_name="Superstar")  # not in catalogue
        result = repo.find_match(query)
        assert result.match_type == MatchType.PARTIAL_MODEL
        assert all(item.brand == "Adidas" for item in result.alternative_models)

    def test_no_match_for_unknown_brand(self, db_session):
        repo = InventoryRepository(db_session)
        query = _query(brand="Salomon", model_name="XT-6")
        result = repo.find_match(query)
        assert result.match_type == MatchType.NO_MATCH

    def test_insufficient_query_is_no_match(self, db_session):
        repo = InventoryRepository(db_session)
        result = repo.find_match(_query())
        assert result.match_type == MatchType.NO_MATCH

    def test_condition_adjusted_price_reflected_in_match(self, db_session):
        repo = InventoryRepository(db_session)
        query = _query(
            brand="Adidas", model_name="Samba",
            size=SizeReading(value=8.0, system=SizeSystem.US, confidence=0.9),
        )
        result = repo.find_match(query)
        item = result.exact_matches[0]
        assert item.condition_adjusted_price < item.base_price or item.condition_score == 10
