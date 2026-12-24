# 평가 과제

과제 하나에 폴더 하나. 과제를 넣는 기준은 [평가 절차, 3. 과제 기준](../../docs/eval-protocol.md#3-과제-기준).

```
NNN-이름/
  task.md          에이전트에게 주는 작업 설명. 숨은 테스트가 검사하는 동작은 모두 여기에 적는다
  meta.yaml        difficulty: easy | medium | hard,  kind: implement | bugfix
  tests/test_*.py  채점용 숨은 테스트. 에이전트는 이 파일을 보지 못한다
  reference/       참고 구현 (하위 폴더 가능). 숨은 테스트가 맞는지 확인하는 용도. 에이전트는 보지 못한다
  starter/         (선택) 기존 코드. 실행 전에 작업 폴더에 복사되어 에이전트가 본다. 숨은 테스트를 통과하면 안 된다
```

| 과제 | 난이도 | 종류 | 함정 |
|---|---|---|---|
| 001-lru-cache | easy | implement | - |
| 002-parse-duration | easy | implement | 단위 순서, 중복 단위 |
| 003-semver-compare | medium | implement | 프리릴리스 비교 규칙, 앞 0, BUILD 무시 |
| 004-fix-token-bucket | medium | bugfix | 상한 없음, `>` vs `>=`, 시계 역행, 입력 검증 |
| 005-calculator | hard | implement | 단항 연산자, 결과 타입, 잘못된 식 판별, `eval` 금지 |
| 006-wrap-text | hard | implement | 문단 구분, 긴 단어 자르기, 경계 길이 |
| 007-fix-checkout | hard | bugfix | `starter/` 패키지 4개 파일에 버그 7개 (사사오입, 수량 누적, 쿠폰 중복·순서, 세금 기준), 기존 테스트는 통과 |
| 008-cron-next | hard | implement | 일·요일 OR/AND 규칙, `N/S`, 0·7 일요일, 8년 안에 없음 |
| 009-ini-config | hard | implement | 이어지는 줄·주석, DEFAULT 상속 값을 상속받은 섹션 기준으로 보간, `$$` 한 번만, 오류 줄 번호 |
| 010-csv-parse | hard | implement | 따옴표 안 줄바꿈 그대로, 닫는 따옴표 뒤 글자, 오류 줄 번호(여는 따옴표·레코드 시작) |
| 011-business-hours | hard | implement | 점심 제외, 구간 끝에서 멈춤, 0초는 그대로, 공휴일 |
| 012-template-blocks | hard | implement | `starter/` 엔진에 if/for 추가, 태그만 있는 줄 제거, 가림·복원, 가장 안쪽 미닫힘 줄 |
| 013-regex-setops | hard | implement | 교집합·부정이 있는 정규식, `~`의 우선순위, 가장 긴 매치, 지수 시간 금지, 오류 위치 |
| 014-spreadsheet | hard | implement | 적힌 참조만으로 순환 판정, 첫 오류 규칙, 행 삽입·삭제 때 `$`·범위·글 안의 참조 |
| 015-loading-cache | hard | implement | 같은 키 읽기 공유, 마지막 하나까지 취소될 때만 취소, 읽는 중 무효화, 정리 기다리기 |
| 016-fix-txn-store | hard | bugfix | `starter/` 패키지에 버그 10여 개 (세이브포인트, 삭제 충돌, `None` 값, 사본, 오래된 버전 정리), 기존 테스트는 통과 |
| 017-recurrence | hard | implement | 서머타임의 없는 시각·두 번 있는 시각, 월요일 시작 격주, 자르는 순서 (`until` → `count` → 제외일) |
| 018-table-spans | hard | implement | 병합 셀 배치, 폭·높이 나누는 순서, 가로선 자리의 글, 교차점 글자, 한글 폭 |
| 019-multi-currency | hard | implement | `starter/` 원화 전용 쇼핑몰 29개 파일에 달러·엔화 추가. 흩어진 수십 곳을 빠짐없이 고치기, 캐시 키의 환율, 원화 전용 10원 단위 규칙, 옛 데이터 |

- 에이전트가 끝난 뒤 `tests/`만 작업 폴더의 `_eval_tests/`로 복사해 실행하고, 통과 여부를 기록한다.
- `tests/test_eval_tasks.py`가 커밋마다 참고 구현으로 숨은 테스트를 돌려, 과제 자체가 틀리지 않았는지 확인한다.
- 공개 문제나 직접 만든 문제만 쓴다 (회사 코드 금지).
