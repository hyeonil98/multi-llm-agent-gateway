import asyncio
import functools

import pytest
from loading_cache import CacheClosed, LoadCancelled, LoadingCache


def aio(fn):
    @functools.wraps(fn)
    def run():
        async def limited():
            await asyncio.wait_for(fn(), 5)
        asyncio.run(limited())
    return run


async def settle():
    for _ in range(20):
        await asyncio.sleep(0)


class Env:
    """로더 호출마다 future 를 하나 만들고, 테스트가 원하는 때에 끝낸다."""

    def __init__(self, ttl=10, max_size=10):
        self.now = 0.0
        self.calls = []       # (key, future)
        self.cancelled = []   # 취소된 호출 번호
        self.cleaned = []     # 정리가 끝난 호출 번호
        self.cleanup = None   # Event 를 넣으면 정리가 그때까지 걸린다
        self.on_cancel = None  # 취소를 삼키고 할 일
        self.cache = LoadingCache(self.load, ttl=ttl, max_size=max_size, clock=lambda: self.now)

    async def load(self, key):
        i = len(self.calls)
        fut = asyncio.get_running_loop().create_future()
        self.calls.append((key, fut))
        try:
            return await fut
        except asyncio.CancelledError:
            self.cancelled.append(i)
            if self.cleanup is not None:
                await self.cleanup.wait()
            if self.on_cancel is not None:
                return self.on_cancel()
            raise
        finally:
            self.cleaned.append(i)

    def start(self, key):
        return asyncio.ensure_future(self.cache.get(key))

    def finish(self, i, value):
        self.calls[i][1].set_result(value)

    async def put(self, key, value):
        t = self.start(key)
        await settle()
        self.finish(-1, value)
        assert await t == value


def test_arguments():
    for kw in (dict(ttl=0, max_size=1), dict(ttl=-1, max_size=1), dict(ttl=1, max_size=0)):
        with pytest.raises(ValueError):
            LoadingCache(None, **kw)
    assert issubclass(LoadCancelled, RuntimeError) and issubclass(CacheClosed, RuntimeError)


@aio
async def test_shares_one_load_and_caches():
    e = Env()
    ts = [e.start("k") for _ in range(3)]
    other = e.start("x")
    await settle()
    assert [k for k, _ in e.calls] == ["k", "x"]
    e.finish(0, "v")
    e.finish(1, "w")
    assert await asyncio.gather(*ts, other) == ["v", "v", "v", "w"]
    assert await e.cache.get("k") == "v" and len(e.calls) == 2


@aio
async def test_none_is_cached():
    e = Env()
    await e.put("k", None)
    assert await e.cache.get("k") is None and len(e.calls) == 1
    assert e.cache.peek("k", "d") is None


@aio
async def test_ttl_counts_from_completion():
    e = Env(ttl=10)
    t = e.start("k")
    await settle()
    e.now = 100
    e.finish(0, 1)
    await t
    e.now = 109.9
    assert await e.cache.get("k") == 1 and e.cache.peek("k") == 1
    e.now = 110
    assert e.cache.peek("k", "gone") == "gone"
    t = e.start("k")
    await settle()
    assert len(e.calls) == 2
    e.finish(1, 2)
    assert await t == 2


@aio
async def test_error_reaches_everyone_and_is_not_cached():
    e = Env()
    ts = [e.start("k") for _ in range(2)]
    await settle()
    e.calls[0][1].set_exception(KeyError("boom"))
    got = await asyncio.gather(*ts, return_exceptions=True)
    assert [type(x) for x in got] == [KeyError, KeyError]
    await e.put("k", 1)
    assert len(e.calls) == 2


@aio
async def test_loader_that_raises_when_called():
    calls = []

    def loader(key):
        calls.append(key)
        raise OSError("no")
    c = LoadingCache(loader, ttl=1, max_size=1)
    for _ in range(2):
        with pytest.raises(OSError):
            await c.get("k")
    assert len(calls) == 2


@aio
async def test_cancelling_one_waiter_keeps_load():
    e = Env()
    first, second = e.start("k"), e.start("k")
    await settle()
    first.cancel()  # 읽기를 시작한 쪽
    await settle()
    assert first.cancelled() and not second.done() and e.cancelled == []
    third = e.start("k")
    await settle()
    e.finish(0, "v")
    assert await second == "v" and await third == "v" and len(e.calls) == 1


@aio
async def test_last_cancel_waits_for_cleanup():
    e = Env()
    e.cleanup = asyncio.Event()
    a, b = e.start("k"), e.start("k")
    await settle()
    a.cancel()
    b.cancel()
    await settle()
    assert e.cancelled == [0] and a.cancelled() and not b.done()
    e.cleanup.set()
    with pytest.raises(asyncio.CancelledError):
        await b
    assert e.cleaned == [0]
    assert e.cache.peek("k", "none") == "none"


@aio
async def test_get_during_cleanup_starts_fresh_load():
    e = Env()
    e.cleanup = asyncio.Event()
    a = e.start("k")
    await settle()
    a.cancel()
    await settle()
    b = e.start("k")
    await settle()
    assert len(e.calls) == 2 and e.cancelled == [0]
    e.cleanup.set()
    await settle()
    assert a.cancelled() and not b.done()
    c = e.start("k")  # 이전 읽기의 정리가 새 읽기를 지우면 안 된다
    await settle()
    assert len(e.calls) == 2
    e.finish(1, "new")
    assert await b == "new" and await c == "new"
    assert e.cache.peek("k") == "new"


@aio
async def test_result_of_cancelled_load_is_dropped():
    def fail():
        raise ValueError("late")
    for swallow in (lambda: "late", fail):
        e = Env()
        e.on_cancel = swallow
        t = e.start("k")
        await settle()
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        assert e.cache.peek("k", "none") == "none"
        e.on_cancel = None
        await e.put("k", 1)
        assert len(e.calls) == 2


@aio
async def test_loader_cancelling_itself():
    e = Env()
    ts = [e.start("k") for _ in range(2)]
    await settle()
    e.calls[0][1].cancel()
    got = await asyncio.gather(*ts, return_exceptions=True)
    assert [type(x) for x in got] == [LoadCancelled, LoadCancelled]
    await e.put("k", 1)


@aio
async def test_invalidate_stored_value():
    e = Env()
    await e.put("k", 1)
    e.cache.invalidate("k")
    e.cache.invalidate("missing")
    assert e.cache.peek("k") is None
    await e.put("k", 2)
    assert await e.cache.get("k") == 2


@aio
async def test_invalidate_during_load():
    e = Env()
    old = e.start("k")
    await settle()
    e.cache.invalidate("k")
    new = e.start("k")
    await settle()
    assert len(e.calls) == 2
    e.finish(1, "new")
    assert await new == "new"
    e.finish(0, "old")
    assert await old == "old"
    assert await e.cache.get("k") == "new" and len(e.calls) == 2


@aio
async def test_old_load_finishing_first_is_not_cached():
    e = Env()
    old = e.start("k")
    await settle()
    e.cache.invalidate("k")
    e.finish(0, "old")
    assert await old == "old"
    assert e.cache.peek("k", "none") == "none"
    # 새 읽기가 있는 동안 옛 읽기가 끝나도 새 읽기에 계속 합류할 수 있어야 한다
    a = e.start("k")
    await settle()
    e.cache.invalidate("k")
    b = e.start("k")
    await settle()
    e.finish(1, "a")
    assert await a == "a"
    c = e.start("k")
    await settle()
    assert len(e.calls) == 3
    e.finish(2, "b")
    assert await b == "b" and await c == "b"


@aio
async def test_cancel_counts_only_waiters_of_that_load():
    e = Env()
    old = e.start("k")
    await settle()
    e.cache.invalidate("k")
    new = e.start("k")
    await settle()
    old.cancel()
    await settle()
    assert e.cancelled == [0] and old.cancelled() and not new.done()
    joined = e.start("k")
    await settle()
    assert len(e.calls) == 2
    e.finish(1, "v")
    assert await new == "v" and await joined == "v"


@aio
async def test_lru_order():
    e = Env(max_size=2)
    await e.put("a", 1)
    await e.put("b", 2)
    assert await e.cache.get("a") == 1
    assert e.cache.peek("b") == 2  # 순서에 영향 없음
    await e.put("c", 3)
    assert [e.cache.peek(k) for k in "abc"] == [1, None, 3]


@aio
async def test_expired_values_go_first():
    e = Env(ttl=10, max_size=2)
    await e.put("old", 1)
    e.now = 5
    await e.put("live", 2)
    e.now = 9
    assert await e.cache.get("old") == 1  # 가장 최근에 썼지만 먼저 만료된다
    e.now = 10
    await e.put("new", 3)
    assert e.cache.peek("live") == 2 and e.cache.peek("new") == 3 and e.cache.peek("old") is None


@aio
async def test_loading_keys_do_not_count():
    e = Env(max_size=1)
    await e.put("a", 1)
    t = e.start("b")
    await settle()
    assert e.cache.peek("a") == 1
    e.finish(-1, 2)
    await t
    assert e.cache.peek("a") is None and e.cache.peek("b") == 2


@aio
async def test_close():
    e = Env()
    await e.put("done", 1)
    e.cleanup = asyncio.Event()
    a = e.start("k")
    await settle()
    e.cache.invalidate("k")
    b, c = e.start("k"), e.start("k")
    await settle()
    closing = asyncio.ensure_future(e.cache.close())
    await settle()
    assert sorted(e.cancelled) == [1, 2] and not closing.done()
    e.cleanup.set()
    await closing
    assert sorted(e.cleaned) == [0, 1, 2]
    got = await asyncio.gather(a, b, c, return_exceptions=True)
    assert [type(x) for x in got] == [CacheClosed] * 3
    with pytest.raises(CacheClosed):
        await e.cache.get("done")
    assert e.cache.peek("done", "d") == "d"
    await e.cache.close()


@aio
async def test_close_waits_for_abandoned_load():
    e = Env()
    e.cleanup = asyncio.Event()
    a = e.start("k")
    await settle()
    a.cancel()
    await settle()
    closing = asyncio.ensure_future(e.cache.close())
    await settle()
    assert not closing.done()
    e.cleanup.set()
    await closing
    with pytest.raises(asyncio.CancelledError):
        await a
