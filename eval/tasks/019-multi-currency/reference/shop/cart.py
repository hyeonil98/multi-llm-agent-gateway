from decimal import Decimal

from shop.catalog import Catalog
from shop.models import Line
from shop.money import check_currency, same_currency


class Cart:
    def __init__(self, catalog: Catalog, currency: str = "KRW", fx_rate: Decimal = Decimal(1)) -> None:
        check_currency(currency)
        self.currency = currency
        self.fx_rate = fx_rate
        self.catalog = catalog
        self.items: dict[str, int] = {}

    def add(self, sku: str, qty: int = 1) -> None:
        same_currency(self.currency, self.catalog.get(sku).currency)
        self.items[sku] = self.items.get(sku, 0) + qty

    def copy(self) -> "Cart":
        new = Cart(self.catalog, self.currency, self.fx_rate)
        new.items = dict(self.items)
        return new

    def merge(self, other: "Cart") -> None:
        """로그인할 때 비회원 장바구니를 합친다."""
        same_currency(self.currency, other.currency)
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
