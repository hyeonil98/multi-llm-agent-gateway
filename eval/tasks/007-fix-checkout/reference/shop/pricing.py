from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from shop.cart import Cart
from shop.money import CENT, to_money

DEFAULT_TAX_RATES = {"food": Decimal("0"), "general": Decimal("0.08"), "book": Decimal("0.05")}


def _round(d: Decimal) -> Decimal:
    return d.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PercentOff:
    category: str
    percent: Decimal

    def __post_init__(self):
        p = Decimal(str(self.percent)) if not isinstance(self.percent, Decimal) else self.percent
        if not (0 < p <= 100):
            raise ValueError("percent must be in (0, 100]")
        object.__setattr__(self, "percent", p)


@dataclass(frozen=True)
class BuyXGetY:
    sku: str
    x: int
    y: int

    def __post_init__(self):
        if self.x < 1 or self.y < 1:
            raise ValueError("x and y must be >= 1")


@dataclass(frozen=True)
class AmountOff:
    amount: Decimal
    min_subtotal: Decimal = Decimal("0")

    def __post_init__(self):
        object.__setattr__(self, "amount", to_money(self.amount))
        object.__setattr__(self, "min_subtotal", to_money(self.min_subtotal))
        if self.amount <= 0:
            raise ValueError("amount must be > 0")


@dataclass
class Receipt:
    lines: list[tuple[str, int, Decimal]] = field(default_factory=list)
    subtotal: Decimal = Decimal("0.00")
    discount: Decimal = Decimal("0.00")
    tax: Decimal = Decimal("0.00")
    total: Decimal = Decimal("0.00")


def checkout(cart: Cart, coupons=(), tax_rates=None) -> Receipt:
    rates = DEFAULT_TAX_RATES if tax_rates is None else {k: Decimal(str(v)) for k, v in tax_rates.items()}
    percent: dict[str, Decimal] = {}
    free: dict[str, BuyXGetY] = {}
    amount_offs: list[AmountOff] = []
    for c in coupons:
        if isinstance(c, PercentOff):
            percent[c.category] = max(percent.get(c.category, Decimal(0)), c.percent)
        elif isinstance(c, BuyXGetY):
            free.setdefault(c.sku, []).append(c)
        elif isinstance(c, AmountOff):
            amount_offs.append(c)
        else:
            raise TypeError(f"unknown coupon: {c!r}")

    r = Receipt()
    item_discount = Decimal("0.00")
    tax = Decimal("0.00")
    after_items = Decimal("0.00")
    for item, qty in cart.lines():
        line_sub = item.unit_price * qty
        free_units = max(((qty // (b.x + b.y)) * b.y for b in free.get(item.sku, [])), default=0)
        paid = line_sub - item.unit_price * free_units
        pct = percent.get(item.category)
        pct_off = _round(paid * pct / 100) if pct else Decimal("0.00")
        line_total = paid - pct_off
        item_discount += line_sub - line_total
        tax += _round(line_total * rates.get(item.category, Decimal(0)))
        after_items += line_total
        r.subtotal += line_sub
        r.lines.append((item.sku, qty, _round(line_total)))

    eligible = [a.amount for a in amount_offs if after_items >= a.min_subtotal]
    amount_off = min(max(eligible), after_items) if eligible else Decimal("0.00")

    r.subtotal = _round(r.subtotal)
    r.discount = _round(item_discount + amount_off)
    r.tax = _round(tax)
    r.total = _round(after_items - amount_off + tax)
    return r
