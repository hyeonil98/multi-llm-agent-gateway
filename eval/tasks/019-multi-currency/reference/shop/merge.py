from shop.errors import ShopError
from shop.models import Order
from shop.money import same_currency


def combine(orders: list[Order]) -> Order:
    """같은 고객의 주문을 묶음 배송용으로 합친다. 배송비는 가장 큰 것 하나만 받는다.

    id와 날짜 등 나머지 값은 첫 주문을 따른다.
    """
    first = orders[0]
    if any(o.customer != first.customer for o in orders):
        raise ShopError("different customers")
    same_currency(*(o.currency for o in orders))
    return Order(first.id, first.customer, first.day, [x for o in orders for x in o.lines],
                 discount=sum(o.discount for o in orders), points_used=sum(o.points_used for o in orders),
                 shipping=max(o.shipping for o in orders), card_paid=sum(o.card_paid for o in orders),
                 currency=first.currency, fx_rate=first.fx_rate)
