from shop import policy
from shop.models import Order


def tier(orders: list[Order]) -> str:
    """취소하지 않은 주문의 누적 금액으로 정한 등급."""
    spent = sum(o.total_won for o in orders if o.status == "paid")
    return next((name for name, least in policy.TIERS if spent >= least), "basic")
