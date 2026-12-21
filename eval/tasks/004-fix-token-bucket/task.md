아래 `token_bucket.py` 는 요청 속도 제한용 토큰 버킷입니다. 명세대로 동작하지 않는 곳이 있습니다.
명세를 모두 만족하도록 고친 `token_bucket.py` 전체를 작성하세요. 클래스·메서드 이름과 인자는 바꾸지 마세요.

```python
import time


class TokenBucket:
    def __init__(self, rate: float, capacity: int, clock=time.monotonic):
        self.rate = rate
        self.capacity = capacity
        self.tokens = capacity
        self.clock = clock
        self.last = clock()

    def allow(self, n: int = 1) -> bool:
        now = self.clock()
        self.tokens += (now - self.last) * self.rate
        self.last = now
        if self.tokens > n:
            self.tokens -= n
            return True
        return False
```

명세
- `TokenBucket(rate, capacity, clock=time.monotonic)`: 초당 `rate` 개씩 토큰이 차고, 최대 `capacity` 개까지 쌓인다.
  처음에는 가득 차 있다. `rate <= 0` 이거나 `capacity < 1` 이면 `ValueError`
- `clock` 은 초 단위 시각(float)을 돌려주는 함수. 테스트는 가짜 시계를 넘긴다
- `allow(n=1)`: 토큰이 `n` 개 이상 있으면 `n` 개를 쓰고 `True`, 아니면 아무것도 쓰지 않고 `False`
- `n < 1` 이거나 `n > capacity` 이면 `ValueError` (절대 허용될 수 없는 요청)
- 오래 쉬어도 토큰은 `capacity` 를 넘지 않는다
- 시계가 뒤로 가면(이전보다 작은 값) 그 사이에는 토큰이 차지 않은 것으로 본다. 토큰이 줄어들어서도 안 된다
- `available() -> float`: 지금 시각 기준 토큰 수 (토큰을 쓰지 않음)
