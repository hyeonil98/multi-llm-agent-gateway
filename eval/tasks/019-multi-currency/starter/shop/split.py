from shop.models import Order


def split_evenly(order: Order, people: int) -> list[int]:
    """나눠 내기. 한 사람 몫은 10원 단위로 맞추고 남는 금액은 첫 사람이 낸다."""
    share = order.due // people // 10 * 10
    return [order.due - share * (people - 1)] + [share] * (people - 1)
