from txnstore.errors import ConflictError
from txnstore.txn import Transaction
from txnstore.versions import VersionStore


class Database:
    def __init__(self):
        self.versions = VersionStore()
        self._ts = 0  # 마지막 커밋 번호
        self._active = set()

    def begin(self, read_only=False):
        txn = Transaction(self, self._ts, read_only)
        self._active.add(txn)
        return txn

    def finish(self, txn, writes):
        """트랜잭션이 끝날 때 부른다. writes 가 있으면 충돌을 검사하고 반영한다."""
        self._active.discard(txn)
        for key in writes:
            if self.versions.latest_ts(key) > txn.snapshot:
                raise ConflictError(key)
        if writes:
            self._ts += 1
            for key, value in writes.items():
                self.versions.add(key, self._ts, value)

    def vacuum(self):
        horizon = min((t.snapshot for t in self._active), default=self._ts)
        return self.versions.vacuum(horizon)

    def version_count(self, key):
        return self.versions.count(key)
