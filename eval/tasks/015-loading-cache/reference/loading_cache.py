import asyncio
import time
from collections import OrderedDict


class LoadCancelled(RuntimeError):
    pass


class CacheClosed(RuntimeError):
    pass


class _Load:
    """읽기 하나. 기다리는 쪽은 task 가 아니라 done 을 기다린다."""

    def __init__(self):
        self.waiters = 0
        self.abandoned = False  # 모두 취소됐거나 캐시가 닫힘 → 결과를 버린다
        self.done = asyncio.Event()
        self.value = None
        self.error = None
        self.task = None


class LoadingCache:
    def __init__(self, loader, *, ttl: float, max_size: int, clock=time.monotonic):
        if ttl <= 0:
            raise ValueError("ttl must be > 0")
        if max_size < 1:
            raise ValueError("max_size must be >= 1")
        self._loader, self._ttl, self._max, self._clock = loader, ttl, max_size, clock
        self._values = OrderedDict()  # key -> (값, 만료 시각). 뒤쪽이 최근에 쓴 것
        self._current = {}            # key -> 지금 합류할 수 있는 읽기
        self._loads = set()           # 끝나지 않은 모든 읽기
        self._closed = False

    def _fresh(self, key):
        item = self._values.get(key)
        return item if item is not None and self._clock() < item[1] else None

    async def get(self, key):
        if self._closed:
            raise CacheClosed("cache is closed")
        item = self._fresh(key)
        if item is not None:
            self._values.move_to_end(key)
            return item[0]
        load = self._current.get(key)
        if load is None:
            load = self._current[key] = _Load()
            self._loads.add(load)
            load.task = asyncio.create_task(self._run(key, load))
        load.waiters += 1
        try:
            await load.done.wait()
        except asyncio.CancelledError:
            load.waiters -= 1
            if load.waiters == 0 and not load.done.is_set() and not self._closed:
                self._forget(key, load)
                load.abandoned = True
                load.task.cancel()
                await load.done.wait()
            raise
        if load.error is not None:
            raise load.error
        return load.value

    def _forget(self, key, load):
        if self._current.get(key) is load:
            del self._current[key]

    async def _run(self, key, load):
        try:
            value = await self._loader(key)
            if not load.abandoned:
                load.value = value
                if self._current.get(key) is load:
                    self._store(key, value)
        except asyncio.CancelledError:
            load.error = LoadCancelled(f"loader cancelled itself: {key!r}")
        except BaseException as e:  # noqa: BLE001 - 기다리는 쪽에 그대로 전한다
            load.error = e
        finally:
            if self._closed:
                load.error = CacheClosed("cache is closed")
            self._forget(key, load)
            self._loads.discard(load)
            load.done.set()

    def _store(self, key, value):
        now = self._clock()
        self._values[key] = (value, now + self._ttl)
        self._values.move_to_end(key)
        if len(self._values) > self._max:
            for k in [k for k, (_, until) in self._values.items() if now >= until]:
                del self._values[k]
        while len(self._values) > self._max:
            self._values.popitem(last=False)

    def peek(self, key, default=None):
        item = self._fresh(key)
        return default if item is None else item[0]

    def invalidate(self, key) -> None:
        self._values.pop(key, None)
        self._current.pop(key, None)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._values.clear()
        self._current.clear()
        loads = list(self._loads)
        for load in loads:
            if not load.abandoned:
                load.abandoned = True
                load.task.cancel()
        for load in loads:
            await load.done.wait()
