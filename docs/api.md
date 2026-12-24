# API, 응답 헤더, 지표

## 엔드포인트

| 경로 | 설명 |
|------|------|
| `POST /v1/chat/completions` | OpenAI 호환 (일반 / `stream: true`) |
| `GET /v1/models` | 설정된 별칭 목록 |
| `GET /healthz` | 프로세스 생존 |
| `GET /readyz` | 제공사별 서킷 상태·동시성 한도. 전부 OPEN이면 503 |
| `GET /metrics` | Prometheus 지표 |

인증(`GATEWAY_API_KEYS`)을 켜면 `/healthz`를 뺀 모든 경로가 키를 요구합니다. Prometheus도 키가 필요하니 [prometheus.yml](../deploy/prometheus/prometheus.yml)의 주석을 참고하세요. 인증을 끄면 모두 열려 있으니 외부에 노출하지 마세요. ([ADR-008](decisions/ADR-008-request-limits.md))

## 응답 헤더

본문은 OpenAI 형식 그대로 둡니다. 필드를 더하면 형식을 엄격하게 검사하는 클라이언트가 깨질 수 있어서 게이트웨이 정보는 헤더로만 보냅니다.

| 헤더 | 의미 |
|------|------|
| `x-gateway-provider`, `x-gateway-model` | 실제로 답한 제공사와 모델 |
| `x-gateway-attempts` | 시도 기록. 예: `claude/...:rate_limited,gpt/...:success` |
| `x-gateway-cost-usd` | 요청 비용. 가격표에 있는 모델만, 스트리밍 제외 |
| `x-request-id` | 요청 ID |

## 에러 처리

| 상황 | 처리 |
|---|---|
| 429, 5xx, 타임아웃 | 다음 후보로 폴백. 429, 503, 529, 타임아웃이면 동시성 한도도 절반으로 줄임 |
| 401·403 (키 문제), 404 (모델 없음), 402·크레딧 소진 | 다음 후보로 폴백. 동시성 한도와 서킷은 그대로 둠 |
| 400 (잘못된 요청) | 폴백하지 않고 바로 반환 |
| 본문이 `max_body_bytes` 초과 | 제공사에 보내지 않고 413 |
| 출력 토큰이 `max_output_tokens` 초과 | 제공사에 보내지 않고 400 (상한을 설정했을 때만) |
| 연속 실패 | 서킷을 열어 한동안 보내지 않다가 시험 요청 하나로 회복 확인 |
| 스트리밍 도중 실패 | 첫 청크 전이면 폴백, 그 뒤면 에러 이벤트를 보내고 종료 (중간에 모델을 바꾸면 앞뒤가 다른 답이 섞임) |

분류 기준은 [ADR-003](decisions/ADR-003-error-classification.md)에 있습니다.

## 주요 지표

| 지표 | 의미 |
|------|------|
| `gateway_requests_total` | 제공사·모델·상태별 요청 수 (성공률) |
| `gateway_request_latency_seconds` | 요청 지연 (P50 / P95) |
| `gateway_ttft_seconds` | 스트리밍 첫 토큰까지 시간 |
| `gateway_cost_usd_total` | 누적 비용 |
| `gateway_cost_unknown_total` | 가격을 몰라 비용을 못 센 요청. 0으로 적으면 실제보다 싸 보여서 따로 셈 |
| `gateway_fallback_total` | 폴백 횟수 |
| `gateway_attempts_total` | 후보별 시도 결과 (success, rate_limited, timeout, circuit_open 등) |
| `gateway_concurrency_limit` | AIMD가 조절한 동시성 한도 |
| `gateway_circuit_state` | 서킷 상태 (0=CLOSED, 1=HALF_OPEN, 2=OPEN) |
