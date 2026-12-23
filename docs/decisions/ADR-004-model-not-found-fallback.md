# ADR-004: 404(모델 없음)는 다음 후보로 폴백한다

- 날짜: 2026-12-21
- 상태: 채택. [ADR-003](ADR-003-error-classification.md)의 404 분류를 바꾼다.

## 맥락
[ADR-003](ADR-003-error-classification.md)에서는 400, 404, 422를 모두 `BadRequest`로 묶고 폴백하지 않기로 했다.
그런데 실제 제공사에 붙여 보니 문제가 있었다. ([측정 기록](../measurements/2026-12-21_real-provider-smoke.md))

- OpenAI는 `gpt-5`를 폐기했고 Google은 신규 사용자에게 `gemini-2.5-pro`를 막았다. 둘 다 404를 돌려준다.
- `review`(gpt-5 → gemini-2.5-pro)와 `docs`(gemini-2.5-pro → claude-haiku)는 다음 후보가 있는데도 첫 후보의 404에서 바로 실패했다.

404는 요청이 잘못됐다는 뜻이 아니라 **이 제공사에** 그 모델이 없다는 뜻이다. 같은 요청이 다른 제공사에서는 성공한다.

## 선택지
1. 그대로 둔다. 모델이 폐기되면 곧바로 장애가 되니 폴백을 둔 의미가 없다.
2. 4xx를 전부 폴백한다. 잘못된 요청(400/422)까지 모든 후보에 보내느라 비용과 시간을 버린다.
3. 404만 따로 분류해 폴백한다.

## 결정
3번. `src/gateway/providers/base.py`에 `ModelNotFound` 클래스를 새로 만든다.

| 클래스 | fallback_ok | overload | breaker_failure | 모두 실패 시 응답 |
|---|:-:|:-:|:-:|---|
| ModelNotFound (404) | O | X | X | 404 invalid_request_error |
| BadRequest (400/422) | X | X | X | 400 invalid_request_error |

제공사가 아픈 게 아니라 우리 설정이 낡은 것이므로 서킷 실패로 세지 않는다. 세면 그 제공사의 멀쩡한 모델까지 막힌다. 과부하 신호도 아니라서 AIMD 한도도 그대로 둔다.

시도 기록에는 `model_not_found`로 남긴다. 로그나 `gateway_attempts_total`에서 고쳐야 할 설정을 바로 찾을 수 있다.

## 결과 (측정으로 확인한 것)
- 임시 별칭 `gpt-5 → gemini-2.5-pro → claude-haiku`로 호출하니 `model_not_found, model_not_found, success`를 거쳐 200이 왔다. 일반 호출은 2.3초, 스트리밍은 1.6초 걸렸다.
- `tests/test_fallback.py`에서 일반·스트리밍 폴백과 모두 404일 때의 응답을, `tests/test_providers_base.py`에서 분류를 확인한다.

## 한계
- 잘못된 base_url처럼 다른 이유로 404를 내는 제공사도 있다. 이 경우도 그 제공사만의 문제라서 폴백하는 편이 맞다고 봤다.
- 설정을 고칠 때까지는 요청마다 한 번씩 헛걸음한다. `model_not_found`가 보이면 모델 이름을 바꾸는 것이 근본적인 해결이다.
