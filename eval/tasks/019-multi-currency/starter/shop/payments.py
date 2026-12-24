from shop import policy
from shop.errors import LimitExceeded
from shop.models import Order, Payment


def idempotency_key(order: Order, method: str) -> str:
    """결제 대행사에 보내는 중복 방지 키."""
    return f"{order.id}:{method}:{order.due}"


def charge(order: Order, method: str) -> Payment:
    if method == "card" and order.due > policy.CARD_LIMIT:
        raise LimitExceeded("card limit")
    return Payment(order.id, order.customer, order.due, method)


def looks_duplicate(payment: Payment, recent: list[Payment]) -> bool:
    """같은 고객이 같은 금액을 같은 수단으로 또 결제했는지."""
    return any((p.customer, p.amount, p.method) == (payment.customer, payment.amount, payment.method)
               for p in recent)
