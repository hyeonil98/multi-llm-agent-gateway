"""POST /v1/chat/completions

흐름: 요청 검증 → 별칭으로 후보 목록 → 폴백 실행 → 응답 (+ 지표, 비용, 로그)

응답 본문은 OpenAI 형식 그대로 두고, 게이트웨이 정보는 헤더로 보낸다.
- x-gateway-provider / x-gateway-model : 실제로 답한 곳
- x-gateway-attempts : 시도 기록 (예: claude/x:rate_limited,gpt/y:success)
- x-gateway-cost-usd : 이 요청의 비용 (가격표에 있을 때만, 스트리밍 제외)
- x-request-id
본문에 필드를 더하면 엄격한 클라이언트가 깨질 수 있어서다.

응답 본문의 model 에는 별칭이 아니라 실제로 답한 모델 이름이 들어간다.
(폴백이 일어났다는 사실을 클라이언트가 본문만 봐도 알 수 있게)
"""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from gateway.observability.logging import log_request
from gateway.providers.base import ProviderError
from gateway.routing.fallback import AllCandidatesFailed, AttemptLog
from gateway.routing.router import Candidate, UnknownModel
from gateway.schemas.openai import (
    SSE_DONE,
    ChatRequest,
    ErrorDetail,
    ErrorResponse,
    StreamOptions,
    Usage,
)

router = APIRouter()


def _headers(request_id: str, c: Candidate | None, log_: AttemptLog) -> dict[str, str]:
    h = {"x-request-id": request_id, "x-gateway-attempts": log_.summary()}
    if c:
        h["x-gateway-provider"] = c.provider
        h["x-gateway-model"] = c.model
    return h


def _failure_response(request_id: str, alias: str, exc: AllCandidatesFailed, gw,
                      started: float) -> JSONResponse:
    err = exc.last_error
    if err is None:
        status, body = 503, ErrorResponse(error=ErrorDetail(
            message="no provider available (all circuits open or concurrency full)",
            type="service_unavailable", code="no_available_provider"))
    else:
        status, body = err.http_status, ErrorResponse(error=ErrorDetail(
            message=f"{err.provider}: {err.message}", type=err.error_type,
            code=str(err.status_code) if err.status_code else None))
    gw.metrics.requests.labels(alias, "", "", "error").inc()
    log_request({"request_id": request_id, "alias": alias, "status": "error", "http_status": status,
                 "attempts": exc.log.summary(), "latency_s": round(time.perf_counter() - started, 4)})
    return JSONResponse(body.model_dump(exclude_none=True), status_code=status,
                        headers=_headers(request_id, None, exc.log))


def _account(gw, alias: str, c: Candidate, log_: AttemptLog, usage: Usage | None,
             started: float, request_id: str, status: str, extra: dict | None = None) -> float | None:
    """요청 하나가 끝났을 때의 지표·비용·로그. 계산한 비용(USD, 모르면 None)을 돌려준다."""
    latency = time.perf_counter() - started
    m = gw.metrics
    m.requests.labels(alias, c.provider, c.model, status).inc()
    m.request_latency.labels(alias, c.provider, c.model).observe(latency)
    first = next((a for a in log_.attempts), None)
    if first and first.candidate != c:
        m.fallbacks.labels(alias, first.candidate.provider, c.provider).inc()
    cost = gw.cost.cost_usd(c.provider, c.model, usage)
    if usage:
        m.tokens.labels(c.provider, c.model, "input").inc(usage.prompt_tokens)
        m.tokens.labels(c.provider, c.model, "output").inc(usage.completion_tokens)
    if cost is None:
        m.cost_unknown.labels(c.provider, c.model).inc()
    else:
        m.cost.labels(c.provider, c.model).inc(cost)
    log_request({
        "request_id": request_id, "alias": alias, "provider": c.provider, "model": c.model,
        "status": status, "attempts": log_.summary(), "latency_s": round(latency, 4),
        "prompt_tokens": usage.prompt_tokens if usage else None,
        "completion_tokens": usage.completion_tokens if usage else None,
        "cost_usd": cost, **(extra or {}),
    })
    return cost


def _limit_output(body: ChatRequest, cap: int | None) -> tuple[ChatRequest, str | None]:
    """출력 상한을 적용한 요청과, 거절해야 하면 그 이유. 몰래 줄이면 답이 잘린 이유를 알 수 없어서 거절한다."""
    if cap is None:
        return body, None
    # n 은 답을 여러 개 만들어 출력 비용을 n 배로 만든다. 상한을 둔 곳에서는 막는다
    if (body.model_extra or {}).get("n") not in (None, 1):
        return body, "n must be 1 on this gateway"
    asked = max((v for v in (body.max_tokens, body.max_completion_tokens) if v is not None), default=None)
    if asked is None:
        return body.model_copy(update={"max_tokens": cap}), None
    if asked > cap:
        return body, f"max_tokens {asked} exceeds the gateway limit {cap}"
    return body, None


@router.post("/v1/chat/completions")
async def chat_completions(body: ChatRequest, request: Request):
    gw = request.app.state.gateway
    request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
    started = time.perf_counter()
    alias = body.model

    try:
        candidates = gw.router.candidates(alias)
    except UnknownModel:
        return JSONResponse(ErrorResponse(error=ErrorDetail(
            message=f"model '{alias}' does not exist. available: {gw.router.aliases}",
            type="invalid_request_error", code="model_not_found")).model_dump(exclude_none=True),
            status_code=404)

    body, refused = _limit_output(body, gw.config.server.max_output_tokens)
    if refused:
        return JSONResponse(ErrorResponse(error=ErrorDetail(
            message=refused, type="invalid_request_error", code="output_limit_exceeded",
        )).model_dump(exclude_none=True), status_code=400)

    if not body.stream:
        try:
            resp, c, log_ = await gw.executor.chat(body, candidates)
        except AllCandidatesFailed as e:
            return _failure_response(request_id, alias, e, gw, started)
        cost = _account(gw, alias, c, log_, resp.usage, started, request_id, "success")
        headers = _headers(request_id, c, log_)
        if cost is not None:
            headers["x-gateway-cost-usd"] = f"{cost:.8f}"
        return JSONResponse(resp.model_dump(exclude_none=True), headers=headers)

    # ---- 스트리밍 ----
    # 비용 집계를 위해 클라이언트가 요청하지 않아도 제공사에는 usage 를 요청하고,
    # 클라이언트가 원하지 않았다면 usage 청크는 내보내지 않는다.
    client_wants_usage = body.wants_stream_usage()
    upstream = body.model_copy(update={"stream_options": StreamOptions(include_usage=True)})

    try:
        stream, c, log_, ttft = await gw.executor.open_stream(upstream, candidates)
    except AllCandidatesFailed as e:
        return _failure_response(request_id, alias, e, gw, started)
    gw.metrics.ttft.labels(alias, c.provider, c.model).observe(ttft)

    async def sse() -> AsyncIterator[str]:
        usage: Usage | None = None
        status = "success"
        try:
            async for chunk in stream:
                if chunk.usage is not None:
                    usage = chunk.usage
                    if not chunk.choices and not client_wants_usage:
                        continue
                yield chunk.to_sse()
        except ProviderError as err:
            # 이미 글자가 나간 뒤라 폴백하지 않고, 스트림 안에 에러를 보내고 끝낸다
            status = "error"
            yield "data: " + ErrorResponse(error=ErrorDetail(
                message=f"{err.provider}: stream interrupted: {err.message}",
                type=err.error_type)).model_dump_json(exclude_none=True) + "\n\n"
        finally:
            _account(gw, alias, c, log_, usage, started, request_id, status,
                     {"ttft_s": round(ttft, 4), "stream": True})
        yield SSE_DONE

    return StreamingResponse(sse(), media_type="text/event-stream",
                             headers={**_headers(request_id, c, log_), "cache-control": "no-cache"})
