from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")


def to_money(x) -> Decimal:
    """금액을 센트 2자리 Decimal 로. float 은 받지 않는다 (부동소수 오차)."""
    if isinstance(x, (bool, float)) or not isinstance(x, (int, str, Decimal)):
        raise TypeError(f"money must be int, str or Decimal, not {type(x).__name__}")
    try:
        d = Decimal(x)
    except InvalidOperation:
        raise ValueError(f"invalid amount: {x!r}") from None
    if not d.is_finite():
        raise ValueError(f"invalid amount: {x!r}")
    return d.quantize(CENT, rounding=ROUND_HALF_UP)
