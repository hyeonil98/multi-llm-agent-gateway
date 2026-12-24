from decimal import Decimal

from shop import policy
from shop.errors import ShopError
from shop.models import Order, Refund
from shop.money import round_half_up


def refund_item(order: Order, sku: str, qty: int, *, change_of_mind: bool = False) -> Refund:
    """상품 일부를 환불한다. 할인과 포인트는 상품 금액에 비례해 나눈다."""
    line = next(x for x in order.lines if x.sku == sku)
    if qty > line.qty:
        raise ShopError("too many")
    part = line.unit_price * qty
    share = round_half_up(Decimal(order.discount + order.points_used) * part / order.subtotal)
    amount = part - share
    if change_of_mind:
        amount -= policy.RETURN_FEE
    return Refund(order.id, max(amount, 0), "change_of_mind" if change_of_mind else "defect")


def refundable_left(order: Order, refunds: list[Refund]) -> int:
    """앞으로 더 환불할 수 있는 금액."""
    return order.total - sum(r.amount for r in refunds if r.order_id == order.id)
