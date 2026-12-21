"""Prometheus 지표.

라벨 이름
- alias    : 클라이언트가 부른 별칭 (default, dev ...)
- provider : 설정의 provider 키 (claude, gpt ...)
- model    : 실제 모델 이름

요청(request)과 시도(attempt)를 구분한다. 폴백이 일어나면 요청 1개에 시도가 여러 개다.
레지스트리를 인스턴스마다 따로 만들어서 테스트끼리 지표가 섞이지 않게 했다.
"""

from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

# LLM 응답은 수 초~수십 초라서 기본 버킷(최대 10초)보다 넓게 잡는다
LATENCY_BUCKETS = (0.1, 0.25, 0.5, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89)
TTFT_BUCKETS = (0.05, 0.1, 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 5, 8, 13)


class GatewayMetrics:
    def __init__(self, registry: CollectorRegistry | None = None) -> None:
        self.registry = registry or CollectorRegistry()
        r = self.registry
        self.requests = Counter(
            "gateway_requests_total", "최종 요청 결과",
            ["alias", "provider", "model", "status"], registry=r)
        self.request_latency = Histogram(
            "gateway_request_latency_seconds", "요청 전체 지연 (폴백 포함, 스트리밍은 끝까지)",
            ["alias", "provider", "model"], buckets=LATENCY_BUCKETS, registry=r)
        self.ttft = Histogram(
            "gateway_ttft_seconds", "스트리밍 첫 청크까지 시간",
            ["alias", "provider", "model"], buckets=TTFT_BUCKETS, registry=r)
        self.attempts = Counter(
            "gateway_attempts_total", "후보별 시도 결과",
            ["provider", "model", "outcome"], registry=r)
        self.attempt_latency = Histogram(
            "gateway_attempt_latency_seconds", "후보 한 번 호출의 지연",
            ["provider", "model"], buckets=LATENCY_BUCKETS, registry=r)
        self.tokens = Counter(
            "gateway_tokens_total", "토큰 수", ["provider", "model", "direction"], registry=r)
        self.cost = Counter(
            "gateway_cost_usd_total", "누적 비용 (USD)", ["provider", "model"], registry=r)
        self.cost_unknown = Counter(
            "gateway_cost_unknown_total", "가격표나 usage 가 없어 비용을 못 센 요청 수",
            ["provider", "model"], registry=r)
        self.fallbacks = Counter(
            "gateway_fallback_total", "폴백 발생 (첫 후보가 아닌 곳에서 성공)",
            ["alias", "from_provider", "to_provider"], registry=r)
        self.concurrency_limit = Gauge(
            "gateway_concurrency_limit", "AIMD 동시성 한도", ["provider"], registry=r)
        self.in_flight = Gauge(
            "gateway_in_flight", "진행 중인 요청 수", ["provider"], registry=r)
        self.circuit_state = Gauge(
            "gateway_circuit_state", "서킷 상태 (0=closed, 1=half_open, 2=open)",
            ["provider"], registry=r)

    def render(self) -> bytes:
        return generate_latest(self.registry)
