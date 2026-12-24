from shop.models import Product


class Catalog:
    def __init__(self) -> None:
        self._items: dict[str, Product] = {}

    def add(self, product: Product) -> None:
        self._items[product.sku] = product

    def get(self, sku: str) -> Product:
        return self._items[sku]

    def set_price(self, sku: str, price: int) -> None:
        p = self._items[sku]
        self._items[sku] = Product(p.sku, p.name, price, p.merchant)

    def search_price(self, lo: int, hi: int) -> list[Product]:
        """lo 이상 hi 이하인 상품을 등록 순서대로."""
        return [p for p in self._items.values() if lo <= p.price <= hi]

    def cheapest(self, n: int) -> list[Product]:
        return sorted(self._items.values(), key=lambda p: (p.price, p.sku))[:n]
