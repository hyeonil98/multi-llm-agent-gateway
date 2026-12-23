from copy import deepcopy

from txnstore.errors import ReadOnlyError, TransactionClosed
from txnstore.versions import MISSING, TOMBSTONE


class Transaction:
    """Database.begin() 으로 만든다."""

    def __init__(self, db, snapshot, read_only=False):
        self._db = db
        self.snapshot = snapshot
        self.read_only = read_only
        self._writes = {}
        self._savepoints = []  # (이름, 그때의 _writes 사본)
        self._closed = False

    def _check(self, write=False):
        if self._closed:
            raise TransactionClosed("transaction is finished")
        if write and self.read_only:
            raise ReadOnlyError("transaction is read-only")

    def _lookup(self, key):
        if key in self._writes:
            return self._writes[key]
        return self._db.versions.read(key, self.snapshot)

    def get(self, key, default=None):
        self._check()
        value = self._lookup(key)
        if value is MISSING or value is TOMBSTONE:
            return default
        return deepcopy(value)

    def put(self, key, value):
        self._check(write=True)
        self._writes[key] = deepcopy(value)

    def delete(self, key):
        self._check(write=True)
        self._writes[key] = TOMBSTONE

    def scan(self, lo=None, hi=None, *, limit=None, reverse=False):
        self._check()
        out = []
        for key in sorted(set(self._db.versions.keys()) | set(self._writes), reverse=reverse):
            if limit is not None and len(out) >= limit:
                break
            if (lo is not None and key < lo) or (hi is not None and key >= hi):
                continue
            value = self._lookup(key)
            if value is not MISSING and value is not TOMBSTONE:
                out.append((key, deepcopy(value)))
        return out

    # ------------------------------------------------------------ 세이브포인트

    def _find(self, name):
        for i in range(len(self._savepoints) - 1, -1, -1):
            if self._savepoints[i][0] == name:
                return i
        raise KeyError(name)

    def savepoint(self, name):
        self._check()
        self._savepoints.append((name, dict(self._writes)))

    def rollback_to(self, name):
        self._check()
        i = self._find(name)
        self._writes = dict(self._savepoints[i][1])
        del self._savepoints[i + 1:]

    def release(self, name):
        self._check()
        del self._savepoints[self._find(name):]

    # ------------------------------------------------------------ 끝내기

    def commit(self):
        self._check()
        self._closed = True
        self._db.finish(self, self._writes)

    def rollback(self):
        self._check()
        self._closed = True
        self._db.finish(self, {})
