from shop.models import Order


def order_line(order: Order) -> str:
    return f"{order.day} order={order.id} status={order.status} total={order.total:,}원"
