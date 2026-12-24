"""원화 주문의 기존 동작."""

import pytest
from shop import (
    audit,
    csv_io,
    invoice,
    loyalty,
    merge,
    notify,
    order_search,
    payments,
    points,
    quotes,
    refunds,
    reports,
    risk,
    serialize,
    settlement,
    split,
    subscription,
)
from shop.cart import Cart
from shop.catalog import Catalog
from shop.checkout import checkout
from shop.errors import LimitExceeded, ShopError
from shop.models import Coupon, GiftCard, Line, Order, Plan, Product


def make_cart(**qty):
    c = Catalog()
    c.add(Product("pen", "펜", 1_250))
    c.add(Product("bag", "가방", 48_000, "kim"))
    cart = Cart(c)
    for sku, n in qty.items():
        cart.add(sku, n)
    return cart


def order(id_="o1", price=20_000, qty=1, **kw):
    return Order(id_, kw.pop("customer", "lee"), kw.pop("day", "2026-12-01"),
                 [Line("x", "상품", qty, price)], **kw)


def test_checkout():
    card = GiftCard("g", 10_000)
    o = checkout(make_cart(pen=3, bag=1), "o1", "lee", "2026-12-01",
                 coupon=Coupon("c", percent=7), points=1_000, card=card, remote=True)
    assert (o.subtotal, o.discount, o.points_used, o.shipping) == (51_750, 3_620, 1_000, 2_500)
    assert (o.total, o.due, card.balance) == (49_630, 39_630, 0)
    assert points.earned(o) == 496
    with pytest.raises(ShopError):
        checkout(make_cart(pen=1), "o2", "lee", "2026-12-01", points=10)


def test_coupon_rules():
    c = make_cart(pen=4)
    assert checkout(c, "o", "lee", "d", coupon=Coupon("c", amount=1_000, min_spend=5_001)).discount == 0
    assert checkout(c, "o", "lee", "d", coupon=Coupon("c", percent=50, max_discount=900)).discount == 900


def test_keys_stay_the_same():
    assert payments.idempotency_key(order(), "card") == "o1:card:20000"
    assert quotes.quote_key(make_cart(pen=2, bag=1), True) == "bagx1@48000,penx2@1250|1"
    assert quotes.QuoteCache().quote(make_cart(pen=2)) == 5_500


def test_payment_and_refund():
    p = payments.charge(order(), "card")
    assert payments.looks_duplicate(p, [p])
    with pytest.raises(LimitExceeded):
        payments.charge(order(price=5_000_001), "card")
    o = order(price=10_000, qty=3, discount=1_000)
    r = refunds.refund_item(o, "x", 1, change_of_mind=True)
    assert r.amount == 4_667 and refunds.refundable_left(o, [r]) == 24_333


def test_risk_loyalty_reports():
    orders = [order(price=600_000), order("o2", price=500_000), order("o3", price=9, status="cancelled")]
    assert not risk.needs_review(orders[0])
    assert loyalty.tier(orders) == "silver"
    assert reports.daily_text(orders, "2026-12-01") == "2026-12-01 매출 1,100,000원"
    assert reports.average_order(orders) == 550_000
    assert reports.top_customers(orders, 1) == [("lee", 1_100_000)]
    assert [o.id for o in order_search.at_least(orders, 500_000)] == ["o1", "o2"]
    with pytest.raises(LimitExceeded):
        risk.check_daily_limit(order("o4", price=8_900_001), orders)


def test_split_merge_subscription():
    assert split.split_evenly(order(price=10_000), 3) == [3_340, 3_330, 3_330]
    assert merge.combine([order(shipping=3_000), order("o2", shipping=2_500)]).total == 43_000
    assert subscription.upgrade_cost(Plan("a", 10_000), Plan("b", 20_000), 10, 30) == 3_334
    assert subscription.yearly_price(Plan("a", 9_990)) == 107_900


def test_text():
    o = order(price=11_000, discount=1_000)
    assert invoice.render(o).splitlines() == [
        "주문 o1", "상품 11,000원 x 1 = 11,000원", "할인 -1,000원", "배송비 0원",
        "합계 10,000원 (부가세 909원 포함)"]
    assert notify.order_message(o) == "lee님, 주문 o1의 결제 금액은 10,000원입니다."
    assert audit.order_line(o) == "2026-12-01 order=o1 status=paid total=10,000원"


def test_storage():
    o = order(discount=500)
    assert serialize.order_from_dict(serialize.order_to_dict(o)) == o
    assert csv_io.mismatched([o], csv_io.export_orders([o])) == []


def test_settlement_is_net_of_fee():
    assert sum(settlement.settle([order(price=10_330)]).values()) == 10_030
