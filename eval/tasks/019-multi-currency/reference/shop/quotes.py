"""배송비까지 넣은 견적. 계산이 잦아서 캐시한다."""

from shop.cart import Cart
from shop.shipping import shipping_fee


def quote_key(cart: Cart, remote: bool) -> str:
    items = ",".join(f"{x.sku}x{x.qty}@{x.unit_price}" for x in sorted(cart.lines(), key=lambda x: x.sku))
    key = f"{items}|{int(remote)}"
    return key if cart.currency == "KRW" else f"{key}|{cart.currency}@{cart.fx_rate}"


class QuoteCache:
    def __init__(self) -> None:
        self._data: dict[str, int] = {}

    def quote(self, cart: Cart, remote: bool = False) -> int:
        key = quote_key(cart, remote)
        if key not in self._data:
            self._data[key] = cart.subtotal() + shipping_fee(cart, remote)
        return self._data[key]
