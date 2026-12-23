`loading_cache.py` 파일에 asyncio 용 로딩 캐시를 구현하세요. 표준 라이브러리만 사용하세요. Python 3.11 이상, 이벤트 루프 하나에서만 쓴다고 봐도 됩니다.

```python
class LoadingCache:
    def __init__(self, loader, *, ttl: float, max_size: int, clock=time.monotonic): ...
    async def get(self, key): ...
    def peek(self, key, default=None): ...
    def invalidate(self, key) -> None: ...
    async def close(self) -> None: ...
```
예외 두 개도 만든다: `LoadCancelled(RuntimeError)`, `CacheClosed(RuntimeError)`

- `loader(key)` 는 코루틴을 돌려주는 함수. `ttl <= 0` 이거나 `max_size < 1` 이면 `ValueError`
- 시간은 반드시 `clock()` 으로만 잰다

## `get`
1. 유효한 값이 있으면 돌려준다. `None` 도 정상 값이라 캐시한다
2. 없으면 `loader` 로 읽는다. 같은 키를 읽는 중이면 새로 부르지 않고 **그 결과를 함께 기다린다**
3. 값은 읽기가 **끝난** 시각부터 `ttl` 동안 유효하다. 정확히 `ttl` 이 지나면 만료다
4. `loader` 가 예외를 내면 (호출하자마자 내는 경우 포함) 함께 기다리던 모두가 그 예외를 받는다. 예외는 캐시하지 않아 다음 `get` 은 다시 읽는다

## 취소
1. 기다리던 `get` 하나가 취소되면 그 호출만 `CancelledError` 를 받는다. 기다리는 쪽이 **하나라도 남아 있으면** 읽기는 계속된다. 읽기를 시작한 `get` 이 취소돼도 마찬가지다
2. **마지막** 하나까지 취소되면 읽기도 취소한다. 이 마지막 `get` 은 `loader` 의 정리(`finally` 등)가 **끝난 뒤에** `CancelledError` 로 끝난다
   - 정리하는 동안 같은 키로 들어온 `get` 은 취소된 읽기에 합류하지 않고 곧바로 새로 읽는다. 이전 읽기의 정리가 끝나도 새 읽기에 영향을 주면 안 된다
   - 취소된 `loader` 가 `CancelledError` 를 삼키고 값을 돌려주거나 다른 예외를 내도 그 결과는 버린다. 마지막 `get` 은 그래도 `CancelledError`
3. 아무도 취소하지 않았는데 `loader` 가 스스로 `CancelledError` 를 내면, 기다리던 모두가 `LoadCancelled` 를 받는다 (`CancelledError` 가 아니다). 캐시하지 않는다

## `invalidate`
- 저장된 값을 지운다. 없는 키면 아무 일도 없다
- 그 키를 읽는 중이면: 이미 기다리던 `get` 들은 그 결과를 그대로 받지만, **그 결과는 캐시하지 않는다.** `invalidate` 뒤의 `get` 은 새로 읽는다. 옛 읽기가 새 읽기보다 늦게 끝나도 새 값을 덮어쓰지 않는다
- 옛 읽기에도 취소 규칙이 그대로 적용된다 (옛 읽기를 기다리던 쪽만 센다)

## 크기 제한
- 저장된 값은 `max_size` 개까지. 읽는 중인 키는 세지 않는다
- 새 값을 저장해 개수를 넘으면 **만료된 값부터 모두** 지우고, 그래도 넘으면 가장 오래전에 쓴 것부터 지운다
- "쓴 것"은 저장하거나 `get` 이 저장된 값을 돌려준 때다. `peek` 은 해당하지 않는다

## `peek`
- 유효한 값이 있으면 그 값, 없거나 만료됐으면 `default`. 읽지 않고, 사용 순서도 바꾸지 않는다

## `close`
- 읽는 중인 것을 (`invalidate` 된 옛 읽기까지) 모두 취소하고 정리가 끝날 때까지 기다린 뒤 돌아온다. 저장된 값도 지운다
- 기다리던 `get` 들은 `CacheClosed` 를 받는다. 닫은 뒤의 `get` 도 `CacheClosed`, `peek` 은 `default`, 두 번째 `close` 는 아무 일도 하지 않는다
