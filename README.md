# multi-llm-agent-gateway

Claude, GPT, Gemini, 로컬 vLLM을 OpenAI 호환 API 하나로 쓰는 게이트웨이입니다.
제공사 하나가 느려지거나 429를 내면 다른 제공사로 넘기고, 요청마다 지연·토큰·비용을 Prometheus에 남깁니다.

용량이 8인 가짜 제공사에 32개씩 동시에 요청했을 때의 결과입니다. ([측정 조건](#부하-테스트))

| | 성공률 | P95 지연 | 처리량 |
|---|---|---|---|
| 동시성 32 고정 | 3.2% | 235ms | 32.8 req/s |
| AIMD + 서킷 브레이커 + 폴백 | **100%** | 693ms | **69.3 req/s** |

이 게이트웨이를 실제로 써 보려고 [코딩 에이전트](#코딩-에이전트)도 만들었습니다. Claude가 코드를 쓰면 GPT가 검수하고 Gemini가 문서를 씁니다.

[빠른 시작](#빠른-시작) · [동작 방식](#동작-방식) · [측정 결과](#측정-결과) · [설계 결정](#설계-결정) · [코딩 에이전트](#코딩-에이전트) · [실행과 설정](#실행과-설정)

## 빠른 시작

API 키 없이 가짜 제공사로 띄워 볼 수 있습니다. Python 3.11 이상과 [uv](https://docs.astral.sh/uv/)가 필요합니다.

```bash
uv sync --extra dev
GATEWAY_CONFIG=config/gateway.fake.yaml uv run uvicorn gateway.main:create_app --factory --port 8000
# PowerShell: $env:GATEWAY_CONFIG="config/gateway.fake.yaml"; uv run uvicorn gateway.main:create_app --factory --port 8000
```

다른 터미널에서 호출합니다.

```bash
curl -i localhost:8000/v1/chat/completions -H 'content-type: application/json' \
  -d '{"model":"default","messages":[{"role":"user","content":"안녕"}]}'
```

본문은 OpenAI 형식 그대로이고, 누가 답했는지와 비용은 헤더로 옵니다. (일부 헤더와 본문은 줄였습니다.)

```
HTTP/1.1 200 OK
x-gateway-attempts: primary/fake-large:success
x-gateway-provider: primary
x-gateway-model: fake-large
x-gateway-cost-usd: 0.00001100

{"object":"chat.completion","model":"fake-large","choices":[{"message":{"role":"assistant","content":"primary says hello"},"finish_reason":"stop"}],"usage":{"prompt_tokens":1,"completion_tokens":5,"total_tokens":6}}
```

이미 OpenAI SDK를 쓰고 있다면 `base_url`만 바꾸면 됩니다.

```python
from openai import OpenAI

client = OpenAI(base_url="http://localhost:8000/v1", api_key="게이트웨이 키 (인증을 켰을 때)")
resp = client.chat.completions.with_raw_response.create(
    model="default",  # 게이트웨이 별칭
    messages=[{"role": "user", "content": "안녕"}],
)
print(resp.headers["x-gateway-attempts"])   # 예: claude/...:rate_limited,gpt/...:success
print(resp.parse().choices[0].message.content)
```

폴백이 일어나는 모습은 요청 60개를 한꺼번에 보내는 예제로 볼 수 있습니다. 숫자는 실행할 때마다 조금씩 다릅니다.

```
$ uv run python examples/03_fallback_burst.py
성공 60/60
답한 제공사: {'backup': 19, 'primary': 41}
폴백한 요청: 19
  예: primary/fake-large:server_error,backup/fake-small:success
primary  서킷 closed    동시성 한도 6.08
backup   서킷 closed    동시성 한도 6.97
```

기본 호출은 [01_basic.py](examples/01_basic.py), 스트리밍은 [02_streaming.py](examples/02_streaming.py)에 있습니다.

## 왜 만들었나

회사에서 Claude와 GPT를 함께 쓰던 중에 크레딧이 떨어져 작업이 막힌 적이 있습니다. 그때는 사람이 직접 다른 모델로 바꿔서 넘겼습니다. 이런 전환을 자동으로 하고 싶었습니다.

LiteLLM처럼 이미 나와 있는 도구도 알고 있었지만, 언제 다른 모델로 넘기고 동시 요청을 얼마나 보낼지는 직접 만들어 보며 익히고 싶었습니다.

모델을 바꾸는 일부터 간단하지 않습니다. 메시지 구조, 스트리밍 이벤트, 에러 코드, 토큰 사용량 필드가 제공사마다 다릅니다.

장애도 번집니다. 제공사 하나가 429나 타임아웃을 내기 시작해도 클라이언트는 계속 그쪽으로 요청을 보내고, 대기열이 쌓이면 다른 요청까지 느려집니다. 동시성을 제한하려 해도 얼마로 잡을지가 문제입니다. 낮으면 처리량이 남고 높으면 429가 쏟아지는데, 허용량은 시간대와 부하에 따라 바뀝니다.

이런 처리를 서비스마다 따로 넣는 대신 게이트웨이 한 곳에 모았습니다. 어떤 모델이 얼마나 걸렸고 폴백이 얼마나 일어났는지도 여기서 봅니다.

## 동작 방식

```mermaid
flowchart LR
    C[Client<br/>OpenAI SDK] --> A[API<br/>/v1/chat/completions]
    A --> R[Router<br/>별칭 → 후보 목록]
    R --> F[Fallback 체인]
    F --> CB[Circuit Breaker]
    CB --> L[AIMD 동시성 제어]
    L --> P1[Claude]
    L --> P2[GPT]
    L --> P3[Gemini]
    L --> P4[vLLM 로컬]
    F -. 지표 .-> M[Prometheus] --> G[Grafana]
```

클라이언트는 `default`, `cheap` 같은 별칭으로 요청합니다. 별칭마다 후보 모델이 순서대로 정해져 있고, 앞 후보가 실패하면 다음 후보로 넘어갑니다.

| 상황 | 처리 |
|---|---|
| 429, 5xx, 타임아웃 | 다음 후보로 폴백. 429와 타임아웃이면 동시성 한도도 절반으로 줄임 |
| 404 (모델 없음), 402·크레딧 소진 | 다음 후보로 폴백. 동시성 한도와 서킷은 그대로 둠 |
| 400 (잘못된 요청) | 폴백하지 않고 바로 반환 |
| 연속 실패 | 서킷을 열어 한동안 보내지 않다가 시험 요청 하나로 회복 확인 |
| 스트리밍 도중 실패 | 첫 청크 전이면 폴백, 그 뒤면 에러 이벤트를 보내고 종료 |

## 측정 결과

이 저장소에서 직접 잰 숫자만 적습니다. 원본은 [docs/measurements/](docs/measurements/)에 있습니다.

### 부하 테스트

2026-12-21, 동시 요청 32, 모드별 600건, seed 42. 같은 조건을 반복하려고 실제 API 대신 가짜 제공사를 썼습니다.
primary는 평균 200ms에 동시 8개까지 받고 넘으면 429를 냅니다. backup은 평균 400ms로 느리지만 용량 제한이 없습니다. ([원본 기록](docs/measurements/2026-12-21_real-provider-smoke.md#1-가짜-제공사-점검))

| 조건 | 성공률 | P50 지연 | P95 지연 | 처리량 | 받은 429 |
|------|--------|----------|----------|--------|----------|
| 고정 동시성 (32) | 3.2% | 189ms | 235ms | 32.8 req/s | 581 |
| AIMD | 97.0% | 218ms | 6,197ms | 31.6 req/s | 18 |
| AIMD + 서킷 브레이커 + 폴백 | **100%** | 533ms | **693ms** | **69.3 req/s** | 8 |

AIMD만 켜도 429는 581건에서 18건으로 줄어듭니다. 대신 넘친 요청이 게이트웨이에서 기다리느라 P95가 6.2초까지 늘었습니다.
폴백을 붙이면 넘친 요청 342건이 backup으로 빠집니다. backup이 느려서 P50은 533ms로 올랐지만 P95는 693ms로 내려갔고 실패한 요청은 없었습니다.

다시 재려면 `uv run python scripts/loadtest.py --save`를 실행합니다. 조건을 바꾸는 인자는 `--help`에 있습니다.

### 실제 제공사에 연결해 보니

가짜 제공사 테스트를 모두 통과한 뒤 실제 API에 붙였더니 문제가 네 가지 더 나왔습니다.

- 폐기된 모델 하나가 폴백 전체를 막았습니다. 404를 "잘못된 요청"으로 분류해 다음 후보로 넘기지 않은 탓이었습니다. 지금은 404도 폴백합니다. ([ADR-004](docs/decisions/ADR-004-model-not-found-fallback.md))
- 응답 없는 Gemini를 180초 기다리다 504를 냈습니다. 다음 후보는 2초면 답하는데도 그랬습니다. 후보마다 대기 시간을 따로 두어 45초 뒤 Claude로 넘깁니다. ([ADR-005](docs/decisions/ADR-005-per-candidate-timeout.md))
- 최신 OpenAI 모델이 `max_tokens`를 거절했습니다. 크레딧 부족(429)에 가려 있다가 충전한 뒤에야 드러났습니다. GPT 어댑터가 `max_completion_tokens`로 바꿔 보냅니다.
- 최신 Claude·GPT 모델이 `temperature`와 `top_p`를 거절했습니다. 코딩 에이전트 평가가 첫 호출에서 멈춰서 알았습니다. 제공사별 `drop_params` 설정으로 뺍니다. ([ADR-006](docs/decisions/ADR-006-drop-params.md))

고친 뒤 Claude는 0.6~2초, GPT는 1.6~1.9초에 응답했습니다. Gemini 3.8 Flash는 그날 내내 불안정해서 성공해도 17~88초가 걸렸습니다.
([점검 기록](docs/measurements/2026-12-21_real-provider-smoke.md), [제공사별 주의 사항](docs/provider-notes.md))

<!-- Grafana 캡처: docs/images/ -->

## 설계 결정

- **동시성 한도는 AIMD로 조절합니다.** 제공사 허용량을 미리 알 수 없어서, 성공하면 조금씩 올리고 429나 타임아웃이 나면 절반으로 줄입니다. ([ADR-001](docs/decisions/ADR-001-aimd.md))
- **서킷 브레이커는 제공사마다 하나씩 둡니다.** 401/403은 키 설정 문제라 실패로 세지 않습니다. ([ADR-002](docs/decisions/ADR-002-circuit-breaker.md))
- **400은 폴백하지 않습니다.** 요청 자체가 잘못됐다면 다른 제공사로 보내도 결과가 같습니다. ([ADR-003](docs/decisions/ADR-003-error-classification.md))
- **크레딧이 떨어지면 다음 제공사로 넘깁니다.** 제공사가 바쁜 게 아니라 계정 문제라서 동시성 한도와 서킷은 건드리지 않습니다. ([ADR-007](docs/decisions/ADR-007-billing-error-fallback.md))
- **대기 시간은 후보마다 따로 정합니다.** 전역 값을 줄이면 원래 오래 걸리는 긴 생성까지 끊깁니다. ([ADR-005](docs/decisions/ADR-005-per-candidate-timeout.md))
- **스트리밍은 첫 청크를 보낸 뒤 폴백하지 않습니다.** 중간에 모델을 바꾸면 앞뒤가 다른 답이 섞입니다.
- **게이트웨이 정보는 헤더로만 보냅니다.** 본문에 필드를 더하면 형식을 엄격하게 검사하는 클라이언트가 깨질 수 있습니다.
- **가격표에 없는 모델의 비용은 0으로 적지 않습니다.** 실제보다 싸 보이기 때문에 `gateway_cost_unknown_total`로 따로 셉니다.
- **라우팅과 폴백 순서는 설정 파일에 둡니다.** 모델이나 순서를 바꿀 때 코드를 고치지 않아도 됩니다.

## 코딩 에이전트

```mermaid
flowchart LR
    T[작업 설명] --> D[개발<br/>alias: dev]
    D --> V[검수<br/>alias: review]
    V -- 수정 필요 --> D
    V -- 통과 --> W[문서<br/>alias: docs]
    D & V & W -. 모든 호출 .-> GW[게이트웨이]
```

AI가 만든 코드를 썼다가 문제가 있었던 적이 있습니다. 코드를 쓴 모델 말고 다른 회사 모델에게 검수를 맡기면 이런 문제가 줄어들지 궁금했습니다. **아직 답은 얻지 못했습니다.**

2026-12-21에 과제 6개를 두 방식으로 한 번씩 돌렸습니다. 채점은 에이전트가 보지 못한 숨은 테스트로 했습니다. ([원본 기록](docs/measurements/2026-12-21_220840_agent-eval.md))

| 조건 | 숨은 테스트 통과 | 실행당 토큰 | 실행당 시간 | 평균 검수 횟수 | 폴백 |
|------|-------------|-------------|-------------|----------------|------|
| Claude 단독 (개발·검수·문서 모두 Sonnet 5.5) | 6/6 | 24,302 | 61초 | 2.0 | 0 |
| Claude 개발 + GPT 검수 + Gemini 문서 | 6/6 | 13,692 | 52초 | 1.3 | 6 |

둘 다 전부 통과해서 판정은 "구분 불가"입니다. 토큰이 줄어든 것도 역할 분담 덕분이라고 볼 수 없습니다. 첫 개발 단계는 두 방식이 같은 모델에 같은 입력인데도 테스트 실패가 2/6과 5/6으로 갈렸고, 차이는 대부분 여기서 나왔습니다.
폴백 6회는 모두 문서 단계에서 Gemini가 타임아웃된 경우였고, Claude Haiku가 이어받아 작업은 끝까지 갔습니다.

그래서 어려운 과제 6개를 새로 만들고, 첫 개발 결과를 두 방식이 공유하도록 바꿔 2026-12-24에 두 번씩 다시 돌렸습니다. ([원본 기록](docs/measurements/2026-12-24_020047_agent-eval.md))

| 조건 | 숨은 테스트 통과 | 실행당 비용 | 실행당 시간 | 실행당 토큰 |
|------|-------------|-------------|-------------|-------------|
| Claude 단독 | 12/12 | $0.248 | 124초 | 49,330 |
| Claude 개발 + GPT 검수 | 11/12 | $0.332 | 137초 | 35,564 |

판정은 "차이 없음"입니다. 역할 분담은 토큰을 덜 쓰고도 GPT의 출력 단가 때문에 34% 더 비쌌습니다.

처음에는 검수 덕분에 통과가 5개에서 12개로 늘어난 줄 알았습니다. 실패한 코드를 열어 보니 7개 모두 풀이가 아니라 파일에 섞인 코드 블록 표시 때문에 문법 오류가 난 것이었고, 그것만 지우면 검수 전에도 12개 모두 통과했습니다. 이번 과제도 Claude에게는 쉬웠던 셈이라, 첫 시도에서 실제로 실패하는 과제를 먼저 찾는 것이 다음 일입니다. 판정 기준은 실행 전에 [평가 절차](docs/eval-protocol.md)에 적어 둡니다.

에이전트를 만들며 정한 것들입니다.

- 에이전트는 모델 이름을 모릅니다. `dev`, `review`, `docs` 별칭만 부르고 실제 모델과 폴백은 게이트웨이가 정합니다.
- 리뷰어가 통과를 줘도 테스트가 실패하면 수정 단계로 돌아갑니다.
- 검수와 수정은 최대 3회(설정 가능)입니다. 넘으면 문서까지 쓴 뒤 "미통과"와 남은 지적을 남깁니다.
- 수정할 때는 바뀐 파일 전체를 출력하게 합니다. 부분 패치는 모델이 문맥을 틀리게 내서 적용이 자주 실패합니다.

게이트웨이를 띄운 상태에서 실행합니다.

```bash
cp config/agent.example.yaml config/agent.yaml
uv run python -m coding_agent.cli "작업 설명" --workspace .workspace/demo
uv run python -m coding_agent.cli @eval/tasks/001-lru-cache/task.md --single dev   # 단일 모델로
uv run python eval/run_eval.py --save                                              # 비교 평가 (API 비용 발생)
```

> [!WARNING]
> 에이전트와 평가 스크립트는 **모델이 작성한 코드를 이 컴퓨터에서 그대로 실행**합니다.
> 작업 폴더 밖에 파일을 쓰는 것은 막지만 실행되는 코드 자체는 격리되지 않습니다.
> 신뢰할 수 없는 작업 설명은 컨테이너나 가상 머신 안에서 돌리세요.

## 실행과 설정

### 실제 제공사 연결

```bash
cp .env.example .env                                 # API 키 입력
cp config/gateway.example.yaml config/gateway.yaml   # 모델 이름(CHANGE_ME) 채우기
uv run uvicorn gateway.main:create_app --factory --env-file .env --port 8000
```

비용을 보려면 `config/gateway.yaml`의 `pricing`에 모델별 가격도 채워야 합니다.

### Docker로 Prometheus, Grafana까지

```bash
GATEWAY_CONFIG=config/gateway.fake.yaml docker compose -f deploy/docker-compose.yml up --build
# Grafana http://localhost:3000 (대시보드 "LLM Gateway"), Prometheus http://localhost:9090
# 로컬 vLLM까지: docker compose -f deploy/docker-compose.yml --profile local up --build
```

> [!IMPORTANT]
> 게이트웨이 인증(`GATEWAY_API_KEYS`)은 기본으로 꺼져 있고, 그래서 모든 포트를 `127.0.0.1`에만 엽니다.
> 다른 기기에서 접속하려면 먼저 `.env`에 `GATEWAY_API_KEYS`를 설정하세요. 인증 없이 열면 같은 네트워크의 누구나 내 API 키로 LLM을 호출할 수 있습니다.
> `/metrics`와 `/readyz`는 인증을 켜도 열려 있으니 외부에 노출하지 마세요. ([보안 점검 기록](docs/security.md))

### 엔드포인트

| 경로 | 설명 |
|------|------|
| `POST /v1/chat/completions` | OpenAI 호환 (일반 / `stream: true`) |
| `GET /v1/models` | 설정된 별칭 목록 |
| `GET /healthz` | 프로세스 생존 |
| `GET /readyz` | 제공사별 서킷 상태·동시성 한도. 전부 OPEN이면 503 |
| `GET /metrics` | Prometheus 지표 |

### 주요 지표

| 지표 | 의미 |
|------|------|
| `gateway_requests_total` | 제공사·모델·상태별 요청 수 (성공률) |
| `gateway_request_latency_seconds` | 요청 지연 (P50 / P95) |
| `gateway_ttft_seconds` | 스트리밍 첫 토큰까지 시간 |
| `gateway_cost_usd_total` | 누적 비용 |
| `gateway_fallback_total` | 폴백 횟수 |
| `gateway_attempts_total` | 후보별 시도 결과 (success, rate_limited, timeout, circuit_open 등) |
| `gateway_concurrency_limit` | AIMD가 조절한 동시성 한도 |
| `gateway_circuit_state` | 서킷 상태 (CLOSED / OPEN / HALF_OPEN) |

## 개발

```bash
uv run pytest                         # 네트워크·API 키 없이 실행
git config core.hooksPath .githooks   # 커밋할 때 ruff check + pytest 실행
```

```
src/gateway/          게이트웨이
  api/                OpenAI 호환 엔드포인트
  providers/          제공사별 어댑터 (claude, gpt, gemini, vllm, 측정용 fake)
  routing/            라우팅, 폴백
  resilience/         AIMD, 서킷 브레이커
  observability/      지표, 비용, 로그
src/coding_agent/     코딩 에이전트 (게이트웨이의 클라이언트)
prompts/              역할별 시스템 프롬프트
config/               게이트웨이·에이전트 설정
eval/                 에이전트 평가 과제와 스크립트
examples/             사용 예제
scripts/loadtest.py   부하 테스트
deploy/               Docker Compose, Prometheus, Grafana
docs/                 ADR, 측정 기록, 제공사별 주의 사항, 보안 점검
```

남은 일은 [TASKS.md](TASKS.md)에 적어 둡니다.
