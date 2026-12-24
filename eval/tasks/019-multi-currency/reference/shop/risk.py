from shop import policy
from shop.errors import LimitExceeded
from shop.models import Order


def needs_review(order: Order) -> bool:
    return order.total_won >= policy.FRAUD_SINGLE


def check_daily_limit(new: Order, orders: list[Order]) -> None:
    """같은 고객의 같은 날 주문(취소 제외)에 새 주문을 더해 하루 한도를 넘으면 LimitExceeded."""
    spent = sum(o.total_won for o in orders
                if o.customer == new.customer and o.day == new.day and o.status == "paid")
    if spent + new.total_won > policy.DAILY_LIMIT:
        raise LimitExceeded("daily limit")
