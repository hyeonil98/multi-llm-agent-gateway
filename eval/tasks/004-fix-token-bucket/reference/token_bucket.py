import time


class TokenBucket:
    def __init__(self, rate: float, capacity: int, clock=time.monotonic):
        if rate <= 0 or capacity < 1:
            raise ValueError("rate must be > 0 and capacity >= 1")
        self.rate = rate
        self.capacity = capacity
        self.tokens = float(capacity)
        self.clock = clock
        self.last = clock()

    def _refill(self) -> None:
        now = self.clock()
        if now > self.last:
            self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.rate)
        self.last = now

    def available(self) -> float:
        self._refill()
        return self.tokens

    def allow(self, n: int = 1) -> bool:
        if n < 1 or n > self.capacity:
            raise ValueError("n out of range")
        self._refill()
        if self.tokens >= n:
            self.tokens -= n
            return True
        return False
