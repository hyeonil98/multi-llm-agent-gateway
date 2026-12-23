from txnstore.errors import ReadOnlyError, TransactionClosed
from txnstore.versions import TOMBSTONE


class Transaction:
    """Database.begin() 으로 만든다."""

    def __init__(self, db, snapshot, read_only=False):
        self._db = db
        self.snapshot = snapshot
        self.read_only = read_only
        self._writes = {}
        self._touched = set()  # 충돌 검사에 쓰는 키
        self._savepoints = {}  # 이름 -> 그때의 _writes 사본
        self._closed = False

    def _check(self, write=False):
        if self._closed:
            raise TransactionClosed("transaction is finished")
        if write and self.read_only:
            self.rollback()
            raise ReadOnlyError("transaction is read-only")

    def _lookup(self, key):
        if key in self._writes:
            return self._writes[key]
        return self._db.versions.read(key, self.snapshot)

    def get(self, key, default=None):
        self._check()
        value = self._lookup(key)
        if value is None or value is TOMBSTONE:
            return default
        return value

    def put(self, key, value):
        self._check(write=True)
        self._writes[key] = value
        self._touched.add(key)

    def delete(self, key):
        self._check(write=True)
        if self.get(key) is not None:
            self._writes[key] = TOMBSTONE
            self._touched.add(key)

    def scan(self, lo=None, hi=None, *, limit=None, reverse=False):
        self._check()
        keys = sorted(set(self._db.versions.keys()) | set(self._writes))
        keys = [k for k in keys if (lo is None or k >= lo) and (hi is None or k < hi)]
        if limit:
            keys = keys[:limit]
        if reverse:
            keys.reverse()
        out = []
        for key in keys:
            value = self._lookup(key)
            if value is not None and value is not TOMBSTONE:
                out.append((key, value))
        return out

    # ------------------------------------------------------------ 세이브포인트

    def savepoint(self, name):
        self._check()
        self._savepoints[name] = dict(self._writes)

    def rollback_to(self, name):
        self._check()
        self._writes = self._savepoints[name]
        names = list(self._savepoints)
        for later in names[names.index(name) + 1:]:
            del self._savepoints[later]

    def release(self, name):
        self._check()
        del self._savepoints[name]

    # ------------------------------------------------------------ 끝내기

    def commit(self):
        self._check()
        self._db.apply(self, self._writes, self._touched)
        self._closed = True

    def rollback(self):
        self._check()
        self._writes = {}
        self._closed = True
        self._db.forget(self)
