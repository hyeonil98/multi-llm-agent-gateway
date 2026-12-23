from decimal import Decimal

CENT = Decimal("0.01")


def to_money(x) -> Decimal:
    """금액을 센트 2자리 Decimal 로."""
    return Decimal(str(x)).quantize(CENT)
