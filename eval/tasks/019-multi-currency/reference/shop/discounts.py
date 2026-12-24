from shop.cart import Cart
from shop.models import Coupon
from shop.money import floor_unit, same_currency


def discount_for(coupon: Coupon, cart: Cart) -> int:
    if coupon.amount or coupon.min_spend or coupon.max_discount:
        same_currency(coupon.currency, cart.currency)
    subtotal = cart.subtotal()
    if subtotal < coupon.min_spend:
        return 0
    if coupon.percent:
        off = floor_unit(subtotal * coupon.percent // 100, cart.currency)
        if coupon.max_discount:
            off = min(off, coupon.max_discount)
    else:
        off = coupon.amount
    return min(off, subtotal)
