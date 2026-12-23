# ADR-003: 제공사 에러를 세 가지 속성으로 분류한다

- 날짜: 2026-12-17
- 상태: 채택 (2026-12-21 404 분류 변경 → [ADR-004](ADR-004-model-not-found-fallback.md), 2026-12-24 결제 오류 분리 → [ADR-007](ADR-007-billing-error-fallback.md))

## 맥락
폴백, AIMD, 서킷 브레이커가 모두 "이 실패를 어떻게 다룰지" 판단해야 한다. 제공사마다 에러 코드와 형식이 다르다
(예: Anthropic 은 과부하를 529 로, 스트림 중간 에러를 `error` 이벤트로 알린다).

## 결정
provider 가 모든 실패를 `ProviderError` 하위 클래스로 바꾸고, 각 클래스에 세 속성을 붙인다.

| 클래스 | fallback_ok | overload | breaker_failure |
|---|:-:|:-:|:-:|
| RateLimited (429) | O | O | O |
| ProviderTimeout | O | O | O |
| ServerError (5xx, 503/529 는 overload) | O | △ | O |
| AuthError (401/403) | O | X | X |
| ModelNotFound (404) — [ADR-004](ADR-004-model-not-found-fallback.md) | O | X | X |
| BillingError (402, 크레딧 소진 메시지) — [ADR-007](ADR-007-billing-error-fallback.md) | O | X | X |
| BadRequest (400/422) | X | X | X |

## 이유
판단하는 쪽이 제공사 이름이나 HTTP 코드를 몰라도 된다. 제공사를 추가할 때 어댑터에서 분류만 하면 나머지는 그대로 동작한다.
400 을 폴백하지 않는 이유는 요청 자체가 잘못되어 다른 제공사도 같은 결과를 내기 때문이다 (비용과 시간만 더 든다).

## 한계
특정 제공사만 지원하지 않는 파라미터 때문에 나는 400 은 다른 제공사에서는 성공할 수 있다. 지금은 폴백하지 않는다.
(실제 사례: OpenAI 최신 모델의 `max_tokens` 거절. 폴백 대신 어댑터에서 파라미터를 바꿔 해결 — [제공사별 주의 사항](../provider-notes.md#openai-gpt))

처음에는 404 도 여기에 넣었으나, 폐기된 모델이 폴백 체인 전체를 막는 문제가 실제로 나와 2026-12-21 [ADR-004](ADR-004-model-not-found-fallback.md) 로 분리했다.
