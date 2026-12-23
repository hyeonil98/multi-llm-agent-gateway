# ADR-003: 제공사 에러를 세 가지 속성으로 분류한다

- 날짜: 2026-12-17
- 상태: 채택. 2026-12-21에 404 분류를 바꿨고([ADR-004](ADR-004-model-not-found-fallback.md)), 2026-12-24에 결제 오류를 분리했다([ADR-007](ADR-007-billing-error-fallback.md)).

## 맥락
폴백, AIMD, 서킷 브레이커는 모두 "이 실패를 어떻게 다룰까"를 판단해야 한다. 그런데 에러 코드와 형식이 제공사마다 다르다.
예를 들어 Anthropic은 과부하를 529로 알리고, 스트리밍 중간에 난 에러는 `error` 이벤트로 보낸다.

## 결정
제공사 어댑터가 모든 실패를 `ProviderError`의 하위 클래스로 바꾸고, 클래스마다 속성 세 개를 붙인다.

| 클래스 | fallback_ok | overload | breaker_failure |
|---|:-:|:-:|:-:|
| RateLimited (429) | O | O | O |
| ProviderTimeout | O | O | O |
| ServerError (5xx, 503/529만 overload) | O | △ | O |
| AuthError (401/403) | O | X | X |
| ModelNotFound (404), [ADR-004](ADR-004-model-not-found-fallback.md) | O | X | X |
| BillingError (402, 크레딧 소진 메시지), [ADR-007](ADR-007-billing-error-fallback.md) | O | X | X |
| BadRequest (400/422) | X | X | X |

## 이유
판단하는 쪽이 제공사 이름이나 HTTP 코드를 몰라도 된다. 제공사를 추가할 때도 어댑터에서 분류만 해 주면 나머지는 그대로 돌아간다.

400을 폴백하지 않는 것은 요청 자체가 잘못됐기 때문이다. 다른 제공사로 보내도 결과가 같고 비용과 시간만 더 든다.

## 한계
어떤 제공사만 받지 않는 파라미터 때문에 400이 났다면 다른 제공사에서는 성공할 수도 있다. 지금은 이런 경우도 폴백하지 않는다.
실제로 OpenAI 최신 모델이 `max_tokens`를 거절한 적이 있는데, 폴백하지 않고 어댑터가 파라미터를 바꿔 보내도록 고쳤다. ([제공사별 주의 사항](../provider-notes.md#openai-gpt))

처음에는 404도 BadRequest로 봤다. 폐기된 모델 하나가 폴백 전체를 막는 일을 실제로 겪고 나서 2026-12-21에 [ADR-004](ADR-004-model-not-found-fallback.md)로 분리했다.
