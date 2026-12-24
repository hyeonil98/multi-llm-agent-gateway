from shop.models import Order
from shop.money import text


def order_line(order: Order) -> str:
    return f"{order.day} order={order.id} status={order.status} total={text(order.total, order.currency)}"
