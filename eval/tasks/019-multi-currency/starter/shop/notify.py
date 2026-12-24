from shop.models import GiftCard, Order, Refund


def order_message(order: Order) -> str:
    return f"{order.customer}님, 주문 {order.id}의 결제 금액은 {order.due:,}원입니다."


def refund_message(order: Order, refund: Refund) -> str:
    return f"{order.customer}님, 주문 {order.id}에서 {refund.amount:,}원을 환불했습니다."


def card_message(card: GiftCard) -> str:
    return f"상품권 {card.code}의 잔액은 {card.balance:,}원입니다."
