# ADR-006: 제공사가 받지 않는 샘플링 파라미터는 설정으로 뺀다 (`drop_params`)

- 날짜: 2026-12-21
- 상태: 채택

## 맥락
코딩 에이전트 평가를 처음 돌리자 첫 호출에서 바로 멈췄다. 에이전트는 역할마다 `temperature` 를 보내는데
(개발 0.2, 검수 0.0, 문서 0.3), 실제 제공사가 거절했다 (2026-12-21 확인).

| 제공사 / 모델 | `temperature: 0.2` | `top_p: 0.5` |
|---|---|---|
| Claude Sonnet 5.5 | 400 `temperature is deprecated for this model` | 400 `top_p is deprecated for this model` |
| GPT-5.5 | 400 `Only the default (1) value is supported` | 400 `'top_p' is not supported with this model` |
| Gemini 3.8 Flash | 확인 못 함 (그날 503 반복) | 확인 못 함 |

Anthropic 문서도 최신 Claude 모델은 기본값이 아닌 샘플링 파라미터를 받지 않는다고 적고 있다.
400 은 폴백하지 않으므로([ADR-003](ADR-003-error-classification.md)) 별칭 전체가 실패한다.
OpenAI SDK 로 짠 클라이언트는 `temperature` 를 흔히 보내므로, 게이트웨이가 흡수해야 할 제공사 차이다.

## 선택지
1. **클라이언트(에이전트 설정)에서 `temperature` 를 뺀다** — 이 에이전트는 고쳐지지만, 게이트웨이를 쓰는 다른 클라이언트는 같은 400 을 만난다.
2. **어댑터 코드에서 항상 뺀다** — 샘플링 파라미터를 받는 예전 모델(Claude 4.6 이하 등)이나 vLLM 에서도 지워진다.
3. **400 을 받으면 파라미터를 빼고 자동 재시도** — 오류 문구를 해석해야 하고, 호출이 두 번 나가며, 동작이 숨는다.
4. **제공사 설정에 `drop_params` 를 두고, 적힌 필드만 그 제공사로 보낼 때 뺀다.**

## 결정
4번.

```yaml
providers:
  claude:
    type: anthropic
    drop_params: [temperature, top_p]
```

- 뺄 수 있는 필드는 `temperature`, `top_p` 로 제한한다 (`DroppableParam`). 오타나 다른 필드는 시작 시 설정 오류.
- 폴백 실행기가 후보를 호출하기 직전에 그 제공사의 `drop_params` 만 적용한 **사본**을 만든다.
  원래 요청은 바뀌지 않아서, 다음 후보(예: Gemini)는 클라이언트가 보낸 값을 그대로 받는다.
- 구현: `ProviderConfig.drop_params` (`config.py`) → `ProviderRuntime.prepare()` (`routing/fallback.py`)

## 결과 (측정으로 확인한 것)
- 같은 요청(`temperature: 0.2, top_p: 0.5`): Claude·GPT 모두 400 → 200 "pong"
- 에이전트 평가가 첫 호출에서 멈추지 않고 끝까지 실행됨 ([측정 기록](../measurements/2026-12-21_215229_agent-eval.md))
- 테스트: `tests/test_fallback.py` (그 제공사에만 적용, 다음 후보는 원래 값, 스트리밍), `tests/test_config.py` (허용 필드 검증)

## 한계
- 뺀 사실을 클라이언트에 알리지 않는다. 클라이언트는 `temperature` 가 적용됐다고 생각할 수 있다.
- 제공사 단위라서 같은 제공사 안에서 모델마다 다르면(예: 예전 Claude 모델은 받음) 나눌 수 없다. 필요하면 같은 키로 provider 를 둘로 나눈다.
- 새 모델이 다른 파라미터를 거절하기 시작하면 허용 필드 목록과 설정을 늘려야 한다.
