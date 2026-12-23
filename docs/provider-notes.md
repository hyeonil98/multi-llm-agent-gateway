# 제공사별 주의 사항

실제 제공사에 연결하면서 알게 된 동작 차이와 함정. 새로 알게 되면 날짜와 함께 추가한다.
설계 결정은 [docs/decisions/](decisions/), 측정 기록은 [docs/measurements/](measurements/) 에 있다.

## 공통
- **모델은 예고 후 사라진다.** 폐기된 모델은 404 를 돌려준다. 게이트웨이는 404 를 다음 후보로 넘기지만
  ([ADR-004](decisions/ADR-004-model-not-found-fallback.md)), 로그의 `model_not_found` 가 보이면 `config/gateway.yaml` 의 모델 이름을 고친다.
- **최신 모델은 샘플링 파라미터를 거절한다.** 2026-12-21 Claude Sonnet 5.5 와 GPT-5.5 모두 기본값이 아닌 `temperature`·`top_p` 에 400.
  제공사 설정의 `drop_params` 로 그 제공사에만 빼고 보낸다 ([ADR-006](decisions/ADR-006-drop-params.md)).
- **앞선 오류가 뒤의 오류를 가린다.** 크레딧 부족(429)이 풀리고 나서야 파라미터 오류(400)가 보였다.
  설정을 바꾸거나 결제를 고친 뒤에는 반드시 다시 호출해 본다.

## OpenAI (GPT)
- 2026-12-21: `gpt-5` 폐기 (404). `gpt-5.5` 로 교체.
- 2026-12-21: 최신 모델(gpt-5 계열 등)은 **`max_tokens` 를 400 으로 거절**하고 `max_completion_tokens` 만 받는다.
  `src/gateway/providers/gpt.py` 가 클라이언트가 어느 이름으로 보내든 `max_completion_tokens` 로 바꿔 보낸다.
  vLLM 등 다른 OpenAI 호환 서버는 `max_tokens` 를 그대로 보낸다.
- 2026-12-21: gpt-5.5 는 `temperature` 의 기본값(1) 외에는 400 ("Only the default (1) value is supported"), `top_p` 는 아예 400 ("not supported with this model"). `drop_params: [temperature, top_p]`.
- 크레딧이 없으면 **429** (`rate_limit_error`) 를 준다. 진짜 rate limit 과 같은 코드라 메시지 "You have no credits remaining" 으로 구분한다.
  2026-12-24 부터 `BillingError` 로 분류해 폴백하고 AIMD·서킷에는 반영하지 않는다 ([ADR-007](decisions/ADR-007-billing-error-fallback.md)).

## Google (Gemini)
- 2026-12-21: `gemini-2.5-pro` 는 신규 사용자에게 제공 중단 (404). API 가 `gemini-3.8-flash` 를 권한다.
- 2026-12-21: `gemini-3.8-flash` 가 과부하로 불안정. 성공해도 17~88초, 그 외 503 "high demand" 또는 무응답.
  `docs` 별칭은 Gemini 후보에 45초 타임아웃을 걸어 Claude 로 폴백한다 ([ADR-005](decisions/ADR-005-per-candidate-timeout.md)).
- 2026-12-24: 새 키로 짧은 요청 7번 모두 성공 (1.7~5.9초). 빨라진 원인은 모른다 ([재점검 기록](measurements/2026-12-24_gemini-recheck.md)).
- 생각(thinking) 토큰은 `usageMetadata.thoughtsTokenCount` 로 따로 오지만 출력 요금으로 청구된다. 어댑터가 completion 토큰에 더한다.
- 외부 이미지 URL 은 읽지 못한다. `data:` URL 만 지원.

## Anthropic (Claude)
- `max_tokens` 가 필수다. 요청에 없으면 `options.default_max_tokens` (기본 설정 4096) 를 쓴다.
- 결제 문제는 [공식 문서](https://platform.claude.com/docs/en/api/errors)에 **402** (`billing_error`) 로 나온다. 잔액이 없으면 메시지가 "Your credit balance is too low to access the Anthropic API" 다.
  이 메시지가 400 으로 와도 `BillingError` 로 보고 폴백한다 ([ADR-007](decisions/ADR-007-billing-error-fallback.md)). 실제 잔액 부족 응답은 아직 재현하지 않았다.
- 과부하는 529 로 알린다 (`ServerError(overload=True)`).
- 2026-12-21: claude-sonnet-5-5 는 기본값이 아닌 `temperature`·`top_p` 에 400 ("`temperature` is deprecated for this model"). Anthropic 문서 기준 최신 모델 공통. `drop_params: [temperature, top_p]`.
- 2026-12-21 점검: `claude-sonnet-5-5`, `claude-haiku-5-5` 정상 (약 0.6~2초).

## 가격
2026-12-24 공식 가격표에서 확인했다. 1M 토큰당 USD, 표준 등급. `config/gateway.yaml` 의 `pricing` 에 넣는다.

| 모델 | 입력 | 출력 | 주의 |
|---|---|---|---|
| [claude-sonnet-5-5](https://platform.claude.com/docs/en/about-claude/pricing) | 2.00 | 10.00 | |
| [claude-haiku-5-5](https://platform.claude.com/docs/en/about-claude/pricing) | 0.10 | 0.50 | 프롬프트 100K 토큰 초과는 5배 |
| [gpt-5.5](https://developers.openai.com/api/docs/pricing) | 5.00 | 30.00 | 프롬프트 272K 토큰 초과는 입력 2배, 출력 1.5배 |
| [gemini-3.8-flash](https://ai.google.dev/gemini-api/docs/pricing) | 0.75 | 3.75 | **2027-01-01 부터 1.50 / 7.50** |

게이트웨이의 비용은 추정치다. 실제 청구액과 다를 수 있는 경우:
- 긴 프롬프트의 할증을 계산하지 않아 실제보다 적게 나온다.
- 캐시된 입력도 일반 입력 가격으로 계산해 실제보다 많이 나온다.
- 가격은 자동으로 갱신되지 않는다. 가격이 바뀌면 설정을 직접 고친다.

확인: 2026-12-24 세 제공사를 한 번씩 호출해 `x-gateway-cost-usd` 가 토큰 수 × 가격과 일치함을 봤다.

## 관련
- [측정 기록 2026-12-21 실제 제공사 연결 점검](measurements/2026-12-21_real-provider-smoke.md)
- [ADR-003 에러 분류](decisions/ADR-003-error-classification.md)
