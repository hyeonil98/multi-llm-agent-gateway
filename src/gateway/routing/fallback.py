"""폴백 체인 실행.

후보를 순서대로 시도한다. 한 후보를 시도하는 과정은 항상 같다.

    1. 서킷 브레이커가 막고 있으면 건너뜀            (outcome = circuit_open)
    2. AIMD 슬롯을 기다림. 시간 안에 못 얻으면 건너뜀 (outcome = concurrency_full)
    3. 호출 (후보의 timeout_seconds, 없으면 전역 값 안에. 스트리밍은 첫 청크까지)
    4. 결과를 AIMD 와 서킷에 알림
       - 성공 → 끝
       - ProviderError.fallback_ok 가 False (예: 400) → 바로 실패로 끝냄
       - 그 외 → 다음 후보 (404 모델 없음도 그 제공사만의 문제라 다음 후보로 넘어간다)

스트리밍은 **첫 청크를 받은 뒤에는 폴백하지 않는다.** 클라이언트에게 이미 글자가 나간 상태에서
다른 모델 답으로 갈아타면 앞뒤가 다른 답이 섞이기 때문이다. 이때는 스트림 안에 에러를 보내고 끝낸다.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field

from gateway.observability.metrics import GatewayMetrics
from gateway.providers.base import (
    AuthError,
    BadRequest,
    BillingError,
    ModelNotFound,
    Provider,
    ProviderError,
    ProviderTimeout,
    RateLimited,
    ServerError,
)
from gateway.resilience.aimd import AIMDLimiter, Lease
from gateway.resilience.circuit_breaker import CircuitBreaker
from gateway.routing.router import Candidate
from gateway.schemas.openai import ChatChunk, ChatRequest, ChatResponse

log = logging.getLogger(__name__)


@dataclass
class ProviderRuntime:
    """provider 하나와 그 provider 전용 AIMD·서킷 브레이커 묶음."""

    provider: Provider
    limiter: AIMDLimiter
    breaker: CircuitBreaker
    # 이 provider 로 보낼 때 요청에서 뺄 필드 (설정의 drop_params)
    drop_params: frozenset[str] = frozenset()

    def prepare(self, request: ChatRequest) -> ChatRequest:
        """drop_params 에 있는 필드를 None 으로 바꾼 사본. 원본은 다음 후보가 그대로 쓴다."""
        drop = {p: None for p in self.drop_params if getattr(request, p, None) is not None}
        return request.model_copy(update=drop) if drop else request


@dataclass
class Attempt:
    candidate: Candidate
    # success, rate_limited, timeout, server_error, auth_error, bad_request,
    # circuit_open, concurrency_full, cancelled
    outcome: str
    latency: float = 0.0
    error: str | None = None


@dataclass
class AttemptLog:
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def tried(self) -> int:
        """실제로 호출까지 간 시도 수 (건너뛴 것 제외)."""
        return sum(a.outcome not in ("circuit_open", "concurrency_full") for a in self.attempts)

    def summary(self) -> str:
        """응답 헤더용: 'claude/x:rate_limited,gpt/y:success'"""
        return ",".join(f"{a.candidate}:{a.outcome}" for a in self.attempts)


class AllCandidatesFailed(Exception):
    def __init__(self, log_: AttemptLog, last_error: ProviderError | None) -> None:
        super().__init__("all candidates failed")
        self.log = log_
        self.last_error = last_error  # None 이면 전부 건너뛰어서 한 번도 호출 못 함


def outcome_of(err: ProviderError) -> str:
    if isinstance(err, RateLimited):
        return "rate_limited"
    if isinstance(err, ProviderTimeout):
        return "timeout"
    if isinstance(err, AuthError):
        return "auth_error"
    if isinstance(err, BillingError):
        return "billing_error"
    if isinstance(err, BadRequest):
        return "bad_request"
    if isinstance(err, ModelNotFound):
        return "model_not_found"
    return "server_error"


class FallbackExecutor:
    def __init__(
        self,
        runtimes: Mapping[str, ProviderRuntime],
        *,
        timeout_seconds: float,
        acquire_timeout_seconds: float,
        metrics: GatewayMetrics | None = None,
    ) -> None:
        self.runtimes = runtimes
        self.timeout_seconds = timeout_seconds
        self.acquire_timeout_seconds = acquire_timeout_seconds
        self.metrics = metrics

    # ------------------------------------------------------------------ 공통 단계

    async def _enter(self, c: Candidate, log_: AttemptLog) -> tuple[ProviderRuntime, Lease] | None:
        """1~2단계: 서킷과 AIMD 를 통과하면 (runtime, lease), 아니면 None."""
        rt = self.runtimes[c.provider]
        if not rt.breaker.allow():
            self._record(log_, Attempt(c, "circuit_open"))
            return None
        lease = await rt.limiter.acquire(self.acquire_timeout_seconds)
        if lease is None:
            rt.breaker.record_ignored()  # HALF_OPEN 시험 슬롯을 잡았다면 반납
            self._record(log_, Attempt(c, "concurrency_full"))
            return None
        self._gauge_in_flight(c.provider, rt)
        return rt, lease

    def _finish(self, c: Candidate, rt: ProviderRuntime, lease: Lease, started: float,
                log_: AttemptLog, err: ProviderError | None, *, cancelled: bool = False) -> None:
        """4단계: 결과를 AIMD·서킷·지표에 알린다. 시도 하나당 정확히 한 번 불려야 한다."""
        latency = time.perf_counter() - started
        if cancelled:
            # 클라이언트가 끊은 것. 제공사 상태와 무관하므로 아무 쪽에도 반영하지 않는다
            rt.limiter.release(lease, "ignore")
            rt.breaker.record_ignored()
            self._record(log_, Attempt(c, "cancelled", latency))
        elif err is None:
            rt.limiter.release(lease, "success")
            rt.breaker.record_success()
            self._record(log_, Attempt(c, "success", latency))
        else:
            rt.limiter.release(lease, "overload" if err.overload else "ignore")
            if err.breaker_failure:
                rt.breaker.record_failure()
            else:
                rt.breaker.record_ignored()
            self._record(log_, Attempt(c, outcome_of(err), latency, err.message[:300]))
            log.info("attempt failed: %s %s", c, repr(err))
        self._gauge_in_flight(c.provider, rt)

    def _timeout(self, c: Candidate) -> float:
        return c.timeout_seconds if c.timeout_seconds is not None else self.timeout_seconds

    @staticmethod
    def _as_provider_error(e: BaseException, provider: str) -> ProviderError:
        if isinstance(e, ProviderError):
            return e
        if isinstance(e, TimeoutError):
            return ProviderTimeout("gateway timeout waiting for provider", provider=provider)
        # 어댑터 버그(KeyError 등)도 그 제공사의 실패로 보고 다음 후보로 넘어간다
        return ServerError(f"adapter error: {e!r}", provider=provider)

    # ------------------------------------------------------------------ 일반 호출

    async def chat(
        self, request: ChatRequest, candidates: list[Candidate],
    ) -> tuple[ChatResponse, Candidate, AttemptLog]:
        log_ = AttemptLog()
        last: ProviderError | None = None
        for c in candidates:
            entered = await self._enter(c, log_)
            if entered is None:
                continue
            rt, lease = entered
            started = time.perf_counter()
            try:
                resp = await asyncio.wait_for(rt.provider.chat(rt.prepare(request), c.model), self._timeout(c))
            except asyncio.CancelledError:
                self._finish(c, rt, lease, started, log_, None, cancelled=True)
                raise
            except Exception as e:  # noqa: BLE001 - 모든 실패를 분류해서 다룬다
                err = self._as_provider_error(e, c.provider)
                self._finish(c, rt, lease, started, log_, err)
                if not err.fallback_ok:
                    raise AllCandidatesFailed(log_, err) from e
                last = err
                continue
            self._finish(c, rt, lease, started, log_, None)
            return resp, c, log_
        raise AllCandidatesFailed(log_, last)

    # ------------------------------------------------------------------ 스트리밍

    async def open_stream(
        self, request: ChatRequest, candidates: list[Candidate],
    ) -> tuple[AsyncIterator[ChatChunk], Candidate, AttemptLog, float]:
        """첫 청크를 받을 때까지 폴백한다.

        돌려주는 값: (첫 청크부터 끝까지 내보내는 스트림, 성공한 후보, 시도 기록, 첫 청크까지 걸린 초)
        스트림 도중 실패하면 ProviderError 가 그대로 올라온다 (폴백하지 않음).
        """
        log_ = AttemptLog()
        last: ProviderError | None = None
        for c in candidates:
            entered = await self._enter(c, log_)
            if entered is None:
                continue
            rt, lease = entered
            started = time.perf_counter()
            gen = rt.provider.chat_stream(rt.prepare(request), c.model)
            try:
                first = await asyncio.wait_for(gen.__anext__(), self._timeout(c))
            except asyncio.CancelledError:
                await _aclose(gen)
                self._finish(c, rt, lease, started, log_, None, cancelled=True)
                raise
            except Exception as e:  # noqa: BLE001
                await _aclose(gen)
                if isinstance(e, StopAsyncIteration):
                    e = ServerError("empty stream", provider=c.provider)
                err = self._as_provider_error(e, c.provider)
                self._finish(c, rt, lease, started, log_, err)
                if not err.fallback_ok:
                    raise AllCandidatesFailed(log_, err) from e
                last = err
                continue
            ttft = time.perf_counter() - started
            return self._rest(gen, first, c, rt, lease, started, log_), c, log_, ttft
        raise AllCandidatesFailed(log_, last)

    async def _rest(self, gen: AsyncIterator[ChatChunk], first: ChatChunk, c: Candidate,
                    rt: ProviderRuntime, lease: Lease, started: float,
                    log_: AttemptLog) -> AsyncIterator[ChatChunk]:
        """첫 청크 이후를 흘려보내고, 끝나는 방식에 따라 결과를 한 번만 기록한다."""
        done = False
        try:
            yield first
            async for chunk in gen:
                yield chunk
            self._finish(c, rt, lease, started, log_, None)
            done = True
        except (asyncio.CancelledError, GeneratorExit):
            self._finish(c, rt, lease, started, log_, None, cancelled=True)
            done = True
            raise
        except Exception as e:
            err = self._as_provider_error(e, c.provider)
            self._finish(c, rt, lease, started, log_, err)
            done = True
            raise err from e
        finally:
            if not done:  # 예상 못 한 경로로 끝나도 슬롯이 새지 않게
                self._finish(c, rt, lease, started, log_, None, cancelled=True)
            await _aclose(gen)

    # ------------------------------------------------------------------ 지표

    def _record(self, log_: AttemptLog, attempt: Attempt) -> None:
        log_.attempts.append(attempt)
        if self.metrics:
            c = attempt.candidate
            self.metrics.attempts.labels(c.provider, c.model, attempt.outcome).inc()
            if attempt.outcome not in ("circuit_open", "concurrency_full"):
                self.metrics.attempt_latency.labels(c.provider, c.model).observe(attempt.latency)

    def _gauge_in_flight(self, provider: str, rt: ProviderRuntime) -> None:
        if self.metrics:
            self.metrics.in_flight.labels(provider).set(rt.limiter.in_flight)


async def _aclose(gen: AsyncIterator[ChatChunk]) -> None:
    aclose = getattr(gen, "aclose", None)
    if aclose is not None:
        try:
            await aclose()
        except Exception:  # noqa: BLE001 - 정리 중 에러는 무시
            pass
