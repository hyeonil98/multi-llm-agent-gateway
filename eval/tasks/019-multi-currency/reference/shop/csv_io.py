"""회계팀과 주고받는 CSV."""

import csv
import io
from decimal import Decimal

from shop.models import Order
from shop.money import DECIMALS, major

HEADER = ["id", "customer", "day", "status", "total", "currency"]


def export_orders(orders: list[Order]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(HEADER)
    for o in orders:
        w.writerow([o.id, o.customer, o.day, o.status, major(o.total, o.currency), o.currency])
    return buf.getvalue()


def import_totals(text: str) -> dict[str, tuple[int, str]]:
    """주문 id별 총액. 회계팀 장부와 맞춰 볼 때 쓴다."""
    out = {}
    for row in csv.DictReader(io.StringIO(text)):
        currency = row.get("currency") or "KRW"
        out[row["id"]] = (int(Decimal(row["total"]).scaleb(DECIMALS[currency])), currency)
    return out


def mismatched(orders: list[Order], text: str) -> list[str]:
    """장부와 총액이 다르거나 장부에 없는 주문 id."""
    book = import_totals(text)
    return [o.id for o in orders if book.get(o.id) != (o.total, o.currency)]
