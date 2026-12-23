from decimal import Decimal

from shop.cart import Cart
from shop.catalog import Item
from shop.pricing import AmountOff, PercentOff, checkout

APPLE = Item("A1", "apple", Decimal("1.00"), "food")
PEN = Item("P1", "pen", Decimal("2.50"), "general")


def test_simple_checkout():
    cart = Cart()
    cart.add(APPLE, 3)
    cart.add(PEN, 2)
    r = checkout(cart)
    assert r.subtotal == Decimal("8.00")
    assert r.tax == Decimal("0.40")  # pen 5.00 * 8%
    assert r.total == Decimal("8.40")


def test_percent_off():
    cart = Cart()
    cart.add(APPLE, 10)
    r = checkout(cart, [PercentOff("food", 10)])
    assert r.discount == Decimal("1.00")
    assert r.total == Decimal("9.00")


def test_amount_off():
    cart = Cart()
    cart.add(PEN, 4)
    r = checkout(cart, [AmountOff(Decimal("3"), min_subtotal=Decimal("5"))])
    assert r.discount == Decimal("3.00")
