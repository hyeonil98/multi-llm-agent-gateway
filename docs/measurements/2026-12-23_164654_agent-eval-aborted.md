# 에이전트 평가 2026-12-23_164654 (중단)

- **사용자 요청으로 중단**. 실행 단위 12개(과제 6개 × 반복 2회) 중 4번째 도중에 멈췄다
- `--save` 는 끝까지 가야 파일을 쓰므로 자동 저장본은 없다. 아래 표는 실행 로그와 실행 기록(`traces/eval_2026-12-23_164654/`)에서 옮겼다
- 명령: `uv run python eval/run_eval.py --tasks 007-fix-checkout,008-cron-next,009-ini-config,010-csv-parse,011-business-hours,012-template-blocks --repeat 2 --no-docs --save`
- 조건: [평가 절차](../eval-protocol.md)의 2026-12-23 변경을 처음 적용했다. 1회차 공유, 새 과제 007~012, 문서 단계 끔
- 별칭: roles 는 `dev`(Claude Sonnet 5.5), `review`(GPT-5.5). single 은 모두 `dev`. 최대 검수 횟수 3
- 실행 직전 별칭 점검: dev·review 정상. docs 는 Gemini `server_error` 뒤 Claude Haiku 로 폴백 (이번 실행에서는 docs 를 쓰지 않음)

## 판정: 없음 (중단)

과제 6개 중 2개만 돌았다. 판정 규칙의 최소 과제 수(6개)를 채우지 못하므로 결론을 내지 않는다.

## 실행별 (끝난 것만)

| 과제 | 반복 | 1회차 숨은 테스트 | 모드 | 최종 숨은 테스트 | 검수 통과 | 검수 횟수 | 지적 수 | 지적 분류 | 토큰 | 시간 s |
|---|---|---|---|---|---|---|---|---|---|---|
| 007-fix-checkout | 1 | O | roles | O | O | 1 | 0 | - | 24,705 | 94 |
| 007-fix-checkout | 1 | O | single | O | O | 1 | 1 | bug:1 | 28,119 | 67 |
| 007-fix-checkout | 2 | O | roles | O | O | 3 | 3 | bug:3 | 76,372 | 242 |
| 007-fix-checkout | 2 | O | single | O | O | 1 | 4 | bug:2 test:1 other:1 | 27,693 | 58 |
| 008-cron-next | 1 | **X** | roles | O | O | 3 | 3 | bug:3 | 59,643 | 195 |
| 008-cron-next | 1 | **X** | single | O | O | 2 | 5 | bug:2 test:3 | 49,691 | 130 |
| 008-cron-next | 2 | O | roles | O | O | 2 | 1 | bug:1 | 49,310 | 216 |
| 008-cron-next | 2 | O | single | - | - | - | - | - | - | (중단) |

토큰·시간에는 공유 1회차 몫(8~13k 토큰, 37~46초)이 들어 있다.

## 해석

- **1회차 통과 3/4.** 새 hard 과제에서도 Claude Sonnet 5.5 가 검수 없이 대부분 맞혔다. 007(4개 파일, 버그 7개)도 두 번 모두 1회차에 통과
- **검수가 결과를 바꾼 경우는 008 1회차 하나**이고, 두 모드 모두 살렸다 (roles 검수 3회, single 2회). 지금까지 통과율 차이 없음
- **roles 는 같은 출발점에서 더 오래, 더 많이 돌았다.** 007 2회차는 1회차가 이미 숨은 테스트를 통과했는데도
  GPT 검수자가 2번 "fix" 를 내서 토큰 76k (single 28k), 시간 242초 (single 58초). 결과는 같았다
- **검수 응답이 `max_tokens` 에서 잘리는 일이 있었다** (`finish_reason: length`).
  - roles 의 GPT-5.5 검수 9번 중 2번. 둘 다 JSON 이 깨져 `review_retry` 로 다시 호출 (호출·토큰 추가)
  - single 의 Sonnet 검수 5번 중 1번, Sonnet 수정 2번 중 1번도 잘림
  - 검수 `max_tokens` 는 4096 (`config/agent.yaml`). GPT-5.5 는 추론 토큰도 이 한도에 들어가는 것으로 보인다
    ([제공사별 주의 사항](../provider-notes.md#openai-gpt): `max_completion_tokens`)
  - 잘림 → 재시도가 roles 쪽 토큰·시간을 늘린 원인 중 하나. 다음 실행 전에 한도를 올릴지 정해야 한다
- **소요 시간**: 실행 단위 하나에 4~5분. 전체 12개면 50분 안팎

## 다음
1. 다시 실행하기 전에 검수·개발 `max_tokens` 잘림 대응을 정한다 (한도 상향 등). 실행 조건이 바뀌므로 [변경 이력](../eval-protocol.md#변경-이력)에 먼저 적는다
2. 과제 007~012 전체를 `--repeat 2` 로 다시 돌린다 (이번 결과는 이어 붙이지 않는다. 일부만 돈 실행이라 조건이 같아도 섞지 않음)
3. 1회차 통과율이 계속 높으면 (이번 3/4) 다시 천장에 가까워질 수 있다. 그때는 과제를 더 어렵게 하거나, 판정 대상을 1회차 실패 건으로 좁히는 방식을 검토한다 (절차 변경)
