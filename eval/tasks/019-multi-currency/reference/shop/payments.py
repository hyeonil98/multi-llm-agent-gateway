from shop import policy
from shop.errors import LimitExceeded
from shop.models import Order, Payment
from shop.money import to_won


def idempotency_key(order: Order, method: str) -> str:
    """결제 대행사에 보내는 중복 방지 키."""
    key = f"{order.id}:{method}:{order.due}"
    return key if order.currency == "KRW" else f"{key}:{order.currency}"


def charge(order: Order, method: str) -> Payment:
    if method == "card" and to_won(order.due, order.currency, order.fx_rate) > policy.CARD_LIMIT:
        raise LimitExceeded("card limit")
    return Payment(order.id, order.customer, order.due, method, order.currency)


def looks_duplicate(payment: Payment, recent: list[Payment]) -> bool:
    """같은 고객이 같은 금액을 같은 수단으로 또 결제했는지."""
    return any((p.customer, p.amount, p.currency, p.method)
               == (payment.customer, payment.amount, payment.currency, payment.method) for p in recent)
