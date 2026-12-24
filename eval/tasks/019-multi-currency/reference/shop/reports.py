"""경영 보고서. 취소한 주문은 뺀다."""

from decimal import Decimal

from shop.models import Order
from shop.money import round_half_up, won


def daily_sales(orders: list[Order], day: str) -> int:
    return sum(o.total_won for o in orders if o.day == day and o.status == "paid")


def average_order(orders: list[Order]) -> int:
    paid = [o.total_won for o in orders if o.status == "paid"]
    return round_half_up(Decimal(sum(paid)) / len(paid)) if paid else 0


def top_customers(orders: list[Order], n: int) -> list[tuple[str, int]]:
    totals: dict[str, int] = {}
    for o in orders:
        if o.status == "paid":
            totals[o.customer] = totals.get(o.customer, 0) + o.total_won
    return sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def daily_text(orders: list[Order], day: str) -> str:
    return f"{day} 매출 {won(daily_sales(orders, day))}"
