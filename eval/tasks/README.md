# 평가 과제

과제 하나에 폴더 하나. 과제를 넣는 기준은 [평가 절차 — 3. 과제 기준](../../docs/eval-protocol.md#3-과제-기준).

```
NNN-이름/
  task.md          에이전트에게 주는 작업 설명. 숨은 테스트가 검사하는 동작은 모두 여기에 적는다
  meta.yaml        difficulty: easy | medium | hard,  kind: implement | bugfix
  tests/test_*.py  채점용 숨은 테스트. 에이전트는 이 파일을 보지 못한다
  reference/*.py   참고 구현. 숨은 테스트가 맞는지 확인하는 용도. 에이전트는 보지 못한다
```

| 과제 | 난이도 | 종류 | 함정 |
|---|---|---|---|
| 001-lru-cache | easy | implement | - |
| 002-parse-duration | easy | implement | 단위 순서, 중복 단위 |
| 003-semver-compare | medium | implement | 프리릴리스 비교 규칙, 앞 0, BUILD 무시 |
| 004-fix-token-bucket | medium | bugfix | 상한 없음, `>` vs `>=`, 시계 역행, 입력 검증 |
| 005-calculator | hard | implement | 단항 연산자, 결과 타입, 잘못된 식 판별, `eval` 금지 |
| 006-wrap-text | hard | implement | 문단 구분, 긴 단어 자르기, 경계 길이 |

- 에이전트가 끝난 뒤 `tests/` 만 작업 폴더의 `_eval_tests/` 로 복사해 실행하고, 통과 여부를 기록한다.
- `tests/test_eval_tasks.py` 가 커밋마다 참고 구현으로 숨은 테스트를 돌려, 과제 자체가 틀리지 않았는지 확인한다.
- 공개 문제나 직접 만든 문제만 쓴다 (회사 코드 금지).
