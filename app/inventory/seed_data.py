"""
Seeds the inventory DB with realistic sample DNA Thrift stock so the bot has
something to actually find. Safe to re-run: it clears and re-inserts.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.inventory.models_db import InventoryItemDB

SAMPLE_INVENTORY: list[dict] = [
    # Nike Air Jordan 1 -- multiple sizes/conditions
    dict(brand="Nike", model_name="Air Jordan 1", size_value=9.0, size_system="US",
         condition_score=9, base_price=180.0, quantity=2,
         description="Air Jordan 1 Retro High OG 'Chicago' colorway, minor toe box crease."),
    dict(brand="Nike", model_name="Air Jordan 1", size_value=10.0, size_system="US",
         condition_score=7, base_price=180.0, quantity=1,
         description="Air Jordan 1 Retro High, visible sole wear, clean upper."),
    dict(brand="Nike", model_name="Air Jordan 1", size_value=10.0, size_system="US",
         condition_score=6, base_price=175.0, quantity=1,
         description="Air Jordan 1 Mid, moderate creasing, sole yellowing."),
    dict(brand="Nike", model_name="Air Jordan 1", size_value=11.0, size_system="US",
         condition_score=8, base_price=180.0, quantity=0,
         description="Air Jordan 1 Retro High, light wear -- currently out of stock."),
    # Nike Air Force 1
    dict(brand="Nike", model_name="Air Force 1", size_value=9.0, size_system="US",
         condition_score=8, base_price=95.0, quantity=4,
         description="Air Force 1 '07 Triple White, light scuffing on toe."),
    dict(brand="Nike", model_name="Air Force 1", size_value=9.5, size_system="US",
         condition_score=9, base_price=100.0, quantity=3,
         description="Air Force 1 '07, near-mint condition."),
    # Nike Dunk Low
    dict(brand="Nike", model_name="Dunk Low", size_value=8.5, size_system="US",
         condition_score=7, base_price=110.0, quantity=2,
         description="Dunk Low 'Panda', light wear on outsole."),
    # Adidas Ultraboost
    dict(brand="Adidas", model_name="Ultraboost", size_value=9.0, size_system="US",
         condition_score=8, base_price=120.0, quantity=3,
         description="Ultraboost 22, boost midsole shows light compression."),
    dict(brand="Adidas", model_name="Ultraboost", size_value=10.0, size_system="US",
         condition_score=5, base_price=115.0, quantity=1,
         description="Ultraboost 21, moderate wear, knit upper slightly discoloured."),
    # Adidas Samba
    dict(brand="Adidas", model_name="Samba", size_value=8.0, size_system="US",
         condition_score=9, base_price=90.0, quantity=5,
         description="Samba OG, like-new condition."),
    # Adidas Stan Smith
    dict(brand="Adidas", model_name="Stan Smith", size_value=9.0, size_system="US",
         condition_score=6, base_price=75.0, quantity=2,
         description="Stan Smith, moderate wear, green heel tab scuffed."),
    # New Balance 550
    dict(brand="New Balance", model_name="550", size_value=9.5, size_system="US",
         condition_score=9, base_price=105.0, quantity=2,
         description="New Balance 550 'White Green', barely worn."),
    dict(brand="New Balance", model_name="990", size_value=10.5, size_system="US",
         condition_score=7, base_price=130.0, quantity=1,
         description="New Balance 990v5, light wear, made in USA."),
    # Converse Chuck Taylor
    dict(brand="Converse", model_name="Chuck Taylor", size_value=9.0, size_system="US",
         condition_score=6, base_price=45.0, quantity=6,
         description="Chuck Taylor All Star Hi, moderate canvas wear."),
    # Vans Old Skool
    dict(brand="Vans", model_name="Old Skool", size_value=9.0, size_system="US",
         condition_score=8, base_price=55.0, quantity=3,
         description="Old Skool Black/White, light wear on side stripe."),
]


def seed_inventory(db: Session, *, reset: bool = True) -> int:
    """Populate the inventory table. Returns number of rows inserted."""
    if reset:
        db.query(InventoryItemDB).delete()
        db.commit()

    rows = [InventoryItemDB(**item) for item in SAMPLE_INVENTORY]
    db.add_all(rows)
    db.commit()
    return len(rows)
