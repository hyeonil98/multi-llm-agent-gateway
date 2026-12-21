`lru_cache.py` 파일에 `LRUCache` 클래스를 구현하세요.

- `LRUCache(capacity: int)` : capacity 가 1 미만이면 `ValueError`
- `get(key)` : 있으면 값을 돌려주고 가장 최근에 쓴 것으로 표시. 없으면 `None`
- `put(key, value)` : 저장. 이미 있는 key 면 값을 바꾸고 최근으로 표시.
  저장 후 개수가 capacity 를 넘으면 가장 오래 안 쓴 항목을 제거
- `__len__()` : 현재 항목 수
- `get` 과 `put` 은 평균 O(1) 이어야 합니다. 표준 라이브러리만 사용하세요.
