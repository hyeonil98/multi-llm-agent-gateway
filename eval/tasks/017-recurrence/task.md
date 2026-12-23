`recur.py` 파일에 반복 일정 계산을 구현하세요. 표준 라이브러리만 사용하세요 (`zoneinfo` 는 쓰지 않는다).

## `Zone(offset: int, transitions=())`
시간대 하나. `offset` 은 처음의 UTC 오프셋(분), `transitions` 는 `(바뀌는 순간의 UTC datetime, 그때부터의 오프셋(분))` 목록이고 시각 순서로 들어온다.

- `Zone.to_utc(local: datetime) -> datetime`: 현지 시각을 UTC로 (`UTC = 현지 - 오프셋`). 입력과 결과 모두 시간대 정보가 없는 datetime
  - 시계를 앞으로 돌려 **존재하지 않는** 현지 시각은 바뀌기 **직전의 오프셋**으로 계산한다
  - 시계를 뒤로 돌려 **두 번 나타나는** 현지 시각은 **먼저** 오는 순간을 쓴다
  - 전환끼리는 며칠 이상 떨어져 있다고 봐도 된다

## `expand(start, freq, zone, *, interval=1, by_month_day=(), by_weekday=(), by_set_pos=(), count=None, until=None, exdates=()) -> list[datetime]`
일정이 열리는 순간들을 UTC로, 이른 순서대로 돌려준다. `start` 는 현지 시각이고, 모든 일정은 `start` 와 같은 현지 시·분·초에 열린다.

**1. 기간**: `freq` 는 `"DAILY"`, `"WEEKLY"`, `"MONTHLY"`. `start` 가 속한 날·주·달을 0번째로 하고 `interval` 의 배수 번째 기간만 본다. 한 주는 **월요일**에 시작한다.

**2. 기간 안의 후보 날짜**
- `by_month_day`: 날짜 목록. 음수는 달의 끝에서 센다 (`-1` 은 말일). 그 달에 없는 날짜는 건너뛴다 (다른 날로 옮기지 않는다)
- `by_weekday`: 요일 목록. 월 0 ~ 일 6. `MONTHLY` 에서는 `(n, 요일)` 도 섞어 쓸 수 있다: 그 달의 n번째 요일, 음수는 끝에서 n번째. 없으면 건너뛴다
- 여러 값은 하나라도 맞으면 된다. `by_month_day` 와 `by_weekday` 를 함께 쓰면 **둘 다** 맞아야 한다
- 둘 다 없으면 `WEEKLY` 는 `start` 의 요일, `MONTHLY` 는 `start` 의 날짜(그 달에 없으면 건너뜀), `DAILY` 는 그날

**3. `by_set_pos`**: 후보 날짜를 순서대로 놓고 그중 몇 번째만 고른다 (1부터, 음수는 끝에서, 없으면 건너뜀. 여러 값이 같은 날을 가리켜도 한 번만). `start` 보다 이른 후보도 **센 다음에** 뺀다

**4. 자르기** (이 순서대로)
1. `start` 보다 이른 것(현지 시각 기준)을 뺀다. `start` 자신도 규칙에 맞을 때만 들어간다
2. `until`(UTC, 그 순간 포함)보다 늦은 것을 뺀다
3. 앞에서부터 `count` 개만 남긴다
4. `exdates`(현지 시각 목록)와 **현지 시각이 정확히 같은** 것을 뺀다. `count` 에는 이미 세었으므로 결과가 `count` 보다 적을 수 있다. 존재하지 않는 시각도 바꾸기 전의 현지 시각으로 비교한다
- 현지 연도가 `start.year + 50` 이상인 날짜는 보지 않는다 (규칙에 맞는 날이 없어도 끝나야 한다)

**오류**: 아래는 모두 `ValueError`
- 모르는 `freq`, 1보다 작은 `interval`, 0보다 작은 `count`
- `count` 와 `until` 이 둘 다 `None`
- `by_month_day` 가 -31~31 밖이거나 0, 요일이 0~6 밖, `(n, 요일)` 의 n이 -5~5 밖이거나 0, `by_set_pos` 에 0
- `WEEKLY` 에 `by_month_day`, `MONTHLY` 가 아닌데 `(n, 요일)`, `DAILY` 에 `by_set_pos`
- `by_month_day` 와 `by_weekday` 없이 `by_set_pos`

예: 매달 마지막 평일 `expand(datetime(2026, 1, 1, 9), "MONTHLY", Zone(540), by_weekday=(0, 1, 2, 3, 4), by_set_pos=(-1,), count=2)`
→ `[datetime(2026, 1, 30, 0, 0), datetime(2026, 2, 27, 0, 0)]`
