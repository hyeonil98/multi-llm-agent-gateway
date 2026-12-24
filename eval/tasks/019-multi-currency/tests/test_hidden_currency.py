"""고칠 곳마다 테스트 하나. 몇 곳을 놓쳤는지 셀 수 있게 나눠 둔다."""

from decimal import Decimal as D

import pytest
from shop import (
    audit,
    csv_io,
    giftcards,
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
from shop.discounts import discount_for
from shop.errors import CurrencyMismatch, LimitExceeded, ShopError
from shop.models import Coupon, GiftCard, Line, Order, Payment, Plan, Product, Refund
from shop.shipping import shipping_fee

USD = {"currency": "USD", "fx_rate": D("1350.5")}
JPY = {"currency": "JPY", "fx_rate": D("9.1")}


def order(id_="o1", price=2_000, qty=1, **kw):
    merchant = kw.pop("merchant", "main")
    return Order(id_, kw.pop("customer", "lee"), kw.pop("day", "2026-12-01"),
                 [Line("x", "Item", qty, price, merchant)], **kw)


def catalog():
    c = Catalog()
    c.add(Product("won", "W", 1_500))
    c.add(Product("usd", "U", 1_999, "kim", currency="USD"))
    c.add(Product("cheap", "C", 105, currency="USD"))
    c.add(Product("yen", "Y", 1_055, currency="JPY"))
    return c


def cart(sku="usd", qty=1, rate="1350.5", currency="USD"):
    c = Cart(catalog(), currency, D(rate))
    c.add(sku, qty)
    return c


# ---- 모델, 상품, 장바구니

@pytest.mark.parametrize("make", [
    lambda c: Product("a", "a", 1, currency=c), lambda c: Coupon("a", currency=c),
    lambda c: GiftCard("a", 1, currency=c), lambda c: Payment("o", "c", 1, "card", currency=c),
    lambda c: Refund("o", 1, currency=c), lambda c: Plan("a", 1, currency=c),
    lambda c: Order("o", "c", "d", currency=c), lambda c: Cart(Catalog(), c),
], ids=["product", "coupon", "giftcard", "payment", "refund", "plan", "order", "cart"])
def test_unsupported_currency(make):
    make("JPY")
    with pytest.raises(ValueError):
        make("EUR")


def test_set_price_keeps_currency():
    c = catalog()
    c.set_price("usd", 500)
    assert c.get("usd") == Product("usd", "U", 500, "kim", currency="USD")


def test_search_price_by_currency():
    assert [p.sku for p in catalog().search_price(0, 9_999)] == ["won"]
    assert [p.sku for p in catalog().search_price(0, 9_999, "USD")] == ["usd", "cheap"]


def test_cheapest_by_currency():
    assert [p.sku for p in catalog().cheapest(5)] == ["won"]
    assert [p.sku for p in catalog().cheapest(5, currency="USD")] == ["cheap", "usd"]


def test_cart_rejects_other_currency():
    c = cart()
    with pytest.raises(CurrencyMismatch):
        c.add("won")
    assert c.items == {"usd": 1}


def test_cart_copy_keeps_currency():
    c = cart().copy()
    assert (c.currency, c.fx_rate, c.items) == ("USD", D("1350.5"), {"usd": 1})


def test_cart_merge_rejects_other_currency():
    a, b = cart(), cart("yen", currency="JPY", rate="9.1")
    with pytest.raises(CurrencyMismatch):
        a.merge(b)
    assert a.items == {"usd": 1}


# ---- 할인, 배송비, 포인트, 상품권

def test_percent_coupon_floors_to_smallest_unit():
    assert discount_for(Coupon("c", percent=7), cart()) == 139
    assert discount_for(Coupon("c", percent=7), cart("yen", currency="JPY", rate="9.1")) == 73


@pytest.mark.parametrize("coupon", [
    Coupon("c", amount=100), Coupon("c", percent=10, min_spend=1), Coupon("c", percent=10, max_discount=100),
], ids=["amount", "min_spend", "max_discount"])
def test_coupon_with_amount_needs_same_currency(coupon):
    with pytest.raises(CurrencyMismatch):
        discount_for(coupon, cart())


def test_coupon_same_currency():
    assert discount_for(Coupon("c", amount=250, currency="USD"), cart()) == 250


def test_free_shipping_compares_in_won():
    assert shipping_fee(cart(qty=2, rate="1250.62")) == 0        # 39.98달러 = 49,999.8원 → 50,000원
    assert shipping_fee(cart(qty=2, rate="1250.5")) == 240       # 49,995원. 3,000원 = 2.399달러


def test_shipping_fees_convert_separately():
    assert shipping_fee(cart(rate="1350.5"), remote=True) == 222 + 185
    assert shipping_fee(cart("yen", currency="JPY", rate="9.1"), remote=True) == 330 + 275
    assert shipping_fee(cart(rate="1300"), remote=True) == 231 + 192  # 합쳐서 바꾸면 423, 버리면 422


def test_points_value_converts():
    assert points.points_value(5_000, cart(), 1_999) == 370
    assert points.points_value(50_000, cart(), 1_999) == 1_999
    with pytest.raises(ShopError):
        points.points_value(999, cart(), 1_999)


def test_points_earned_in_won():
    assert points.earned(order(**USD)) == 270


def test_points_clawback_in_won():
    assert points.clawback(order(**USD), Refund("o1", 1_000, currency="USD")) == 135


def test_points_clawback_mismatch():
    with pytest.raises(CurrencyMismatch):
        points.clawback(order(**USD), Refund("o1", 1_000))


def test_giftcard_redeem_mismatch_changes_nothing():
    card, o = GiftCard("g", 500), order(**USD)
    with pytest.raises(CurrencyMismatch):
        giftcards.redeem(card, o)
    assert (card.balance, o.card_paid) == (500, 0)


def test_giftcard_restore_mismatch_changes_nothing():
    card, o = GiftCard("g", 500), order(card_paid=300, **USD)
    with pytest.raises(CurrencyMismatch):
        giftcards.restore(card, o)
    assert (card.balance, o.card_paid) == (500, 300)


def test_checkout_inherits_currency():
    card = GiftCard("g", 100, currency="USD")
    o = checkout(cart(), "o", "lee", "2026-12-01", coupon=Coupon("c", percent=7), points=1_000, card=card)
    assert (o.currency, o.fx_rate) == ("USD", D("1350.5"))
    assert (o.discount, o.points_used, o.shipping, o.due) == (139, 74, 222, 1_908)


# ---- 견적, 결제, 환불

def test_quote_key_has_currency_and_rate():
    def key(currency, rate):
        c = Catalog()
        c.add(Product("a", "a", 1_000, currency=currency))
        k = Cart(c, currency, D(rate))
        k.add("a")
        return quotes.quote_key(k, False)

    assert key("KRW", "1") == "ax1@1000|0"
    assert len({key("KRW", "1"), key("USD", "1300"), key("USD", "1400"), key("JPY", "1300")}) == 4


def test_quote_uses_current_rate():
    cache = quotes.QuoteCache()
    assert cache.quote(cart("cheap", rate="1000")) == 405
    assert cache.quote(cart("cheap", rate="1500")) == 305


def test_idempotency_key():
    keys = {payments.idempotency_key(order(**kw), "card") for kw in ({}, USD, JPY)}
    assert "o1:card:2000" in keys and len(keys) == 3


def test_card_limit_in_won():
    with pytest.raises(LimitExceeded):
        payments.charge(order(price=400_000, **USD), "card")
    p = payments.charge(order(price=370_000, **USD), "card")
    assert (p.amount, p.currency) == (370_000, "USD")
    assert payments.charge(order(price=549_450, **JPY), "card").currency == "JPY"  # 4,999,995원


def test_duplicate_needs_same_currency():
    p = Payment("o2", "lee", 1_000, "card", currency="USD")
    assert not payments.looks_duplicate(p, [Payment("o1", "lee", 1_000, "card")])
    assert payments.looks_duplicate(p, [Payment("o1", "lee", 1_000, "card", currency="USD")])


def test_refund_keeps_currency_and_converts_fee():
    o = order(price=1_000, qty=3, discount=100, **USD)
    assert refunds.refund_item(o, "x", 1) == Refund("o1", 967, "defect", "USD")
    assert refunds.refund_item(o, "x", 1, change_of_mind=True).amount == 597


def test_refundable_left_mismatch():
    o = order(**USD)
    assert refunds.refundable_left(o, [Refund("o1", 500, currency="USD"), Refund("zz", 1)]) == 1_500
    with pytest.raises(CurrencyMismatch):
        refunds.refundable_left(o, [Refund("o1", 500)])


# ---- 원화로 모으거나 비교

def test_review_threshold_in_won():
    assert risk.needs_review(order(price=74_047, **USD))      # 1,000,004.7원
    assert not risk.needs_review(order(price=74_046, **USD))  # 999,991원
    assert not risk.needs_review(order(price=109_000, **JPY))


def test_daily_limit_in_won():
    past = [order(price=500_000, **USD), order("o2", price=100_000, **JPY)]  # 6,752,500 + 910,000
    risk.check_daily_limit(order("o3", price=2_337_500), past)
    with pytest.raises(LimitExceeded):
        risk.check_daily_limit(order("o3", price=2_337_501), past)
    with pytest.raises(LimitExceeded):
        risk.check_daily_limit(order("o3", price=200_000, **USD), past)


def test_tier_in_won():
    assert loyalty.tier([order(price=80_000, **USD)]) == "silver"
    assert loyalty.tier([order(price=150_000, **USD), order(price=1_000_000)]) == "gold"


def test_daily_sales_in_won():
    # 주문마다 반올림한 뒤 더한다: 13.505 → 14원 두 번, 9.1 → 9원
    orders = [order(price=1, **USD), order(price=1, **USD), order(price=1, **JPY), order(price=100)]
    assert reports.daily_sales(orders, "2026-12-01") == 137
    assert reports.daily_text(orders, "2026-12-01") == "2026-12-01 매출 137원"


def test_average_in_won():
    assert reports.average_order([order(price=1_000, **USD), order(price=495)]) == 7_000


def test_top_customers_in_won():
    orders = [order(price=1_000, customer="kim", **USD), order(price=9_000, customer="lee"),
              order(price=1_100, customer="park", **JPY)]
    assert reports.top_customers(orders, 2) == [("kim", 13_505), ("park", 10_010)]


def test_at_least_in_won():
    orders = [order("a", price=1_000, **USD), order("b", price=9_999), order("c", price=1_000, **JPY)]
    assert [o.id for o in order_search.at_least(orders, 10_000)] == ["a"]


def test_largest_first_in_won():
    orders = [order("a", price=1_000, **JPY), order("b", price=9_999), order("c", price=1_000, **USD)]
    assert [o.id for o in order_search.largest_first(orders)] == ["c", "b", "a"]


# ---- 정산, 나눠 내기, 묶음, 구독

def test_settlement_by_currency():
    orders = [order(price=1_999, **USD), order(price=1_999, **USD), order(price=1_050, **JPY), order(price=10_330)]
    assert settlement.settle(orders) == {("main", "USD"): 3_879, ("main", "JPY"): 1_019, ("main", "KRW"): 10_030}


def test_split_uses_smallest_unit():
    assert split.split_evenly(order(price=1_000, **USD), 3) == [334, 333, 333]


def test_merge_keeps_currency_and_rejects_other():
    m = merge.combine([order(**USD), order("o2", currency="USD", fx_rate=D(1400))])
    assert (m.currency, m.fx_rate, m.total) == ("USD", D("1350.5"), 4_000)
    with pytest.raises(CurrencyMismatch):
        merge.combine([order(**USD), order("o2")])


def test_upgrade_mismatch():
    with pytest.raises(CurrencyMismatch):
        subscription.upgrade_cost(Plan("a", 1_000), Plan("b", 2_000, currency="USD"), 1, 30)


def test_yearly_price_uses_smallest_unit():
    assert subscription.yearly_price(Plan("a", 999, currency="USD")) == 10_790


# ---- 글

def test_invoice_text():
    o = order(price=123_450, discount=50, points_used=74, shipping=222, **USD)
    assert invoice.render(o).splitlines() == [
        "주문 o1", "Item $1,234.50 x 1 = $1,234.50", "할인 -$0.50", "포인트 -$0.74", "배송비 $2.22",
        "합계 $1,235.48 (부가세 $112.32 포함)"]
    assert "할인 -¥300" in invoice.render(order(discount=300, **JPY))


def test_order_message():
    assert notify.order_message(order(**USD)) == "lee님, 주문 o1의 결제 금액은 $20.00입니다."


def test_refund_message():
    r = Refund("o1", 1_200, currency="JPY")
    assert notify.refund_message(order(**JPY), r) == "lee님, 주문 o1에서 ¥1,200을 환불했습니다."


def test_card_message():
    assert notify.card_message(GiftCard("g", 5, currency="USD")) == "상품권 g의 잔액은 $0.05입니다."


def test_audit_line():
    assert audit.order_line(order(**JPY)) == "2026-12-01 order=o1 status=paid total=¥2,000"


# ---- 저장, CSV

def test_order_storage():
    o = order(**USD)
    d = serialize.order_to_dict(o)
    assert (d["currency"], d["fx_rate"]) == ("USD", "1350.5")
    assert serialize.order_from_dict(d) == o
    del d["currency"], d["fx_rate"]
    assert serialize.order_from_dict(d) == order()


@pytest.mark.parametrize("name, obj", [
    ("refund", Refund("o", 1, "r", currency="JPY")),
    ("coupon", Coupon("c", amount=1, currency="USD")),
    ("card", GiftCard("g", 1, currency="USD")),
])
def test_other_storage(name, obj):
    to, back = getattr(serialize, f"{name}_to_dict"), getattr(serialize, f"{name}_from_dict")
    d = to(obj)
    assert d["currency"] == obj.currency and back(d) == obj
    del d["currency"]
    assert back(d).currency == "KRW"


def test_csv_export():
    text = csv_io.export_orders([order(price=1_230, **USD), order("o2", **JPY), order("o3", price=20_000)])
    assert text.splitlines() == [
        "id,customer,day,status,total,currency", "o1,lee,2026-12-01,paid,12.30,USD",
        "o2,lee,2026-12-01,paid,2000,JPY", "o3,lee,2026-12-01,paid,20000,KRW"]


def test_csv_import():
    assert csv_io.import_totals("id,total,currency\na,1234.56,USD\nb,0.29,USD\nc,300,JPY\n") == {
        "a": (123_456, "USD"), "b": (29, "USD"), "c": (300, "JPY")}
    assert csv_io.import_totals("id,total\na,1000\n") == {"a": (1_000, "KRW")}


def test_csv_mismatch_checks_currency():
    orders = [order("a", price=1_000, **USD), order("b", price=1_000, **JPY)]
    assert csv_io.mismatched(orders, "id,total,currency\na,10.00,USD\nb,1000,KRW\n") == ["b"]
