from shop.cart import Cart
from shop.discounts import discount_for
from shop.giftcards import redeem
from shop.models import Coupon, GiftCard, Order
from shop.points import points_value
from shop.shipping import shipping_fee


def checkout(cart: Cart, order_id: str, customer: str, day: str, *, coupon: Coupon | None = None,
             points: int = 0, card: GiftCard | None = None, remote: bool = False) -> Order:
    subtotal = cart.subtotal()
    discount = discount_for(coupon, cart) if coupon else 0
    used = points_value(points, cart, subtotal - discount)
    order = Order(order_id, customer, day, cart.lines(), discount, used, shipping_fee(cart, remote),
                  currency=cart.currency, fx_rate=cart.fx_rate)
    if card:
        redeem(card, order)
    return order
