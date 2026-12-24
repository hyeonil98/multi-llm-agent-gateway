from shop.catalog import Catalog
from shop.models import Line


class Cart:
    def __init__(self, catalog: Catalog) -> None:
        self.catalog = catalog
        self.items: dict[str, int] = {}

    def add(self, sku: str, qty: int = 1) -> None:
        self.catalog.get(sku)
        self.items[sku] = self.items.get(sku, 0) + qty

    def copy(self) -> "Cart":
        new = Cart(self.catalog)
        new.items = dict(self.items)
        return new

    def merge(self, other: "Cart") -> None:
        """로그인할 때 비회원 장바구니를 합친다."""
        for sku, qty in other.items.items():
            self.items[sku] = self.items.get(sku, 0) + qty

    def lines(self) -> list[Line]:
        out = []
        for sku, qty in self.items.items():
            p = self.catalog.get(sku)
            out.append(Line(p.sku, p.name, qty, p.price, p.merchant))
        return out

    def subtotal(self) -> int:
        return sum(x.amount for x in self.lines())
