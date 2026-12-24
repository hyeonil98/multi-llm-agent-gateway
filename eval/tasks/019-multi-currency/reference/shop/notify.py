from shop.models import GiftCard, Order, Refund
from shop.money import text


def order_message(order: Order) -> str:
    return f"{order.customer}님, 주문 {order.id}의 결제 금액은 {text(order.due, order.currency)}입니다."


def refund_message(order: Order, refund: Refund) -> str:
    return f"{order.customer}님, 주문 {order.id}에서 {text(refund.amount, refund.currency)}을 환불했습니다."


def card_message(card: GiftCard) -> str:
    return f"상품권 {card.code}의 잔액은 {text(card.balance, card.currency)}입니다."
