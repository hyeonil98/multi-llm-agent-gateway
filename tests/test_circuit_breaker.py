"""서킷 브레이커: CLOSED → OPEN → HALF_OPEN → CLOSED/OPEN 전이."""

from gateway.resilience.circuit_breaker import CircuitBreaker, State


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def make(**kw):
    clock = Clock()
    changes = []
    b = CircuitBreaker(failure_threshold=3, open_seconds=10, clock=clock,
                       on_state_change=lambda o, n: changes.append((o, n)), **kw)
    return b, clock, changes


def test_opens_after_consecutive_failures():
    b, _, changes = make()
    for _ in range(2):
        assert b.allow()
        b.record_failure()
    assert b.state is State.CLOSED
    b.allow()
    b.record_failure()
    assert b.state is State.OPEN
    assert not b.allow()
    assert changes == [(State.CLOSED, State.OPEN)]


def test_success_resets_failure_count():
    b, _, _ = make()
    b.record_failure()
    b.record_failure()
    b.record_success()
    b.record_failure()
    b.record_failure()
    assert b.state is State.CLOSED


def test_half_open_allows_one_trial_then_closes_on_success():
    b, clock, _ = make()
    for _ in range(3):
        b.record_failure()
    clock.t = 10
    assert b.state is State.HALF_OPEN
    assert b.allow()
    assert not b.allow()  # 시험 요청은 하나만
    b.record_success()
    assert b.state is State.CLOSED
    assert b.allow()


def test_half_open_failure_reopens():
    b, clock, _ = make()
    for _ in range(3):
        b.record_failure()
    clock.t = 10
    assert b.allow()
    b.record_failure()
    assert b.state is State.OPEN
    clock.t = 19.9
    assert not b.allow()
    clock.t = 20
    assert b.allow()


def test_ignored_releases_half_open_slot():
    b, clock, _ = make()
    for _ in range(3):
        b.record_failure()
    clock.t = 10
    assert b.allow()
    b.record_ignored()  # 예: 400 이나 클라이언트 취소
    assert b.state is State.HALF_OPEN
    assert b.allow()
