from dataclasses import dataclass
from decimal import Decimal

from shop.money import to_money

CATEGORIES = ("food", "general", "book")


@dataclass(frozen=True)
class Item:
    sku: str
    name: str
    unit_price: Decimal
    category: str

    def __post_init__(self):
        if self.category not in CATEGORIES:
            raise ValueError(f"unknown category: {self.category}")
        price = to_money(self.unit_price)
        if price < 0:
            raise ValueError("unit_price must be >= 0")
        object.__setattr__(self, "unit_price", price)
