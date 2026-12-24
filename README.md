# multi-llm-agent-gateway

[![CI](https://github.com/hyeonil98/multi-llm-agent-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/hyeonil98/multi-llm-agent-gateway/actions/workflows/ci.yml)

Claude, GPT, Gemini, 로컬 vLLM을 OpenAI 호환 API 하나로 쓰는 게이트웨이입니다.
한 곳이 막히면 다음 모델로 넘기고, 요청마다 지연·토큰·비용을 남깁니다.

[빠른 시작](#빠른-시작) · [동작 방식](#동작-방식) · [측정 결과](#측정-결과) · [코딩 에이전트](#코딩-에이전트) · [문서](#문서)

- 429, 5xx, 타임아웃, 크레딧 소진이면 다음 모델로 자동 폴백
- 제공사마다 동시 요청 한도를 스스로 조절하고(AIMD), 계속 실패하는 곳은 서킷 브레이커로 차단
- 일반 호출, 스트리밍, 도구 호출을 OpenAI SDK 그대로 사용
- 모델과 폴백 순서는 YAML 별칭으로 관리해서 코드를 고치지 않고 교체
- Prometheus 지표와 Grafana 대시보드, 요청별 비용 헤더

용량이 8인 가짜 제공사에 32개씩 동시에 보낸 부하 테스트에서 성공률이 3.2%에서 100%로 올랐습니다. ([조건과 결과](#측정-결과))

![Grafana 대시보드](docs/images/grafana-dashboard.png)

## 왜 만들었나

회사에서 Claude와 GPT를 함께 쓰다가 크레딧이 떨어져 작업이 막힌 적이 있습니다. 쓸 수 있는 모델이 하나 더 있었는데도, 사람이 직접 바꿔 줄 때까지 멈춰 있었습니다.

처음에는 실패하면 다음 모델을 부르면 되는 일로 보였습니다. 만들어 보니 어려운 건 호출이 아니라 **이 실패가 무슨 뜻인지 가려내는 것**이었습니다.

- 429는 보통 잠시 덜 보내라는 뜻입니다. 그런데 OpenAI는 크레딧이 떨어졌을 때도 429를 보냈습니다. 하나는 기다리면 풀리고 하나는 충전해야 풀리는데, 상태 코드만 봐서는 구분할 수 없습니다.
- 잘못된 요청까지 다음 모델로 넘기면 같은 실패를 제공사 수만큼 반복합니다.
- 느려진 제공사에 요청을 계속 보내면 대기가 쌓여 멀쩡한 요청까지 느려집니다. 그렇다고 동시 요청 수를 고정하자니, 제공사가 얼마나 받아 줄지 미리 알 수 없습니다.

첫 버전은 바로 그 크레딧 소진에서 틀렸습니다. 429로 오면 넘어갔지만 400이나 402로 오면 "잘못된 요청"으로 보고 멈췄습니다. 이 프로젝트를 시작하게 한 상황을 정작 절반만 막고 있었던 셈입니다. 지금은 크레딧 소진을 따로 분류해 다음 제공사로 넘기고, 제공사가 바쁜 것은 아니므로 동시성 한도는 줄이지 않습니다. ([ADR-007](docs/decisions/ADR-007-billing-error-fallback.md))

LiteLLM 같은 도구가 이미 있다는 건 알고 있었습니다. 그래도 이런 판단 기준을 직접 세우고, 맞는지 측정해 보고 싶어서 만들었습니다.

## 빠른 시작

가짜 제공사가 들어 있어 API 키 없이 띄울 수 있습니다. Python 3.11 이상과 [uv](https://docs.astral.sh/uv/)가 필요합니다.

```bash
uv sync --extra dev
GATEWAY_CONFIG=config/gateway.fake.yaml uv run uvicorn gateway.main:create_app --factory --port 8000
# PowerShell: $env:GATEWAY_CONFIG="config/gateway.fake.yaml"; uv run uvicorn gateway.main:create_app --factory --port 8000
```

OpenAI SDK에서는 `base_url`만 바꾸면 됩니다.

```python
from openai import OpenAI

client = OpenAI(base_url="http://localhost:8000/v1", api_key="none")
resp = client.chat.completions.with_raw_response.create(
    model="default",  # 모델 이름 대신 별칭
    messages=[{"role": "user", "content": "안녕"}],
)
print(resp.parse().choices[0].message.content)   # primary says hello
print(resp.headers["x-gateway-attempts"])        # primary/fake-large:success
```

스트리밍과 폴백 예제는 [examples/](examples/)에 있습니다.

## 별칭과 폴백 설정

클라이언트는 모델 이름 대신 별칭을 부릅니다. 어떤 모델을 어떤 순서로 쓸지는 `config/gateway.yaml`에 적습니다.

```yaml
models:
  default:
    primary: { provider: claude, model: claude-sonnet-5-5 }
    fallbacks:
      - { provider: gpt, model: gpt-5.5 }
  docs:
    primary: { provider: gemini, model: gemini-3.8-flash, timeout_seconds: 45 }  # 45초 안에 답이 없으면 다음으로
    fallbacks:
      - { provider: claude, model: claude-haiku-5-5 }
```

제공사 키, 가격표, 동시성 한도까지 담은 전체 예시는 [config/gateway.example.yaml](config/gateway.example.yaml)에 있습니다.

## 동작 방식

```mermaid
flowchart LR
    C[클라이언트] --> R[별칭 → 후보 목록]
    R --> F[폴백]
    F --> CB[서킷 브레이커]
    CB --> L[AIMD 동시성 제어]
    L --> P[Claude / GPT / Gemini / vLLM]
```

별칭마다 후보 모델을 순서대로 적어 두고, 앞에서 실패하면 다음 후보로 넘어갑니다. 요청 자체가 잘못된 400은 어디로 보내도 같으니 바로 돌려줍니다.

동시 요청 한도는 고정하지 않습니다. 성공하면 조금씩 올리고, 429나 타임아웃이 나면 절반으로 줄입니다(AIMD). 계속 실패하는 제공사는 서킷 브레이커로 잠시 뺍니다.

스트리밍은 첫 청크가 나가기 전까지만 폴백합니다. 글자가 이미 나간 뒤에 모델을 바꾸면 앞뒤가 다른 답이 섞이기 때문입니다.

## 측정 결과

실제 API로는 같은 장애를 되풀이할 수 없어서 가짜 제공사로 쟀습니다. 동시에 8개만 받는 제공사에 32개씩, 방식마다 600건을 보냈습니다. 마지막 방식에서는 두 배 느리지만 제한이 없는 예비 제공사가 넘친 요청을 받습니다.

| | 성공률 | P95 지연 (성공한 요청) | 처리량 |
|---|---|---|---|
| 동시성 32 고정 | 3.2% | 235ms | 32.8 req/s |
| AIMD | 97.0% | 6,197ms | 31.6 req/s |
| AIMD + 서킷 브레이커 + 폴백 | **100%** | 693ms | **69.3 req/s** |

첫 줄의 235ms는 빨라서가 아니라, 600건 중 통과한 3.2%만 잰 값이라 낮습니다. AIMD만 켜면 실패는 거의 사라지지만 게이트웨이에서 줄을 서느라 P95가 6초를 넘깁니다. 마지막 방식은 0.2초만 기다리고 예비 제공사로 넘겨서 실패와 대기를 함께 줄였습니다. 대신 예비 제공사의 비용이 더 듭니다. ([측정 기록](docs/measurements/2026-12-21_real-provider-smoke.md#1-가짜-제공사-점검))

맨 위 화면은 동시 요청을 4개에서 40개까지 바꿔 가며 찍은 것입니다. 이것도 가짜 제공사라 비용은 실제 금액이 아닙니다. ([기록](docs/measurements/2026-12-24_grafana-dashboard.md))

실제 제공사에도 동시 1·4·8개로 모두 144건을 보내 전부 성공했습니다. 다만 429가 나오지 않아 과부하 때의 동작은 가짜 제공사로만 확인한 상태입니다. ([기록](docs/measurements/2026-12-24_151053_live-load.md))

### 실제 API에 붙여 보니

가짜 제공사로는 다 통과했는데, 실제로 연결하자 문제가 네 개 더 나왔습니다.

- 폐기된 모델의 404를 "잘못된 요청"으로 처리해서 폴백이 통째로 막혔습니다. ([ADR-004](docs/decisions/ADR-004-model-not-found-fallback.md))
- 2초면 답할 다음 후보를 두고 응답 없는 Gemini를 180초 기다렸습니다. ([ADR-005](docs/decisions/ADR-005-per-candidate-timeout.md))
- 최신 OpenAI 모델이 `max_tokens`를 받지 않았습니다. ([제공사별 주의 사항](docs/provider-notes.md))
- 최신 Claude와 GPT가 `temperature`, `top_p`를 거절했습니다. ([ADR-006](docs/decisions/ADR-006-drop-params.md))

네 가지 모두 고쳤습니다.

## 코딩 에이전트

게이트웨이를 실제로 써 보려고 만든 클라이언트입니다. Claude가 코드를 쓰고, GPT가 검수하고, Gemini가 문서를 씁니다. AI가 짠 코드에 문제가 있었던 적이 있어서, 다른 회사 모델이 검수하면 나아지는지 궁금했습니다.

과제 6개를 두 번씩 돌려 숨은 테스트로 채점했습니다. 이 비교에서는 문서 단계를 껐습니다.

| | 통과 | 실행당 비용 | 실행당 시간 |
|---|---|---|---|
| Claude 혼자 | 12/12 | $0.248 | 124초 |
| Claude 개발 + GPT 검수 | 11/12 | $0.332 | 137초 |

나아졌다는 근거는 없었고 비용만 34% 더 들었습니다. 실패한 한 건은 수정 단계에서 GPT의 지적을 받은 Claude가 정해진 형식을 지키지 않아 멈춘 경우입니다. 남은 코드는 숨은 테스트를 통과했지만, 미리 정한 규칙대로 실패로 셌습니다.

처음에는 검수 덕분에 통과가 5개에서 12개로 늘어난 줄 알았습니다. 실패한 코드를 열어 보니 7개 모두 파일에 섞인 코드 블록 표시 때문에 난 문법 오류였고, 그것만 지우면 검수 없이도 전부 통과했습니다. 과제가 Claude에게 너무 쉬웠던 것입니다. ([평가 기록](docs/measurements/2026-12-24_020047_agent-eval.md), [평가 절차](docs/eval-protocol.md))

그래서 더 어려운 과제 7개를 만들어 첫 시도만 3번씩 돌렸는데, 21번 모두 통과했습니다. 대신 21번 중 12번은 Claude가 직접 쓴 테스트가 실패했는데, 확인해 보니 코드가 아니라 테스트가 틀린 것으로 보입니다. 다음에는 검수가 이 문제를 줄이는지 보려고 합니다. ([019 기록](docs/measurements/2026-12-24_145810_agent-eval.md))

```bash
cp config/agent.example.yaml config/agent.yaml
uv run python -m coding_agent.cli "작업 설명" --workspace .workspace/demo
```

> [!WARNING]
> 모델이 쓴 코드를 이 컴퓨터에서 그대로 실행합니다. 믿을 수 없는 작업은 컨테이너나 가상 머신에서 돌리세요.

## 실행과 설정

실제 제공사를 연결할 때:

```bash
cp .env.example .env                                 # API 키
cp config/gateway.example.yaml config/gateway.yaml   # 모델 이름과 가격
uv run uvicorn gateway.main:create_app --factory --env-file .env --port 8000
```

Prometheus와 Grafana까지 한 번에 띄울 때:

```bash
GATEWAY_CONFIG=config/gateway.fake.yaml docker compose -f deploy/docker-compose.yml up --build
uv run python scripts/dashboard_load.py   # 다른 터미널에서. 약 4분간 요청을 보냄
```

Grafana는 http://localhost:3000 에서 "LLM Gateway" 대시보드를 열면 됩니다.

> [!IMPORTANT]
> 인증은 기본으로 꺼져 있고 Docker 포트는 `127.0.0.1`에만 열립니다. 다른 기기에서 접속하려면 `.env`에 `GATEWAY_API_KEYS`부터 설정하세요. 그러지 않으면 같은 네트워크의 누구나 내 API 키로 LLM을 호출할 수 있습니다. ([보안 점검 기록](docs/security.md))

## 문서

- [API, 응답 헤더, 에러 처리, 지표](docs/api.md)
- [설계 결정 기록](docs/decisions/): 왜 이렇게 만들었는지, 다른 선택지는 무엇이었는지
- [측정 기록](docs/measurements/): 이 문서에 나온 숫자의 원본
- [제공사별 주의 사항](docs/provider-notes.md): 실제로 연결하며 알게 된 차이와 가격
- [보안](docs/security.md)

## 개발

```bash
uv run pytest                         # 네트워크와 API 키 없이 실행
git config core.hooksPath .githooks   # 커밋할 때 ruff와 pytest 실행
```

게이트웨이는 `src/gateway/`, 에이전트는 `src/coding_agent/`에 있습니다. 남은 일은 [TASKS.md](TASKS.md)에 적어 둡니다. push할 때마다 GitHub Actions가 Python 3.11과 3.13에서 같은 검사를 돌립니다.

### AI 도구 사용

코드 구현과 문서 작성에 Claude Code를 썼습니다. 무엇을 만들지 정하고, 방향을 고르고, 결과를 검수하는 일은 직접 했습니다. AI가 쓴 코드를 그대로 믿지 않으려고 커밋마다 테스트를 돌리고, 결정한 이유와 측정 결과를 문서로 남겼습니다.

## 라이선스

[MIT](LICENSE)
