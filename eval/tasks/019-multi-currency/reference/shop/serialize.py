"""JSON으로 저장할 dict 변환."""

from dataclasses import asdict
from decimal import Decimal

from shop.models import Coupon, GiftCard, Line, Order, Refund


def order_to_dict(o: Order) -> dict:
    return {"id": o.id, "customer": o.customer, "day": o.day, "lines": [asdict(x) for x in o.lines],
            "discount": o.discount, "points_used": o.points_used, "shipping": o.shipping,
            "card_paid": o.card_paid, "status": o.status,
            "currency": o.currency, "fx_rate": str(o.fx_rate)}


def order_from_dict(d: dict) -> Order:
    return Order(d["id"], d["customer"], d["day"], [Line(**x) for x in d["lines"]], d["discount"],
                 d["points_used"], d["shipping"], d["card_paid"], d["status"],
                 d.get("currency", "KRW"), Decimal(d.get("fx_rate", "1")))


def refund_to_dict(r: Refund) -> dict:
    return {"order_id": r.order_id, "amount": r.amount, "reason": r.reason, "currency": r.currency}


def refund_from_dict(d: dict) -> Refund:
    return Refund(d["order_id"], d["amount"], d["reason"], d.get("currency", "KRW"))


def coupon_to_dict(c: Coupon) -> dict:
    return {"code": c.code, "amount": c.amount, "percent": c.percent, "min_spend": c.min_spend,
            "max_discount": c.max_discount, "currency": c.currency}


def coupon_from_dict(d: dict) -> Coupon:
    return Coupon(d["code"], d["amount"], d["percent"], d["min_spend"], d["max_discount"],
                  d.get("currency", "KRW"))


def card_to_dict(c: GiftCard) -> dict:
    return {"code": c.code, "balance": c.balance, "currency": c.currency}


def card_from_dict(d: dict) -> GiftCard:
    return GiftCard(d["code"], d["balance"], d.get("currency", "KRW"))
