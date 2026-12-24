from shop.models import Order


def at_least(orders: list[Order], amount: int) -> list[Order]:
    """총액이 amount원 이상인 주문."""
    return [o for o in orders if o.total_won >= amount]


def largest_first(orders: list[Order]) -> list[Order]:
    return sorted(orders, key=lambda o: (-o.total_won, o.id))
