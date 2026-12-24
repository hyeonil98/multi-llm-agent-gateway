from dataclasses import dataclass, field
from decimal import Decimal

from shop.money import check_currency, to_won


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    price: int
    merchant: str = "main"
    currency: str = "KRW"

    def __post_init__(self) -> None:
        check_currency(self.currency)


@dataclass(frozen=True)
class Line:
    sku: str
    name: str
    qty: int
    unit_price: int
    merchant: str = "main"

    @property
    def amount(self) -> int:
        return self.unit_price * self.qty


@dataclass(frozen=True)
class Coupon:
    """정액(amount) 또는 정률(percent) 쿠폰."""

    code: str
    amount: int = 0
    percent: int = 0
    min_spend: int = 0      # 상품 합계가 이보다 적으면 할인 없음
    max_discount: int = 0   # 정률 할인의 최대 금액. 0이면 제한 없음
    currency: str = "KRW"

    def __post_init__(self) -> None:
        check_currency(self.currency)


@dataclass
class GiftCard:
    code: str
    balance: int
    currency: str = "KRW"

    def __post_init__(self) -> None:
        check_currency(self.currency)


@dataclass
class Order:
    id: str
    customer: str
    day: str                # YYYY-MM-DD
    lines: list[Line] = field(default_factory=list)
    discount: int = 0
    points_used: int = 0    # 포인트로 깎은 금액
    shipping: int = 0
    card_paid: int = 0      # 상품권으로 낸 금액
    status: str = "paid"    # paid | cancelled
    currency: str = "KRW"
    fx_rate: Decimal = Decimal(1)

    def __post_init__(self) -> None:
        check_currency(self.currency)

    @property
    def total_won(self) -> int:
        return to_won(self.total, self.currency, self.fx_rate)

    @property
    def subtotal(self) -> int:
        return sum(x.amount for x in self.lines)

    @property
    def total(self) -> int:
        return self.subtotal - self.discount - self.points_used + self.shipping

    @property
    def due(self) -> int:
        """상품권을 뺀, 결제 수단으로 낼 금액."""
        return self.total - self.card_paid


@dataclass(frozen=True)
class Payment:
    order_id: str
    customer: str
    amount: int
    method: str
    currency: str = "KRW"

    def __post_init__(self) -> None:
        check_currency(self.currency)


@dataclass(frozen=True)
class Refund:
    order_id: str
    amount: int
    reason: str = ""
    currency: str = "KRW"

    def __post_init__(self) -> None:
        check_currency(self.currency)


@dataclass(frozen=True)
class Plan:
    """정기 구독 요금제."""

    name: str
    price: int
    currency: str = "KRW"

    def __post_init__(self) -> None:
        check_currency(self.currency)
