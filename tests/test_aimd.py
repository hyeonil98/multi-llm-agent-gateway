"""AIMD: 성공 시 증가, 과부하 시 감소, 경계값, 같은 구간의 연속 429 처리, 대기."""

import asyncio

from gateway.resilience.aimd import AIMDLimiter


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        self.t += 0.001  # 호출할 때마다 조금씩 흐른다
        return self.t


def make(**kw):
    defaults = dict(initial_limit=4, min_limit=1, max_limit=8,
                    additive_increase=1, multiplicative_decrease=0.5, clock=Clock())
    return AIMDLimiter(**{**defaults, **kw})


async def test_success_increases_when_busy():
    lim = make()
    tokens = [await lim.acquire(0) for _ in range(4)]
    for t in tokens:
        lim.release(t, "success")
    # 첫 요청은 한도 절반 미만에서 빌렸으므로 제외, 나머지 3개가 1/limit 씩 올림
    assert 4.5 < lim.limit < 5.0


async def test_success_does_not_increase_when_idle():
    lim = make()
    t = await lim.acquire(0)
    lim.release(t, "success")  # 4개 중 1개만 쓰는 중 → 늘릴 근거 없음
    assert lim.limit == 4


async def test_overload_halves_once_per_burst():
    lim = make()
    tokens = [await lim.acquire(0) for _ in range(4)]
    for t in tokens:  # 같은 시점에 시작한 요청 4개가 모두 429
        lim.release(t, "overload")
    assert lim.limit == 2  # 4 → 2 한 번만. 4 → 0.25 가 아님


async def test_overload_after_decrease_decreases_again():
    lim = make()
    t1 = await lim.acquire(0)
    lim.release(t1, "overload")
    t2 = await lim.acquire(0)  # 줄인 뒤에 시작한 요청
    lim.release(t2, "overload")
    assert lim.limit == 1


async def test_bounds():
    lim = make(initial_limit=1, min_limit=1)
    t = await lim.acquire(0)
    lim.release(t, "overload")
    assert lim.limit == 1
    lim = make(initial_limit=8, max_limit=8)
    tokens = [await lim.acquire(0) for _ in range(8)]
    for t in tokens:
        lim.release(t, "success")
    assert lim.limit == 8


async def test_acquire_waits_and_times_out():
    lim = make(initial_limit=1)
    t = await lim.acquire(0)
    assert await lim.acquire(0.01) is None  # 자리가 없음

    async def later():
        await asyncio.sleep(0.02)
        lim.release(t, "ignore")

    asyncio.create_task(later())
    assert await lim.acquire(1) is not None  # 반납되면 들어감


async def test_ignore_changes_nothing():
    lim = make()
    t = await lim.acquire(0)
    lim.release(t, "ignore")
    assert lim.limit == 4 and lim.in_flight == 0
