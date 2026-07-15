"""
Pydantic models for inventory items and the result of matching a ShoeQuery
against the inventory database (spec 3.2).
"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class StockStatus(str, Enum):
    IN_STOCK = "in_stock"
    LOW_STOCK = "low_stock"
    OUT_OF_STOCK = "out_of_stock"


class InventoryItem(BaseModel):
    """A single physical pair in inventory (read model, mirrors the DB row)."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)
    id: int
    brand: str
    model_name: str
    size_value: float
    size_system: str
    condition_score: int = Field(ge=1, le=10)
    base_price: float = Field(gt=0)
    quantity: int = Field(ge=0)
    description: str = ""

    @property
    def stock_status(self) -> StockStatus:
        if self.quantity <= 0:
            return StockStatus.OUT_OF_STOCK
        if self.quantity <= 2:
            return StockStatus.LOW_STOCK
        return StockStatus.IN_STOCK

    @property
    def condition_adjusted_price(self) -> float:
        """
        Condition tiers adjust the base (mint / 10-out-of-10) price downward.
        This mirrors spec 3.2: "a 9/10 condition pair priced differently from
        a 6/10 condition pair of the same model/size."
        """
        tier_multiplier = {
            10: 1.00, 9: 0.95, 8: 0.88, 7: 0.80,
            6: 0.72, 5: 0.65, 4: 0.55, 3: 0.45, 2: 0.35, 1: 0.25,
        }
        multiplier = tier_multiplier.get(self.condition_score, 0.5)
        return round(self.base_price * multiplier, 2)


class MatchType(str, Enum):
    EXACT = "exact"                 # brand + model + size all match
    PARTIAL_SIZE = "partial_size"   # brand + model match, requested size unavailable
    PARTIAL_MODEL = "partial_model"  # brand matches, several similar models
    NO_MATCH = "no_match"


class InventoryMatchResult(BaseModel):
    """What the inventory layer hands back to the conversation layer."""

    model_config = ConfigDict(extra="forbid")
    match_type: MatchType
    exact_matches: list[InventoryItem] = Field(default_factory=list)
    alternative_sizes: list[InventoryItem] = Field(
        default_factory=list, description="Same brand+model, different size, in stock"
    )
    alternative_models: list[InventoryItem] = Field(
        default_factory=list, description="Loosely related items, e.g. same brand"
    )

    @property
    def has_any_suggestion(self) -> bool:
        return bool(self.exact_matches or self.alternative_sizes or self.alternative_models)
