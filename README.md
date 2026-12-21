# multi-llm-agent-gateway

Claude, GPT, Gemini, 로컬 vLLM을 OpenAI 호환 API 하나로 묶는 게이트웨이입니다.
제공사 하나가 느려지거나 429를 내도 요청이 실패로 끝나지 않도록 폴백, AIMD 동시성 제어, 서킷 브레이커를 넣었고,
요청마다 지연과 토큰, 비용을 Prometheus로 남겨 Grafana에서 볼 수 있게 했습니다.

게이트웨이 위에서 동작하는 **역할 분담 코딩 에이전트**도 함께 있습니다. Claude가 코드를 쓰고, GPT가 검수하고, Gemini가 문서를 씁니다.

---

## 1. 문제

LLM을 여러 개 섞어 쓰는 서비스는 보통 이런 문제를 겪습니다.

- **API 형식이 제공사마다 다릅니다.** 메시지 구조, 스트리밍 이벤트, 에러 코드, 토큰 사용량 필드가 전부 달라서 모델을 바꿀 때마다 호출부를 고쳐야 합니다.
- **한 곳의 장애가 전체로 번집니다.** 특정 제공사가 429나 타임아웃을 내기 시작해도 클라이언트는 계속 같은 곳으로 요청을 보내고, 대기열이 쌓이면서 다른 요청까지 느려집니다.
- **동시성 한도를 고정값으로 잡기 어렵습니다.** 너무 낮으면 처리량이 남고, 너무 높으면 429가 쏟아집니다. 허용량은 시간대와 부하에 따라 바뀌는데 고정값은 따라가지 못합니다.
- **비용과 지연이 요청 단위로 보이지 않습니다.** 어떤 모델이 얼마를 쓰고 얼마나 걸리는지, 폴백이 얼마나 자주 일어나는지 한눈에 보기 어렵습니다.

이 프로젝트는 이 네 가지를 게이트웨이 한 곳에서 처리하는 것을 목표로 합니다.

### 코딩 에이전트
<!-- TODO: 직접 겪은 상황으로 바꾸기 -->
- **같은 모델이 쓰고 검토하면 같은 실수를 놓치기 쉽습니다.** 코드를 쓴 모델에게 다시 검토를 시키면 자기 답을 그대로 인정하는 경우가 많습니다.
- **역할마다 잘하는 모델이 다릅니다.** 코드 작성, 결함 찾기, 문서 정리에 같은 모델을 쓸 이유가 없습니다.
- **여러 제공사를 쓰면 장애 지점도 늘어납니다.** 세 모델 중 하나만 멈춰도 작업 전체가 멈추면 안 됩니다. 그래서 게이트웨이 위에 올렸습니다.

## 2. 측정

**무엇을 비교하나**
- 고정 동시성 vs AIMD 동시성 제어 (둘 다 폴백 없음)
- AIMD 만 vs AIMD + 서킷 브레이커 + 폴백 (최종 성공률, 지연)
- 실제 제공사 연결: 가짜 제공사로는 잡을 수 없는 문제(모델 폐기, 파라미터 변경, 제공사 과부하)가 있는지

- (에이전트) 개발 → 검수 → 수정 흐름에서 검수가 잡아낸 지적 수와 종류, 통과까지 걸린 횟수, 단일 모델 대비 차이, 역할별 폴백 횟수, 과제당 비용과 시간

**어떻게 재나**
- 실제 API 대신 지연과 429/5xx 비율을 마음대로 조절하는 가짜 제공사를 씁니다. 같은 조건을 반복해서 재기 위해서입니다.
- 부하 조건(기본값): 클라이언트 동시 요청 32, 모드별 600건. primary 는 평균 200ms, 동시 처리 용량 8 (넘으면 429).
  backup 은 평균 400ms, 용량 제한 없음.
- 비교 모드: `fixed`(동시성 고정 32, 폴백 없음) / `aimd`(AIMD, 폴백 없음) / `full`(AIMD + 서킷 + backup 폴백)
- 재현 명령: `python scripts/loadtest.py --save` (조건은 인자로 바꿀 수 있음, `--help` 참고)
- 에이전트: `eval/tasks/` 의 과제를 `roles`(역할 분담)와 `single`(dev 별칭 하나)로 각각 돌리고,
  에이전트가 보지 못한 숨은 테스트로 채점합니다. 재현 명령: `python eval/run_eval.py --save`
- 원본 결과: [docs/measurements/](docs/measurements/)
- 실제 제공사 연결 점검: [2026-12-21](docs/measurements/2026-12-21_real-provider-smoke.md) — 제공사별 함정은 [docs/provider-notes.md](docs/provider-notes.md)

**보는 지표**

| 지표 | 의미 |
|------|------|
| `gateway_requests_total` | 제공사·모델·상태별 요청 수 → 성공률 |
| `gateway_request_latency_seconds` | 요청 지연 (P50 / P95) |
| `gateway_ttft_seconds` | 스트리밍 첫 토큰까지 시간 |
| `gateway_cost_usd_total` | 누적 비용 |
| `gateway_fallback_total` | 폴백 발생 횟수 |
| `gateway_attempts_total` | 후보별 시도 결과 (success, rate_limited, timeout, circuit_open ...) |
| `gateway_concurrency_limit` | AIMD가 조절한 동시성 한도 변화 |
| `gateway_circuit_state` | 서킷 상태 (CLOSED / OPEN / HALF_OPEN) |

## 3. 결정

<!-- 항목마다 2~3줄. 자세한 내용은 ADR로 링크합니다. -->

- **동시성 한도는 고정값 대신 AIMD로 조절합니다.**
  성공하면 한도를 조금씩 올리고, 429나 타임아웃이 나면 절반으로 줄입니다. 제공사 허용량을 미리 알 필요가 없습니다. ([ADR-001](docs/decisions/ADR-001-aimd.md))
- **서킷 브레이커는 제공사 단위로 둡니다.**
  연속 실패가 기준을 넘으면 일정 시간 요청을 보내지 않고, 시험 요청 하나로 회복을 확인합니다. 401/403 같은 키 설정 오류는 실패로 세지 않습니다. ([ADR-002](docs/decisions/ADR-002-circuit-breaker.md))
- **폴백은 에러 종류에 따라 다르게 처리합니다.**
  429, 5xx, 타임아웃은 다음 후보로 넘기고, 400처럼 요청 자체가 잘못된 경우는 바로 돌려줍니다. 다른 제공사로 보내도 같은 결과가 나오기 때문입니다. ([ADR-003](docs/decisions/ADR-003-error-classification.md))
  404(모델 없음)는 그 제공사만의 문제라 다음 후보로 넘깁니다. 폐기된 모델 하나가 폴백 체인 전체를 막지 않게 합니다. ([ADR-004](docs/decisions/ADR-004-model-not-found-fallback.md))
- **응답 대기 시간은 별칭·후보마다 정할 수 있습니다.**
  느리거나 불안정한 후보만 짧게 잡아 빨리 다음 후보로 넘깁니다. 전역 값을 줄이면 긴 생성이 정상인 요청까지 끊기기 때문입니다. ([ADR-005](docs/decisions/ADR-005-per-candidate-timeout.md))
- **제공사가 받지 않는 파라미터는 설정으로 뺍니다.**
  최신 Claude·GPT 모델은 기본값이 아닌 `temperature`·`top_p` 를 400 으로 거절합니다. 제공사 설정의 `drop_params` 에 적은 필드만
  그 제공사로 보낼 때 빼고, 다음 후보에는 원래 값을 보냅니다. ([ADR-006](docs/decisions/ADR-006-drop-params.md))
- **라우팅과 폴백 순서는 코드가 아니라 설정 파일에 둡니다.**
  모델을 바꾸거나 순서를 바꿀 때 배포 없이 설정만 고치면 됩니다.
- **스트리밍은 첫 토큰을 보낸 뒤에는 폴백하지 않습니다.**
  이미 글자가 나간 상태에서 다른 모델로 갈아타면 앞뒤가 다른 답이 섞입니다. 첫 청크 전까지만 폴백하고,
  그 뒤 실패는 스트림 안에 에러 이벤트를 보내고 끝냅니다.
- **응답 본문은 OpenAI 형식 그대로 두고, 게이트웨이 정보는 헤더로 보냅니다.**
  `x-gateway-provider`, `x-gateway-model`, `x-gateway-attempts`, `x-gateway-cost-usd`. 본문에 필드를 더하면 엄격한 클라이언트가 깨질 수 있습니다.
- **가격표에 없는 모델의 비용은 0 이 아니라 "알 수 없음"으로 셉니다.** (`gateway_cost_unknown_total`) 0 으로 처리하면 비용이 실제보다 적게 보입니다.

### 코딩 에이전트
- **역할은 모델 이름이 아니라 게이트웨이 별칭(`dev`, `review`, `docs`)으로 부릅니다.**
  에이전트 코드는 어떤 모델이 뒤에 있는지 모릅니다. 모델 교체와 폴백은 게이트웨이 설정에서만 바꿉니다.
- **검수는 개발과 다른 제공사를 우선합니다.** 같은 모델끼리 같은 실수를 넘기는 걸 줄이기 위해서입니다. 효과는 `eval/run_eval.py` 의 단일 모델 비교로 확인합니다. (2026-12-21 측정은 두 방식 모두 6/6 이라 차이를 확인하지 못했습니다 — [4. 결과](#4-결과))
- **테스트 결과가 리뷰보다 우선합니다.** 리뷰어가 통과를 줘도 작업 폴더의 테스트가 실패하면 수정 단계로 돌립니다.
- **검수 결과는 정해진 형식(판정 + 지적 목록)으로 받습니다.** 그래야 수정 단계에 그대로 넘기고 지적 수를 셀 수 있습니다.
- **검수-수정은 최대 3회(설정 가능)만 반복합니다.** 넘으면 멈추지 않고 문서까지 쓴 뒤 '미통과'와 남은 지적을 남깁니다. 사람이 이어서 볼 수 있게 하기 위해서입니다.
- **개발자는 바뀐 파일 전체를 출력합니다.** 부분 패치는 모델이 문맥을 틀리게 내서 적용이 자주 실패합니다.

## 4. 결과

이 저장소에서 직접 잰 숫자만 적습니다.

**부하 테스트** (2026-12-21, 가짜 제공사, 동시 요청 32, 모드별 600건, seed 42 — [원본 기록](docs/measurements/2026-12-21_real-provider-smoke.md#1-가짜-제공사-점검))

| 조건 | 성공률 | P50 지연 | P95 지연 | 처리량 | 받은 429 |
|------|--------|----------|----------|--------|----------|
| 고정 동시성 (32) | 3.2% | 189ms | 235ms | 32.8 req/s | 581 |
| AIMD | 97.0% | 218ms | 6,197ms | 31.6 req/s | 18 |
| AIMD + 서킷 브레이커 + 폴백 | **100%** | 533ms | **693ms** | **69.3 req/s** | 8 |

- **고정 동시성:** 용량 8인 제공사에 32개를 한꺼번에 보내서 600건 중 581건이 429로 끝납니다.
- **AIMD:** 동시성을 용량에 맞춰 줄여 429가 18건으로 줄었습니다. 그 18건(3%)은 폴백이 없어 그대로 실패했고,
  넘치는 요청이 게이트웨이에서 기다리느라 P95가 6.2초로 늘었습니다.
- **AIMD + 서킷 + 폴백:** 넘치는 요청 342건을 느리지만 여유 있는 backup으로 보내 성공률 100%, P95 693ms가 됐고 처리량은 AIMD 단독보다 약 2.2배(31.6 → 69.3 req/s) 늘었습니다.

**실제 제공사 연결 점검** (2026-12-21 — [원본 기록](docs/measurements/2026-12-21_real-provider-smoke.md), [제공사별 주의 사항](docs/provider-notes.md))

| 제공사 / 모델 | 결과 |
|---|---|
| Claude (claude-sonnet-5-5, claude-haiku-5-5) | 정상, 0.6~2초 (일반·스트리밍) |
| GPT (gpt-5.5) | 정상, 1.6~1.9초 (일반·스트리밍) — 어댑터 수정 후 |
| Gemini (gemini-3.8-flash) | 불안정. 성공해도 17~88초, 그 외 503·무응답 (Google 쪽 과부하) |

가짜 제공사 테스트는 모두 통과했지만, 실제 연결에서만 드러난 문제가 네 가지 있었습니다.
- **폐기된 모델이 폴백 체인 전체를 막았습니다.** 404를 "잘못된 요청"으로 분류해 다음 후보로 넘기지 않았기 때문입니다. → 404는 폴백하도록 변경 ([ADR-004](docs/decisions/ADR-004-model-not-found-fallback.md))
- **응답하지 않는 Gemini를 180초 기다린 뒤 504를 냈습니다.** 다음 후보는 2초면 답하는데도. → 후보별 응답 대기 시간을 두어 45초 뒤 Claude로 폴백 ([ADR-005](docs/decisions/ADR-005-per-candidate-timeout.md))
- **최신 OpenAI 모델이 `max_tokens`를 거절했습니다.** 크레딧 부족(429)에 가려져 있다가 드러났습니다. → GPT 어댑터가 `max_completion_tokens`로 바꿔 보냄
- **최신 Claude·GPT 모델이 `temperature`·`top_p`를 거절했습니다.** 코딩 에이전트 평가가 첫 호출에서 멈추며 드러났습니다. → 제공사별 `drop_params` ([ADR-006](docs/decisions/ADR-006-drop-params.md))

<!-- Grafana 캡처: docs/images/ -->

**코딩 에이전트** — 판정 기준을 실행 전에 [평가 절차](docs/eval-protocol.md)로 고정하고, 실행이 끝나면 스크립트가 그 기준으로 판정합니다.

2026-12-21, 실제 제공사, 과제 6개(easy 2 · medium 2 · hard 2) × 1회 — [원본 기록](docs/measurements/2026-12-21_220840_agent-eval.md)

| 조건 | 숨은 테스트 통과 | 실행당 토큰 | 실행당 시간 | 평균 검수 횟수 | 폴백 |
|------|-------------|-------------|-------------|----------------|------|
| Claude 단독 (개발·검수·문서 모두 Sonnet 5.5) | 100% (6/6) | 24,302 | 61초 | 2.0 | 0 |
| Claude 개발 + GPT 검수 + Gemini 문서 | 100% (6/6) | 13,692 | 52초 | 1.3 | 6 |

- **판정: 구분 불가.** 두 방식 모두 전부 통과해서, 어느 쪽이 나은지 이 과제로는 알 수 없습니다.
- 토큰·검수 횟수 차이는 역할 분담의 효과가 **아닙니다.** 첫 개발 단계는 두 방식이 같은 모델·같은 입력인데도
  거기서 테스트 실패가 2/6 대 5/6 으로 갈렸고, 차이는 대부분 이 무작위성에서 나왔습니다.
- 수정 단계 9번은 모두 리뷰어 판단이 아니라 테스트 실패로 시작됐습니다.
- 폴백 6회는 모두 문서 단계였습니다. Gemini가 타임아웃되면 Claude Haiku로 넘어가 작업이 멈추지 않았습니다.
- 다음: 과제를 더 어렵게 만들고, 첫 개발 결과를 두 방식이 공유하도록 바꿔 무작위성을 줄입니다.
- 이전 측정(과제 2개, 기준 없이): [2026-12-21 첫 평가](docs/measurements/2026-12-21_215229_agent-eval.md)


## 아키텍처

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

```mermaid
flowchart LR
    T[작업 설명] --> D[개발<br/>alias: dev]
    D --> V[검수<br/>alias: review]
    V -- 수정 필요 --> D
    V -- 통과 --> W[문서<br/>alias: docs]
    D & V & W -. 모든 호출 .-> GW[게이트웨이]
```

## 실행 방법

**로컬 (uv)**
```bash
uv sync --extra dev                       # 의존성 설치
uv run pytest                             # 테스트 (139개, 네트워크·API 키 없이 실행)
git config core.hooksPath .githooks       # 커밋 게이트: ruff check + pytest 통과해야 커밋

# API 키 없이 가짜 제공사로 띄워 보기
GATEWAY_CONFIG=config/gateway.fake.yaml uv run uvicorn gateway.main:create_app --factory --port 8000

# 실제 제공사
cp .env.example .env                      # API 키 입력
cp config/gateway.example.yaml config/gateway.yaml   # 모델 이름(CHANGE_ME) 채우기
uv run uvicorn gateway.main:create_app --factory --env-file .env --port 8000
```
Windows PowerShell 에서는 `$env:GATEWAY_CONFIG="config/gateway.fake.yaml"` 로 환경 변수를 지정합니다.

**Docker (게이트웨이 + Prometheus + Grafana)**
```bash
GATEWAY_CONFIG=config/gateway.fake.yaml docker compose -f deploy/docker-compose.yml up --build
# Grafana http://localhost:3000 (대시보드 "LLM Gateway"), Prometheus http://localhost:9090
# 로컬 vLLM까지: docker compose -f deploy/docker-compose.yml --profile local up --build
```
> **보안:** 게이트웨이 인증(`GATEWAY_API_KEYS`)은 기본값이 꺼져 있습니다. 그래서 모든 포트를 `127.0.0.1` 에만 엽니다.
> 다른 기기에서 접속하게 하려면 먼저 `.env` 에 `GATEWAY_API_KEYS` 를 설정하세요. 인증 없이 외부에 열면 같은 네트워크의 누구나
> 내 제공사 API 키로 LLM 을 호출할 수 있습니다. 인증이 꺼진 채 시작하면 경고 로그가 남습니다.
> 인증을 켜도 `/metrics`, `/readyz` 는 열려 있으니 외부에 노출하지 마세요. ([보안 점검 기록](docs/security.md))

**클라이언트에서 쓰기** — OpenAI SDK 의 `base_url` 만 바꿉니다.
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

**코딩 에이전트** (게이트웨이가 떠 있어야 함)
```bash
cp config/agent.example.yaml config/agent.yaml
uv run python -m coding_agent.cli "작업 설명" --workspace .workspace/demo
uv run python -m coding_agent.cli @eval/tasks/001-lru-cache/task.md --single dev   # 단일 모델로
uv run python eval/run_eval.py --save                                              # 비교 평가
```
> **주의:** 에이전트와 평가 스크립트는 **모델이 작성한 코드를 이 컴퓨터에서 그대로 실행**합니다(테스트 명령).
> 작업 폴더 밖으로 파일을 쓰는 것은 막혀 있지만, 실행되는 코드 자체는 격리되지 않습니다.
> 신뢰할 수 없는 작업 설명으로 돌릴 때는 컨테이너나 가상 머신 안에서 실행하세요.

**엔드포인트**

| 경로 | 설명 |
|------|------|
| `POST /v1/chat/completions` | OpenAI 호환 (일반 / `stream: true`) |
| `GET /v1/models` | 설정된 별칭 목록 |
| `GET /healthz` | 프로세스 생존 |
| `GET /readyz` | 제공사별 서킷 상태·동시성 한도. 전부 OPEN 이면 503 |
| `GET /metrics` | Prometheus 지표 |

## 폴더 구조

```
src/gateway/
  schemas/        공통 형식 (OpenAI Chat Completions)
  config.py       YAML 설정 검증
  main.py         앱 조립
  api/            OpenAI 호환 엔드포인트
  providers/      제공사별 어댑터 (claude, gpt, gemini, vllm, 측정용 fake)
  routing/        라우팅, 폴백
  resilience/     AIMD, 서킷 브레이커
  observability/  지표, 비용, 로그
src/coding_agent/ 역할 분담 코딩 에이전트 (게이트웨이의 클라이언트)
prompts/          역할별 시스템 프롬프트
eval/             에이전트 평가 과제와 스크립트
scripts/loadtest.py   측정용 부하 테스트
deploy/               docker compose, Prometheus, Grafana
docs/                 ADR, 측정 기록, 제공사별 주의 사항, 보안 점검
TASKS.md              할 일과 완료 기록
tests/                단위·통합 테스트 (가짜 HTTP 서버, 가짜 제공사)
```
