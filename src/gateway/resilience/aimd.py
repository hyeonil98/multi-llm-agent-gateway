"""AIMD 동시성 제어 (제공사별 하나).

TCP 혼잡 제어와 같은 방식으로 "동시에 보낼 수 있는 요청 수(limit)"를 스스로 찾는다.
- 성공(Additive Increase): limit 을 조금씩 올린다. 한 바퀴(limit 개 성공)에 +a 정도.
- 과부하(Multiplicative Decrease): 429·타임아웃이 오면 limit 을 b 배(예: 절반)로 줄인다.

고정 동시성과 비교하면
- 너무 낮게 잡아서 처리량이 남는 문제, 너무 높게 잡아서 429 가 쏟아지는 문제를 둘 다 줄인다.
- 제공사 허용량이 시간에 따라 바뀌어도 따라간다.

사용 순서
    lease = await limiter.acquire(timeout)   # None 이면 시간 안에 슬롯을 못 얻음
    try: 호출
    finally: limiter.release(lease, outcome)  # "success" / "overload" / "ignore"
"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

Outcome = Literal["success", "overload", "ignore"]


@dataclass(frozen=True)
class Lease:
    """슬롯 하나를 빌린 기록."""

    started: float  # 빌린 시각. 과부하 신호가 '언제 시작한 요청'의 것인지 판단할 때 쓴다
    saturated: bool  # 빌릴 때 한도를 절반 이상 쓰고 있었는지. 증가 여부 판단에 쓴다


class AIMDLimiter:
    def __init__(
        self,
        *,
        initial_limit: float = 4,
        min_limit: float = 1,
        max_limit: float = 32,
        additive_increase: float = 1,
        multiplicative_decrease: float = 0.5,
        clock: Callable[[], float] = time.monotonic,
        on_limit_change: Callable[[float], None] | None = None,
    ) -> None:
        self._limit = float(initial_limit)
        self.min_limit = float(min_limit)
        self.max_limit = float(max_limit)
        self.additive_increase = additive_increase
        self.multiplicative_decrease = multiplicative_decrease
        self._clock = clock
        self._on_limit_change = on_limit_change
        self._in_flight = 0
        self._last_decrease = -math.inf
        self._cond = asyncio.Condition()
        self._wake_tasks: set[asyncio.Task[None]] = set()  # 태스크가 GC 되지 않게 참조를 잡아 둔다

    @property
    def limit(self) -> float:
        return self._limit

    @property
    def in_flight(self) -> int:
        return self._in_flight

    def _has_slot(self) -> bool:
        # limit 은 실수로 관리하고, 실제로 허용하는 동시 요청 수는 내림한 정수 (최소 1)
        return self._in_flight < max(1, math.floor(self._limit))

    async def acquire(self, timeout: float | None = None) -> Lease | None:
        """슬롯을 빌린다. timeout 초 안에 못 빌리면 None."""
        async with self._cond:
            if not self._has_slot():
                if timeout is not None and timeout <= 0:
                    return None
                try:
                    await asyncio.wait_for(self._cond.wait_for(self._has_slot), timeout)
                except TimeoutError:
                    return None
            self._in_flight += 1
            return Lease(started=self._clock(), saturated=self._in_flight >= self._limit / 2)

    def release(self, lease: Lease, outcome: Outcome) -> None:
        self._in_flight = max(0, self._in_flight - 1)

        if outcome == "overload":
            # 같은 과부하 구간에서 받은 429 여러 개로 limit 이 연달아 반토막 나지 않도록,
            # 마지막으로 줄인 시점보다 "먼저 시작한" 요청의 신호는 무시한다.
            if lease.started >= self._last_decrease:
                self._set_limit(max(self.min_limit, self._limit * self.multiplicative_decrease))
                self._last_decrease = self._clock()
        elif outcome == "success":
            # 한도를 절반도 안 쓰던 때의 성공은 "더 보내도 된다"는 근거가 아니므로 올리지 않는다.
            # 한 바퀴(limit 개) 성공하면 약 +additive_increase 가 되도록 1/limit 씩 올린다.
            if lease.saturated:
                self._set_limit(min(self.max_limit,
                                    self._limit + self.additive_increase / self._limit))

        self._notify()

    def _set_limit(self, value: float) -> None:
        if value != self._limit:
            self._limit = value
            if self._on_limit_change:
                self._on_limit_change(value)

    def _notify(self) -> None:
        # release 는 동기 함수라서, 기다리는 쪽을 깨우는 일은 이벤트 루프에 예약한다
        async def wake() -> None:
            async with self._cond:
                self._cond.notify_all()

        try:
            task = asyncio.get_running_loop().create_task(wake())
        except RuntimeError:  # 이벤트 루프 밖(단위 테스트 등)에서 호출된 경우
            return
        self._wake_tasks.add(task)
        task.add_done_callback(self._wake_tasks.discard)
