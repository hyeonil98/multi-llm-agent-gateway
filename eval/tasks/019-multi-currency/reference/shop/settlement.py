"""판매자 정산. 상품 금액에서 수수료 3%를 뺀 금액을 준다. 할인은 회사가 부담한다."""

from shop.models import Order
from shop.money import floor_unit

FEE_PERCENT = 3


def settle(orders: list[Order]) -> dict[tuple[str, str], int]:
    gross: dict[tuple[str, str], int] = {}
    for o in orders:
        if o.status != "paid":
            continue
        for x in o.lines:
            key = (x.merchant, o.currency)
            gross[key] = gross.get(key, 0) + x.amount
    return {(m, cur): amount - floor_unit(amount * FEE_PERCENT // 100, cur) for (m, cur), amount in gross.items()}
