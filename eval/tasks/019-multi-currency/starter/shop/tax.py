from decimal import Decimal

from shop.models import Order
from shop.money import round_half_up


def included_tax(order: Order) -> int:
    """총액에 포함된 부가세 (10%)."""
    return round_half_up(Decimal(order.total) * 10 / 110)
