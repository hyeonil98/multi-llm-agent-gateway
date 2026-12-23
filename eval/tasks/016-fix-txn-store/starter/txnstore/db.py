from txnstore.errors import ConflictError
from txnstore.txn import Transaction
from txnstore.versions import VersionStore


class Database:
    def __init__(self):
        self.versions = VersionStore()
        self._ts = 0  # 마지막 커밋 번호
        self._active = []

    def begin(self, read_only=False):
        txn = Transaction(self, self._ts, read_only)
        self._active.append(txn)
        return txn

    def apply(self, txn, writes, touched):
        """충돌을 검사하고 쓴 내용을 반영한다."""
        for key in touched:
            if self.versions.latest_ts(key) > txn.snapshot:
                raise ConflictError(key)
        self._ts += 1
        for key, value in writes.items():
            self.versions.add(key, self._ts, value)
        self.forget(txn)

    def forget(self, txn):
        self._active.remove(txn)

    def vacuum(self):
        horizon = self._active[-1].snapshot if self._active else self._ts
        return self.versions.vacuum(horizon)

    def version_count(self, key):
        return self.versions.count(key)
