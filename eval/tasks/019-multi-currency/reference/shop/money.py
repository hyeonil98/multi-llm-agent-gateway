"""금액 도우미."""

from decimal import ROUND_HALF_UP, Decimal

from shop.errors import CurrencyMismatch

DECIMALS = {"KRW": 0, "JPY": 0, "USD": 2}
SYMBOLS = {"USD": "$", "JPY": "¥"}


def round_half_up(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def floor10(amount: int) -> int:
    """10원 단위 아래를 버린다."""
    return amount // 10 * 10


def won(amount: int) -> str:
    """12000 -> '12,000원'"""
    return f"{amount:,}원"


def check_currency(currency: str) -> None:
    if currency not in DECIMALS:
        raise ValueError(f"unsupported currency: {currency!r}")


def same_currency(*currencies: str) -> None:
    if len(set(currencies)) > 1:
        raise CurrencyMismatch(" != ".join(currencies))


def floor_unit(amount: int, currency: str) -> int:
    """원화는 10원 단위 아래를 버린다. 다른 통화는 이미 최소 단위라 그대로다."""
    return floor10(amount) if currency == "KRW" else amount


def to_won(amount: int, currency: str, fx_rate: Decimal) -> int:
    return round_half_up(Decimal(amount) * fx_rate / 10 ** DECIMALS[currency])


def from_won(amount: int, currency: str, fx_rate: Decimal) -> int:
    return round_half_up(Decimal(amount) * 10 ** DECIMALS[currency] / fx_rate)


def major(amount: int, currency: str) -> str:
    """사람이 쓰는 단위의 숫자. 쉼표 없음."""
    d = DECIMALS[currency]
    return f"{Decimal(amount).scaleb(-d):.{d}f}"


def text(amount: int, currency: str) -> str:
    if currency == "KRW":
        return won(amount)
    sign, d = "-" if amount < 0 else "", DECIMALS[currency]
    return f"{sign}{SYMBOLS[currency]}{Decimal(abs(amount)).scaleb(-d):,.{d}f}"
