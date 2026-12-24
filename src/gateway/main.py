"""앱 조립 (진입점).

설정 → provider 생성 → provider 마다 AIMD·서킷 브레이커 → 라우터 → 폴백 실행기 → FastAPI 앱

실행:
    uvicorn gateway.main:create_app --factory --env-file .env --port 8000
"""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from gateway.config import GatewayConfig, load_config, provider_options
from gateway.limits import BodyLimitMiddleware
from gateway.observability.cost import CostCalculator
from gateway.observability.logging import setup_logging
from gateway.observability.metrics import GatewayMetrics
from gateway.providers import create_provider
from gateway.resilience.aimd import AIMDLimiter
from gateway.resilience.circuit_breaker import STATE_VALUE, CircuitBreaker
from gateway.routing.fallback import FallbackExecutor, ProviderRuntime
from gateway.routing.router import Candidate, Router
from gateway.schemas.openai import ErrorDetail, ErrorResponse

log = logging.getLogger(__name__)


@dataclass
class Gateway:
    """요청 처리에 필요한 객체 묶음. app.state.gateway 로 꺼내 쓴다."""

    config: GatewayConfig
    runtimes: dict[str, ProviderRuntime]
    router: Router
    executor: FallbackExecutor
    metrics: GatewayMetrics
    cost: CostCalculator
    api_keys: frozenset[str]

    async def aclose(self) -> None:
        for rt in self.runtimes.values():
            await rt.provider.aclose()


def build_gateway(config: GatewayConfig, env: Mapping[str, str]) -> Gateway:
    metrics = GatewayMetrics()
    res = config.resilience
    runtimes: dict[str, ProviderRuntime] = {}

    for name, pcfg in config.providers.items():
        opts = provider_options(name, pcfg, env)
        if opts is None:
            continue
        if pcfg.type != "fake":
            opts.setdefault("timeout", res.timeout_seconds)
        provider = create_provider(name, pcfg.type, opts)

        # 지표 콜백에서 name 을 고정하려고 기본 인자로 묶는다 (루프 변수 지연 바인딩 방지)
        def on_limit(value: float, _n: str = name) -> None:
            metrics.concurrency_limit.labels(_n).set(value)

        def on_state(_old, new, _n: str = name) -> None:
            metrics.circuit_state.labels(_n).set(STATE_VALUE[new])
            log.warning("circuit %s: %s -> %s", _n, _old.value, new.value)

        a, b = res.aimd, res.circuit_breaker
        runtimes[name] = ProviderRuntime(
            provider=provider,
            limiter=AIMDLimiter(
                initial_limit=a.initial_limit, min_limit=a.min_limit, max_limit=a.max_limit,
                additive_increase=a.additive_increase,
                multiplicative_decrease=a.multiplicative_decrease, on_limit_change=on_limit,
            ),
            breaker=CircuitBreaker(
                failure_threshold=b.failure_threshold, open_seconds=b.open_seconds,
                half_open_max_calls=b.half_open_max_calls, on_state_change=on_state,
            ),
            drop_params=frozenset(pcfg.drop_params),
        )
        metrics.concurrency_limit.labels(name).set(a.initial_limit)
        metrics.circuit_state.labels(name).set(0)

    routes = {
        alias: [Candidate(t.provider, t.model, route.timeout_for(t)) for t in route.targets()]
        for alias, route in config.models.items()
    }
    router = Router(routes, available=runtimes.keys())
    executor = FallbackExecutor(
        runtimes,
        timeout_seconds=res.timeout_seconds,
        acquire_timeout_seconds=res.aimd.acquire_timeout_seconds,
        metrics=metrics,
    )
    keys_env = config.server.api_keys_env
    raw_keys = env.get(keys_env, "") if keys_env else ""
    api_keys = frozenset(k.strip() for k in raw_keys.split(",") if k.strip())
    return Gateway(config, runtimes, router, executor, metrics,
                   CostCalculator(config.pricing), api_keys)


def error_json(status: int, message: str, type_: str, code: str | None = None) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(message=message, type=type_, code=code))
    return JSONResponse(body.model_dump(), status_code=status)


def create_app(config: GatewayConfig | None = None, env: Mapping[str, str] | None = None) -> FastAPI:
    env = os.environ if env is None else env
    if config is None:
        config = load_config(env.get("GATEWAY_CONFIG", "config/gateway.yaml"))
    setup_logging(config.server.log_level)
    gateway = build_gateway(config, env)
    if not gateway.api_keys and gateway.runtimes:
        # 인증이 꺼진 채 외부에 노출되면 누구나 내 제공사 키로 LLM 을 호출할 수 있다
        log.warning("게이트웨이 인증이 꺼져 있음 (%s 비어 있음). 127.0.0.1 밖으로 노출하지 말 것",
                    config.server.api_keys_env or "server.api_keys_env 미설정")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        log.info("gateway started: providers=%s models=%s",
                 list(gateway.runtimes), gateway.router.aliases)
        yield
        await gateway.aclose()

    app = FastAPI(title="multi-llm-agent-gateway", lifespan=lifespan)
    app.state.gateway = gateway

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_req: Request, exc: RequestValidationError) -> JSONResponse:
        # FastAPI 기본 422 형식 대신 OpenAI 에러 형식으로 돌려준다
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []) if x != "body")
        return error_json(400, f"{loc}: {first.get('msg', 'invalid request')}",
                          "invalid_request_error")

    # 나중에 더한 미들웨어가 바깥이다. 인증을 바깥에 둬서 키 없는 요청은 본문을 읽지 않고 거절한다
    app.add_middleware(BodyLimitMiddleware, max_bytes=config.server.max_body_bytes)

    @app.middleware("http")
    async def _auth(request: Request, call_next):
        # GATEWAY_API_KEYS 가 설정돼 있을 때만 키를 요구한다. /healthz 는 생존 확인용이라 항상 연다.
        # 잠글 경로를 나열하면 새 경로(/docs 등)를 빠뜨리기 쉬워서, 열어 둘 경로만 정한다
        path = request.url.path
        locked = path != "/healthz" if config.server.protect_ops else path.startswith("/v1/")
        if gateway.api_keys and locked:
            auth = request.headers.get("authorization", "")
            key = auth.removeprefix("Bearer ").strip()
            if key not in gateway.api_keys:
                return error_json(401, "invalid gateway api key", "authentication_error",
                                  "invalid_api_key")
        return await call_next(request)

    from gateway.api import chat, health, models

    app.include_router(chat.router)
    app.include_router(models.router)
    app.include_router(health.router)
    return app
