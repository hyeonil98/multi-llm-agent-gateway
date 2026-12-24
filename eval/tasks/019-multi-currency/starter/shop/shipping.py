from shop import policy
from shop.cart import Cart


def shipping_fee(cart: Cart, remote: bool = False) -> int:
    fee = 0 if cart.subtotal() >= policy.FREE_SHIPPING_FROM else policy.SHIPPING_FEE
    if remote:
        fee += policy.REMOTE_FEE
    return fee
