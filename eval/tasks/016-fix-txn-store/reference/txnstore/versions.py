"""키마다 (커밋 번호, 값) 목록을 오래된 순서로 보관한다."""

from bisect import bisect_right

TOMBSTONE = object()  # 삭제 표시
MISSING = object()    # 버전이 아예 없음


class VersionStore:
    def __init__(self):
        self._versions = {}

    def add(self, key, ts, value):
        self._versions.setdefault(key, []).append((ts, value))

    def read(self, key, snapshot):
        """snapshot 시점에 보이는 값. TOMBSTONE 이나 MISSING 일 수 있다."""
        versions = self._versions.get(key, [])
        i = bisect_right(versions, snapshot, key=lambda v: v[0])
        return versions[i - 1][1] if i else MISSING

    def latest_ts(self, key):
        versions = self._versions.get(key)
        return versions[-1][0] if versions else 0

    def keys(self):
        return self._versions.keys()

    def count(self, key):
        return len(self._versions.get(key, ()))

    def vacuum(self, horizon):
        removed = 0
        for key in list(self._versions):
            versions = self._versions[key]
            i = bisect_right(versions, horizon, key=lambda v: v[0])
            keep_from = max(i - 1, 0)
            if i and versions[i - 1][1] is TOMBSTONE:
                keep_from = i
            removed += keep_from
            if keep_from == len(versions):
                del self._versions[key]
            else:
                self._versions[key] = versions[keep_from:]
        return removed
