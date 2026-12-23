"""키마다 (커밋 번호, 값) 목록을 오래된 순서로 보관한다."""

TOMBSTONE = object()  # 삭제 표시


class VersionStore:
    def __init__(self):
        self._versions = {}

    def add(self, key, ts, value):
        self._versions.setdefault(key, []).append((ts, value))

    def read(self, key, snapshot):
        """snapshot 시점에 보이는 값. 없으면 None."""
        for ts, value in reversed(self._versions.get(key, [])):
            if ts <= snapshot:
                return value
        return None

    def latest_ts(self, key):
        versions = self._versions.get(key)
        return versions[-1][0] if versions else 0

    def keys(self):
        return self._versions.keys()

    def count(self, key):
        return len(self._versions.get(key, ()))

    def vacuum(self, horizon):
        removed = 0
        for key, versions in list(self._versions.items()):
            keep = [v for v in versions if v[0] >= horizon] or versions[-1:]
            if keep[-1][1] is TOMBSTONE:
                keep = []
            removed += len(versions) - len(keep)
            if keep:
                self._versions[key] = keep
            else:
                del self._versions[key]
        return removed
