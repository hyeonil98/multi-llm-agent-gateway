# 2026-12-21 실제 제공사 연결 점검

먼저 가짜 제공사로 전체를 점검한 다음, 실제 제공사(Claude, GPT, Gemini)에 짧은 요청을 보내 연결과 폴백, 스트리밍을 확인했다.
문제를 고친 뒤에는 같은 요청을 다시 보냈다.

## 조건
- 설정: `config/gateway.yaml` (실제 제공사), `config/gateway.fake.yaml` (가짜 제공사)
- 요청: `{"messages":[{"role":"user","content":"Reply with exactly: pong"}], "max_tokens": 100~200}`, 별칭마다 1~3회
- 폴백 확인용 별칭은 임시 설정 파일에만 추가 (저장소에는 넣지 않음)

```bash
# 실제 제공사
uv run uvicorn gateway.main:create_app --factory --env-file .env --port 8766
curl -s localhost:8766/v1/chat/completions -H 'content-type: application/json' \
  -d '{"model":"claude-test","max_tokens":200,"messages":[{"role":"user","content":"Reply with exactly: pong"}]}'
# 부하 테스트 (가짜 제공사)
python scripts/loadtest.py
```

## 1. 가짜 제공사 점검
- lint 통과, 테스트 96개 통과
- 엔드포인트: `/healthz`, `/readyz`, `/v1/models`, 채팅(별칭 4개), 스트리밍, 없는 모델(404), 필수 필드 누락(400), `/metrics` 모두 정상
- 동시 요청 40개: 모두 200, AIMD 한도 4 → 6.2

| 모드 | 성공률 | P50 ms | P95 ms | 처리량 req/s | 폴백 성공 |
|---|---|---|---|---|---|
| fixed | 3.2% | 189 | 235 | 32.8 | 0 |
| aimd | 97.0% | 218 | 6197 | 31.6 | 0 |
| full | 100.0% | 533 | 693 | 69.3 | 342 |

(동시 32, 모드별 600건, primary 용량 8 / 지연 200ms, backup 지연 400ms, seed 42)

## 2. 처음 실제 호출 — 발견한 문제

| 별칭 | 모델 | 결과 | 원인 |
|---|---|---|---|
| claude-test, default, dev | claude-sonnet-5-5 | 200, 약 1초 | — |
| gpt-test | gpt-5 | 400 (원래 404) | 모델 폐기 |
| gpt55-test | gpt-5.5 | 429 | 계정 크레딧 없음 |
| gemini-test | gemini-2.5-pro | 400 (원래 404) | 신규 사용자에게 제공 중단 |
| gemini38-test | gemini-3.8-flash | 504 (180초) | Gemini 과부하 (아래) |
| review, docs | gpt-5 / gemini-2.5-pro 우선 | 400 | 404에서 폴백하지 않음 → [ADR-004](../decisions/ADR-004-model-not-found-fallback.md) |

### Gemini 3.8 Flash 무응답 원인 확인
같은 요청 본문을 게이트웨이 밖에서 직접 보냈다.

| 방법 | 결과 |
|---|---|
| curl (HTTP/2) | 200 "pong", **17.5초** (생각 토큰 82개) |
| 게이트웨이 어댑터 단독 (timeout 90초) | 2회 모두 ReadTimeout |
| httpx 직접 | **503** "This model is currently experiencing high demand" (3.4초) |
| curl (HTTP/1.1) | 60초 무응답 |

요청 본문이 curl과 똑같으니 게이트웨이가 아니라 Gemini 쪽 과부하로 봤다. 대응은 [ADR-005](../decisions/ADR-005-per-candidate-timeout.md)에 적었다.

## 3. 수정 후 다시 확인

| 확인 내용 | 결과 | 시도 기록 |
|---|---|---|
| 404 폴백 (gpt-5 → gemini-2.5-pro → claude-haiku) | 200, 2.3초 (스트리밍 1.6초) | `model_not_found, model_not_found, success` |
| 후보 타임아웃 (Gemini 3초 → Claude) | 200, 4.2초 (스트리밍 3.6초) | `timeout, success` |
| docs (Gemini 45초 → claude-haiku) ×3 | 200 ×3: 45.9초, 6.4초, 45.9초 | `timeout`/`server_error`, `success` |
| gemini-test (gemini-3.8-flash) | 200, **88초** | `success` |
| Gemini 연속 실패 5회 후 gemini-test | 503 즉시 (0.004초) | `circuit_open` (서킷 OPEN이 의도대로 동작) |
| claude-test, dev | 200, 0.6초 | `success` |

### GPT (크레딧 충전 후)
처음에는 400: `'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead.`
크레딧 부족(429)에 가려 보이지 않던 어댑터 버그였다. GPT 어댑터가 `max_completion_tokens`로 바꿔 보내도록 고쳤다.
([제공사별 주의 사항](../provider-notes.md#openai-gpt)).

| 별칭 | 결과 |
|---|---|
| gpt-test (max_tokens 지정) | 200, 1.9초 |
| gpt-test (상한 없음) | 200, 1.6초 |
| review (GPT 우선) | 200, 1.7초, 폴백 없음 |
| gpt-test 스트리밍 | 정상 |

## 해석
Claude와 GPT는 연결, 일반 호출, 스트리밍이 모두 정상이었다.

Gemini 3.8 Flash는 이날 내내 불안정했다. 성공해도 17~88초가 걸렸고, 나머지는 503이거나 응답이 없었다. 후보별 타임아웃과 서킷이 있어서 그나마 사용자가 기다리는 시간을 줄일 수 있었다.

모델 폐기와 파라미터 이름 변경은 실제 제공사에 붙여 봐야만 드러나는 문제였다. 가짜 제공사 테스트로는 잡을 수 없으니 실제 연결을 정기적으로 점검할 필요가 있다.

문제를 고치면서 테스트는 96개에서 110개로 늘었다.
