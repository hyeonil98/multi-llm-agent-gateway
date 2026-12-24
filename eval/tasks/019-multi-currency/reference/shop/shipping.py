from shop import policy
from shop.cart import Cart
from shop.money import from_won, to_won


def shipping_fee(cart: Cart, remote: bool = False) -> int:
    free = to_won(cart.subtotal(), cart.currency, cart.fx_rate) >= policy.FREE_SHIPPING_FROM
    fee = 0 if free else from_won(policy.SHIPPING_FEE, cart.currency, cart.fx_rate)
    if remote:
        fee += from_won(policy.REMOTE_FEE, cart.currency, cart.fx_rate)
    return fee
