"""GET /healthz, /readyz, /metrics

- healthz : 프로세스가 살아 있는지 (항상 200)
- readyz  : 요청을 받을 수 있는지. 모든 provider 의 서킷이 OPEN 이면 503
- metrics : Prometheus 수집용
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST

from gateway.resilience.circuit_breaker import State

router = APIRouter()


@router.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(request: Request) -> JSONResponse:
    gw = request.app.state.gateway
    providers = {
        name: {
            "circuit": rt.breaker.state.value,
            "concurrency_limit": round(rt.limiter.limit, 2),
            "in_flight": rt.limiter.in_flight,
        }
        for name, rt in gw.runtimes.items()
    }
    ready = any(rt.breaker.state is not State.OPEN for rt in gw.runtimes.values())
    return JSONResponse({"ready": ready, "providers": providers}, status_code=200 if ready else 503)


@router.get("/metrics")
async def metrics(request: Request) -> Response:
    return Response(request.app.state.gateway.metrics.render(), media_type=CONTENT_TYPE_LATEST)
