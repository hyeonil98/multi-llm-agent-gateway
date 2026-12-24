from shop.models import Order
from shop.money import won
from shop.tax import included_tax


def render(order: Order) -> str:
    rows = [f"주문 {order.id}"]
    rows += [f"{x.name} {won(x.unit_price)} x {x.qty} = {won(x.amount)}" for x in order.lines]
    if order.discount:
        rows.append(f"할인 {won(-order.discount)}")
    if order.points_used:
        rows.append(f"포인트 {won(-order.points_used)}")
    rows.append(f"배송비 {won(order.shipping)}")
    rows.append(f"합계 {won(order.total)} (부가세 {won(included_tax(order))} 포함)")
    return "\n".join(rows)
