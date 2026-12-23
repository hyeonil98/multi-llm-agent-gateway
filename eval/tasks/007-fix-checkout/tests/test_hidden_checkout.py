from decimal import Decimal as D

import pytest
from shop.cart import Cart
from shop.catalog import Item
from shop.money import to_money
from shop.pricing import AmountOff, BuyXGetY, PercentOff, checkout

APPLE = Item("A1", "apple", D("1.00"), "food")
PEN = Item("P1", "pen", D("2.50"), "general")
BOOK = Item("B1", "book", D("0.10"), "book")


def cart(*pairs):
    c = Cart()
    for item, qty in pairs:
        c.add(item, qty)
    return c


# ---- money
def test_to_money_half_up():
    assert to_money("0.125") == D("0.13")
    assert to_money("2.675") == D("2.68")
    assert to_money(D("1.005")) == D("1.01")
    assert to_money(3) == D("3.00")
    assert str(to_money("1")) == "1.00"


@pytest.mark.parametrize("bad", [1.5, True, None, [1]])
def test_to_money_type_error(bad):
    with pytest.raises(TypeError):
        to_money(bad)


@pytest.mark.parametrize("bad", ["abc", "", "NaN", "Infinity"])
def test_to_money_value_error(bad):
    with pytest.raises(ValueError):
        to_money(bad)


def test_item_validation():
    with pytest.raises(ValueError):
        Item("X", "x", D("1"), "toys")
    with pytest.raises(ValueError):
        Item("X", "x", D("-1"), "food")
    assert Item("X", "x", "1.005", "food").unit_price == D("1.01")


# ---- cart
def test_add_accumulates():
    c = cart((APPLE, 2))
    c.add(APPLE, 3)
    assert c.quantity("A1") == 5
    assert len(c.lines()) == 1


@pytest.mark.parametrize("bad", [0, -1, 1.0, True, "2"])
def test_add_bad_qty(bad):
    with pytest.raises(ValueError):
        Cart().add(APPLE, bad)


def test_remove_to_zero_drops_line():
    c = cart((APPLE, 2), (PEN, 1))
    c.remove("A1", 2)
    assert c.quantity("A1") == 0
    assert [i.sku for i, _ in c.lines()] == ["P1"]


def test_remove_errors_and_order():
    c = cart((PEN, 1), (APPLE, 2))
    with pytest.raises(KeyError):
        c.remove("ZZ")
    with pytest.raises(ValueError):
        c.remove("A1", 3)
    with pytest.raises(ValueError):
        c.remove("A1", 0)
    assert c.quantity("A1") == 2
    c.remove("A1", 1)
    assert [(i.sku, q) for i, q in c.lines()] == [("P1", 1), ("A1", 1)]
    c.remove("P1")
    assert [i.sku for i, _ in c.lines()] == ["A1"]


# ---- coupons
def test_coupon_validation():
    for bad in (0, 101, -5):
        with pytest.raises(ValueError):
            PercentOff("food", bad)
    with pytest.raises(ValueError):
        BuyXGetY("A1", 0, 1)
    with pytest.raises(ValueError):
        AmountOff(D("0"))
    with pytest.raises(TypeError):
        checkout(cart((APPLE, 1)), ["10%"])


def test_percent_off_not_stacked():
    r = checkout(cart((APPLE, 10)), [PercentOff("food", 10), PercentOff("food", 20), PercentOff("book", 50)])
    assert r.discount == D("2.00")
    assert r.total == D("8.00")


def test_percent_rounding_half_up_per_line():
    # 0.25 의 10% = 0.025 → 0.03
    c = cart((Item("C1", "candy", D("0.25"), "food"), 1), (Item("C2", "gum", D("0.25"), "food"), 1))
    r = checkout(c, [PercentOff("food", 10)])
    assert r.discount == D("0.06")
    assert r.lines == [("C1", 1, D("0.22")), ("C2", 1, D("0.22"))]


def test_buy_x_get_y():
    # 2+1: 7개 → 무료 2개
    r = checkout(cart((APPLE, 7)), [BuyXGetY("A1", 2, 1)])
    assert r.discount == D("2.00")
    assert r.lines == [("A1", 7, D("5.00"))]
    # 2개는 3개 묶음이 안 됨 → 무료 0
    assert checkout(cart((APPLE, 2)), [BuyXGetY("A1", 2, 1)]).discount == D("0.00")


def test_buy_x_get_y_best_of_many_then_percent():
    r = checkout(cart((APPLE, 6)), [BuyXGetY("A1", 2, 1), BuyXGetY("A1", 1, 1), PercentOff("food", 50)])
    # 1+1 → 무료 3, 남은 3.00 의 50% = 1.50
    assert r.lines == [("A1", 6, D("1.50"))]
    assert r.discount == D("4.50")


def test_tax_after_item_discounts():
    r = checkout(cart((PEN, 4)), [PercentOff("general", 50)])
    # 10.00 → 5.00, 세금 0.40
    assert r.tax == D("0.40")
    assert r.total == D("5.40")


def test_tax_rounding_half_up():
    # 0.10 * 0.05 = 0.005 → 0.01
    r = checkout(cart((BOOK, 1)))
    assert r.tax == D("0.01")
    assert r.total == D("0.11")


def test_custom_tax_rates_missing_category_zero():
    r = checkout(cart((PEN, 2), (APPLE, 1)), tax_rates={"food": D("0.10")})
    assert r.tax == D("0.10")


def test_amount_off_eligibility_uses_discounted_amount():
    c = cart((PEN, 4))  # 10.00
    r = checkout(c, [PercentOff("general", 50), AmountOff(D("3"), min_subtotal=D("6"))])
    assert r.discount == D("5.00")  # 5.00 < 6 → 금액 할인 없음
    r = checkout(c, [PercentOff("general", 50), AmountOff(D("3"), min_subtotal=D("5"))])
    assert r.discount == D("8.00")


def test_amount_off_best_eligible_and_tax_unchanged():
    c = cart((PEN, 4))
    r = checkout(c, [AmountOff(D("2")), AmountOff(D("4"), min_subtotal=D("20")), AmountOff(D("3"))])
    assert r.discount == D("3.00")
    assert r.tax == D("0.80")
    assert r.total == D("7.80")


def test_amount_off_capped():
    r = checkout(cart((APPLE, 2)), [AmountOff(D("5"))])
    assert r.discount == D("2.00")
    assert r.total == D("0.00")


def test_full_receipt():
    c = cart((APPLE, 5), (PEN, 3), (BOOK, 10))
    r = checkout(c, [BuyXGetY("A1", 4, 1), PercentOff("general", 10), AmountOff(D("1"), D("10"))])
    # apple 5.00 - 1.00 = 4.00, pen 7.50 - 0.75 = 6.75 (tax 0.54), book 1.00 (tax 0.05)
    assert r.subtotal == D("13.50")
    assert r.lines == [("A1", 5, D("4.00")), ("P1", 3, D("6.75")), ("B1", 10, D("1.00"))]
    assert r.discount == D("2.75")
    assert r.tax == D("0.59")
    assert r.total == D("11.34")
    assert r.total == r.subtotal - r.discount + r.tax
