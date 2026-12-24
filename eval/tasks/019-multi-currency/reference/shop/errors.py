class ShopError(Exception):
    pass


class CurrencyMismatch(ShopError):
    pass


class LimitExceeded(ShopError):
    pass
