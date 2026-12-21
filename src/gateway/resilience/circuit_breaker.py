"""서킷 브레이커 (제공사별 하나).

장애 난 제공사에 요청을 계속 보내면 매 요청이 타임아웃까지 기다렸다가 실패한다.
연속 실패가 기준을 넘으면 한동안 그 제공사를 아예 건너뛰고(OPEN) 바로 다음 후보로 간다.

    CLOSED ──(연속 실패 N회)──▶ OPEN ──(open_seconds 경과)──▶ HALF_OPEN
       ▲                                                       │
       └────────────(시험 요청 성공)──────────────────────────┤
                     (시험 요청 실패) ──▶ OPEN ◀───────────────┘

사용 순서
    if breaker.allow():          # False 면 이 후보는 건너뜀
        try: 호출
        성공 → record_success() / 제공사 탓 실패 → record_failure() / 그 외 → record_ignored()
"""

from __future__ import annotations

import time
from collections.abc import Callable
from enum import Enum


class State(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


# Prometheus 게이지에 넣을 숫자
STATE_VALUE = {State.CLOSED: 0, State.HALF_OPEN: 1, State.OPEN: 2}


class CircuitBreaker:
    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        open_seconds: float = 30.0,
        half_open_max_calls: int = 1,
        clock: Callable[[], float] = time.monotonic,  # 테스트에서 시간을 조작하려고 주입
        on_state_change: Callable[[State, State], None] | None = None,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.open_seconds = open_seconds
        self.half_open_max_calls = half_open_max_calls
        self._clock = clock
        self._on_state_change = on_state_change
        self._state = State.CLOSED
        self._failures = 0  # CLOSED 상태의 연속 실패 수
        self._opened_at = 0.0
        self._half_open_calls = 0  # HALF_OPEN 에서 진행 중인 시험 요청 수

    @property
    def state(self) -> State:
        # OPEN 이 끝났는지는 누가 물어볼 때 확인한다 (별도 타이머 없이)
        if self._state is State.OPEN and self._clock() - self._opened_at >= self.open_seconds:
            self._transition(State.HALF_OPEN)
        return self._state

    def allow(self) -> bool:
        """이 제공사로 요청을 보내도 되는지. True 를 받았으면 반드시 record_* 중 하나를 호출."""
        state = self.state
        if state is State.CLOSED:
            return True
        if state is State.HALF_OPEN and self._half_open_calls < self.half_open_max_calls:
            self._half_open_calls += 1
            return True
        return False

    def record_success(self) -> None:
        if self._state is State.HALF_OPEN:
            self._transition(State.CLOSED)
        self._failures = 0

    def record_failure(self) -> None:
        if self._state is State.HALF_OPEN:
            self._open()  # 시험 요청이 실패 → 다시 OPEN
            return
        self._failures += 1
        if self._state is State.CLOSED and self._failures >= self.failure_threshold:
            self._open()

    def record_ignored(self) -> None:
        """제공사 탓이 아닌 결과(400, 401, 클라이언트 취소 등). 상태는 그대로, 시험 슬롯만 반납."""
        if self._state is State.HALF_OPEN and self._half_open_calls > 0:
            self._half_open_calls -= 1

    def _open(self) -> None:
        self._opened_at = self._clock()
        self._transition(State.OPEN)

    def _transition(self, new: State) -> None:
        old = self._state
        if old is new:
            return
        self._state = new
        self._failures = 0
        self._half_open_calls = 0
        if self._on_state_change:
            self._on_state_change(old, new)
