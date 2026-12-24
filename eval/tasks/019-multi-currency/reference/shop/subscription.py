from decimal import Decimal

from shop.models import Plan
from shop.money import floor_unit, round_half_up, same_currency


def unused_value(plan: Plan, days_left: int, days: int) -> int:
    """남은 기간만큼의 요금."""
    return round_half_up(Decimal(plan.price) * days_left / days)


def upgrade_cost(old: Plan, new: Plan, days_left: int, days: int) -> int:
    """요금제를 바꿀 때 더 낼 금액. 내려가면 0."""
    same_currency(old.currency, new.currency)
    return max(unused_value(new, days_left, days) - unused_value(old, days_left, days), 0)


def yearly_price(plan: Plan) -> int:
    """1년치를 한 번에 내면 10% 할인."""
    full = plan.price * 12
    return full - floor_unit(full * 10 // 100, plan.currency)
