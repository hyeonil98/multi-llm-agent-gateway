"""금액 도우미."""

from decimal import ROUND_HALF_UP, Decimal


def round_half_up(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def floor10(amount: int) -> int:
    """10원 단위 아래를 버린다."""
    return amount // 10 * 10


def won(amount: int) -> str:
    """12000 -> '12,000원'"""
    return f"{amount:,}원"
