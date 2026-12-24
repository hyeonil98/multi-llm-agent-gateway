from shop.models import GiftCard, Order
from shop.money import same_currency


def redeem(card: GiftCard, order: Order) -> int:
    """주문에 상품권을 쓰고 쓴 금액을 돌려준다."""
    same_currency(card.currency, order.currency)
    used = min(card.balance, order.due)
    card.balance -= used
    order.card_paid += used
    return used


def restore(card: GiftCard, order: Order) -> None:
    """취소한 주문에 쓴 상품권 금액을 되돌린다."""
    same_currency(card.currency, order.currency)
    card.balance += order.card_paid
    order.card_paid = 0
