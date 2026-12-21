import pytest
from token_bucket import TokenBucket


class Clock:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def test_starts_full_and_exact_amount_allowed():
    c = Clock()
    b = TokenBucket(rate=1, capacity=3, clock=c)
    assert b.allow(3) is True  # 정확히 n 개 있으면 허용
    assert b.allow() is False


def test_refill_capped_at_capacity():
    c = Clock()
    b = TokenBucket(rate=10, capacity=5, clock=c)
    assert b.allow(5)
    c.t += 100  # 1000 개 찰 시간
    assert b.available() == pytest.approx(5)
    assert b.allow(5)
    assert not b.allow()


def test_partial_refill():
    c = Clock()
    b = TokenBucket(rate=2, capacity=10, clock=c)
    assert b.allow(10)
    c.t += 1.5
    assert b.available() == pytest.approx(3)
    assert b.allow(3)
    assert not b.allow()


def test_denied_request_consumes_nothing():
    c = Clock()
    b = TokenBucket(rate=1, capacity=4, clock=c)
    assert b.allow(3)
    assert not b.allow(2)
    assert b.allow(1)


def test_clock_going_backwards():
    c = Clock()
    b = TokenBucket(rate=1, capacity=5, clock=c)
    assert b.allow(5)
    c.t -= 50
    assert b.available() == pytest.approx(0)
    c.t += 2  # 뒤로 간 시점부터 다시 센다
    assert b.available() == pytest.approx(2)


@pytest.mark.parametrize("rate, cap", [(0, 5), (-1, 5), (1, 0)])
def test_invalid_config(rate, cap):
    with pytest.raises(ValueError):
        TokenBucket(rate=rate, capacity=cap, clock=Clock())


@pytest.mark.parametrize("n", [0, -1, 6])
def test_invalid_n(n):
    b = TokenBucket(rate=1, capacity=5, clock=Clock())
    with pytest.raises(ValueError):
        b.allow(n)
    assert b.available() == pytest.approx(5)
