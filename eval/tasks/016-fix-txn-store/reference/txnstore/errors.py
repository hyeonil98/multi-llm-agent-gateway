class StoreError(Exception):
    pass


class ConflictError(StoreError):
    pass


class ReadOnlyError(StoreError):
    pass


class TransactionClosed(StoreError):
    pass
