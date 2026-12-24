from shop.models import Order
from shop.money import text
from shop.tax import included_tax


def render(order: Order) -> str:
    cur = order.currency
    rows = [f"주문 {order.id}"]
    rows += [f"{x.name} {text(x.unit_price, cur)} x {x.qty} = {text(x.amount, cur)}" for x in order.lines]
    if order.discount:
        rows.append(f"할인 {text(-order.discount, cur)}")
    if order.points_used:
        rows.append(f"포인트 {text(-order.points_used, cur)}")
    rows.append(f"배송비 {text(order.shipping, cur)}")
    rows.append(f"합계 {text(order.total, cur)} (부가세 {text(included_tax(order), cur)} 포함)")
    return "\n".join(rows)
