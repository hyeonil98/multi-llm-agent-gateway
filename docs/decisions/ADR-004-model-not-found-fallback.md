# ADR-004: 404(모델 없음)는 다음 후보로 폴백한다

- 날짜: 2026-12-21
- 상태: 채택 ([ADR-003](ADR-003-error-classification.md) 의 404 분류를 바꿈)

## 맥락
[ADR-003](ADR-003-error-classification.md) 은 400/404/422 를 모두 `BadRequest` 로 묶어 폴백하지 않았다.
실제 제공사로 테스트하자 문제가 드러났다 ([측정 기록](../measurements/2026-12-21_real-provider-smoke.md)).

- OpenAI 는 `gpt-5` 를 폐기했고, Google 은 `gemini-2.5-pro` 를 신규 사용자에게 막았다. 둘 다 **404** 를 돌려준다.
- `review` (gpt-5 → gemini-2.5-pro), `docs` (gemini-2.5-pro → claude-haiku) 는 다음 후보가 멀쩡한데도 첫 후보의 404 에서 바로 실패했다.

404 는 "요청이 잘못됨"이 아니라 "**이 제공사에** 그 모델이 없음"이다. 같은 요청이 다른 제공사에서는 성공한다.

## 선택지
1. 그대로 둔다 — 모델 폐기가 곧바로 장애가 된다. 폴백 체인을 둔 의미가 없다.
2. 4xx 를 전부 폴백한다 — 잘못된 요청(400/422)을 모든 후보에 보내 비용과 시간만 쓴다.
3. **404 만 따로 분류해 폴백한다.**

## 결정
3번. `ModelNotFound` 클래스를 새로 둔다 (`src/gateway/providers/base.py`).

| 클래스 | fallback_ok | overload | breaker_failure | 모두 실패 시 응답 |
|---|:-:|:-:|:-:|---|
| ModelNotFound (404) | O | X | X | 404 invalid_request_error |
| BadRequest (400/422) | X | X | X | 400 invalid_request_error |

- 서킷 브레이커 실패로 세지 않는다: 제공사가 아픈 게 아니라 우리 설정 문제다. 세면 그 제공사의 다른 모델까지 막힌다.
- AIMD 를 줄이지 않는다: 과부하 신호가 아니다.
- 시도 기록 outcome 은 `model_not_found` — 로그와 `gateway_attempts_total` 에서 설정 문제를 바로 찾을 수 있다.

## 결과 (측정으로 확인한 것)
- 임시 별칭 `gpt-5 → gemini-2.5-pro → claude-haiku`: `model_not_found, model_not_found, success` 로 200 (일반 2.3초, 스트리밍 1.6초)
- 테스트: `tests/test_fallback.py` (일반·스트리밍 폴백, 모두 404 면 404 반환), `tests/test_providers_base.py` (분류)

## 한계
- 404 를 모델 없음 말고 다른 이유(잘못된 base_url 경로 등)로 내는 제공사도 있다. 그래도 그 제공사만의 문제라 폴백이 맞다.
- 폐기된 모델로 매 요청 한 번씩 헛걸음한다. 로그의 `model_not_found` 를 보고 설정을 고치는 것이 근본 해결이다.
