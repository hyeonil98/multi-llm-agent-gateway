"""판매자 정산. 상품 금액에서 수수료 3%를 뺀 금액을 준다. 할인은 회사가 부담한다."""

from shop.models import Order
from shop.money import floor10

FEE_PERCENT = 3


def settle(orders: list[Order]) -> dict[str, int]:
    gross: dict[str, int] = {}
    for o in orders:
        if o.status != "paid":
            continue
        for x in o.lines:
            gross[x.merchant] = gross.get(x.merchant, 0) + x.amount
    return {m: amount - floor10(amount * FEE_PERCENT // 100) for m, amount in gross.items()}
