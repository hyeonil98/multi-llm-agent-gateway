"""포인트. 1포인트 = 1원."""

from shop import policy
from shop.cart import Cart
from shop.errors import ShopError
from shop.models import Order, Refund


def points_value(points: int, cart: Cart, due: int) -> int:
    """포인트로 깎을 금액. 남은 금액(due)보다 많이 깎지 않는다."""
    if points == 0:
        return 0
    if points < policy.MIN_POINTS:
        raise ShopError("not enough points")
    return min(points, due)


def earned(order: Order) -> int:
    """주문 금액의 1%를 포인트로 준다 (소수점 버림)."""
    return order.total // 100


def clawback(order: Order, refund: Refund) -> int:
    """환불한 만큼 돌려받을 포인트."""
    return refund.amount // 100
