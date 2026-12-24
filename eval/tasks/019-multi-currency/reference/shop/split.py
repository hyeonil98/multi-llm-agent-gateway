from shop.models import Order
from shop.money import floor_unit


def split_evenly(order: Order, people: int) -> list[int]:
    """나눠 내기. 한 사람 몫은 10원 단위로 맞추고 남는 금액은 첫 사람이 낸다."""
    share = floor_unit(order.due // people, order.currency)
    return [order.due - share * (people - 1)] + [share] * (people - 1)
