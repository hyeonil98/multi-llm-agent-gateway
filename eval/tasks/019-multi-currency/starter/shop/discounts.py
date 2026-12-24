from shop.cart import Cart
from shop.models import Coupon
from shop.money import floor10


def discount_for(coupon: Coupon, cart: Cart) -> int:
    subtotal = cart.subtotal()
    if subtotal < coupon.min_spend:
        return 0
    if coupon.percent:
        off = floor10(subtotal * coupon.percent // 100)
        if coupon.max_discount:
            off = min(off, coupon.max_discount)
    else:
        off = coupon.amount
    return min(off, subtotal)
