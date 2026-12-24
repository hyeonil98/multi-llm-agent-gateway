from dataclasses import replace

from shop.models import Product


class Catalog:
    def __init__(self) -> None:
        self._items: dict[str, Product] = {}

    def add(self, product: Product) -> None:
        self._items[product.sku] = product

    def get(self, sku: str) -> Product:
        return self._items[sku]

    def set_price(self, sku: str, price: int) -> None:
        self._items[sku] = replace(self._items[sku], price=price)

    def search_price(self, lo: int, hi: int, currency: str = "KRW") -> list[Product]:
        """lo 이상 hi 이하인 상품을 등록 순서대로."""
        return [p for p in self._items.values() if p.currency == currency and lo <= p.price <= hi]

    def cheapest(self, n: int, currency: str = "KRW") -> list[Product]:
        return sorted((p for p in self._items.values() if p.currency == currency),
                      key=lambda p: (p.price, p.sku))[:n]
