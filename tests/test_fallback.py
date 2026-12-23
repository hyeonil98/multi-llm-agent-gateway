"""폴백: 429/5xx 에서 다음 후보로, 400 에서 중단, 서킷 OPEN 건너뛰기, 스트리밍 정책."""

import asyncio

import pytest

from gateway.providers.base import BadRequest, BillingError, ModelNotFound, Provider, RateLimited, ServerError
from gateway.providers.fake import FakeProvider
from gateway.resilience.aimd import AIMDLimiter
from gateway.resilience.circuit_breaker import CircuitBreaker, State
from gateway.routing.fallback import AllCandidatesFailed, FallbackExecutor, ProviderRuntime
from gateway.routing.router import Candidate
from gateway.schemas.openai import ChatChunk, ChatRequest, ChunkChoice, Delta

REQ = ChatRequest.model_validate({"model": "a", "messages": [{"role": "user", "content": "hi"}]})


class Failing(Provider):
    """정해진 에러를 던지는 provider. stream_after 개 청크를 보낸 뒤 실패하게 할 수도 있다."""

    def __init__(self, name, exc, stream_after=0):
        super().__init__(name)
        self.exc = exc
        self.stream_after = stream_after
        self.calls = 0

    async def chat(self, request, model):
        self.calls += 1
        raise self.exc

    async def chat_stream(self, request, model):
        self.calls += 1
        for i in range(self.stream_after):
            yield ChatChunk(id="x", model=model, choices=[ChunkChoice(delta=Delta(content=str(i)))])
        raise self.exc


class Hanging(Provider):
    async def chat(self, request, model):
        await asyncio.sleep(10)

    async def chat_stream(self, request, model):
        await asyncio.sleep(10)
        yield  # pragma: no cover


def runtime(p, threshold=2):
    return ProviderRuntime(p, AIMDLimiter(initial_limit=2, max_limit=4),
                           CircuitBreaker(failure_threshold=threshold, open_seconds=60))


def executor(*providers, timeout=1.0):
    rts = {p.name: runtime(p) for p in providers}
    return FallbackExecutor(rts, timeout_seconds=timeout, acquire_timeout_seconds=0.05), rts


def cands(*names):
    return [Candidate(n, f"{n}-model") for n in names]


async def test_falls_back_on_rate_limit():
    a = Failing("a", RateLimited("slow", provider="a"))
    b = FakeProvider("b", latency_ms=0)
    ex, rts = executor(a, b)
    resp, c, log = await ex.chat(REQ, cands("a", "b"))
    assert c.provider == "b"
    assert [x.outcome for x in log.attempts] == ["rate_limited", "success"]
    assert rts["a"].limiter.limit == 1  # 429 → AIMD 감소
    assert rts["a"].limiter.in_flight == 0


async def test_bad_request_stops_without_fallback():
    a = Failing("a", BadRequest("bad", provider="a"))
    b = FakeProvider("b", latency_ms=0)
    ex, rts = executor(a, b)
    with pytest.raises(AllCandidatesFailed) as ei:
        await ex.chat(REQ, cands("a", "b"))
    assert isinstance(ei.value.last_error, BadRequest)
    assert b.calls == 0
    assert rts["a"].breaker.state is State.CLOSED  # 400 은 서킷 실패가 아님


async def test_model_not_found_falls_back():
    a = Failing("a", ModelNotFound("model gone", provider="a", status_code=404))
    b = FakeProvider("b", latency_ms=0)
    ex, rts = executor(a, b)
    resp, c, log = await ex.chat(REQ, cands("a", "b"))
    assert c.provider == "b"
    assert [x.outcome for x in log.attempts] == ["model_not_found", "success"]
    assert rts["a"].breaker.state is State.CLOSED  # 제공사 장애가 아니므로 서킷에 안 셈
    assert rts["a"].limiter.limit == 2  # 과부하 신호도 아님 → AIMD 그대로


async def test_model_not_found_everywhere_returns_404():
    a = Failing("a", ModelNotFound("gone", provider="a", status_code=404))
    b = Failing("b", ModelNotFound("gone", provider="b", status_code=404))
    ex, _ = executor(a, b)
    with pytest.raises(AllCandidatesFailed) as ei:
        await ex.chat(REQ, cands("a", "b"))
    assert ei.value.last_error.http_status == 404
    assert b.calls == 1


async def test_model_not_found_falls_back_in_stream():
    a = Failing("a", ModelNotFound("gone", provider="a", status_code=404))
    b = FakeProvider("b", latency_ms=0)
    ex, _ = executor(a, b)
    stream, c, log, _ = await ex.open_stream(REQ, cands("a", "b"))
    chunks = [ch async for ch in stream]
    assert c.provider == "b" and chunks
    assert log.attempts[0].outcome == "model_not_found"


def out_of_credit(name):
    return Failing(name, BillingError("Your credit balance is too low", provider=name, status_code=402))


async def test_billing_error_falls_back():
    a = out_of_credit("a")
    b = FakeProvider("b", latency_ms=0)
    ex, rts = executor(a, b)
    for _ in range(3):  # 서킷 기준(2회)을 넘겨도 열리지 않아야 한다
        _, c, log = await ex.chat(REQ, cands("a", "b"))
        assert c.provider == "b"
        assert [x.outcome for x in log.attempts] == ["billing_error", "success"]
    assert rts["a"].breaker.state is State.CLOSED
    assert rts["a"].limiter.limit == 2  # 과부하가 아니므로 AIMD 그대로


async def test_billing_error_falls_back_in_stream():
    ex, _ = executor(out_of_credit("a"), FakeProvider("b", latency_ms=0))
    stream, c, log, _ = await ex.open_stream(REQ, cands("a", "b"))
    assert [ch async for ch in stream]
    assert c.provider == "b"
    assert log.attempts[0].outcome == "billing_error"


async def test_billing_error_everywhere_returns_402():
    ex, _ = executor(out_of_credit("a"), out_of_credit("b"))
    with pytest.raises(AllCandidatesFailed) as ei:
        await ex.chat(REQ, cands("a", "b"))
    assert ei.value.last_error.http_status == 402


async def test_open_circuit_is_skipped():
    a = Failing("a", ServerError("down", provider="a"))
    b = FakeProvider("b", latency_ms=0)
    ex, rts = executor(a, b)
    for _ in range(2):
        await ex.chat(REQ, cands("a", "b"))
    assert rts["a"].breaker.state is State.OPEN
    _, _, log = await ex.chat(REQ, cands("a", "b"))
    assert log.attempts[0].outcome == "circuit_open"
    assert a.calls == 2  # OPEN 이후로는 호출하지 않음


async def test_timeout_becomes_provider_timeout():
    ex, rts = executor(Hanging("a"), FakeProvider("b", latency_ms=0), timeout=0.05)
    _, c, log = await ex.chat(REQ, cands("a", "b"))
    assert log.attempts[0].outcome == "timeout"
    assert c.provider == "b"


async def test_adapter_bug_is_server_error():
    ex, _ = executor(Failing("a", KeyError("oops")), FakeProvider("b", latency_ms=0))
    _, c, log = await ex.chat(REQ, cands("a", "b"))
    assert log.attempts[0].outcome == "server_error" and c.provider == "b"


async def test_all_failed_keeps_last_error():
    ex, _ = executor(Failing("a", ServerError("x", provider="a")),
                     Failing("b", RateLimited("y", provider="b")))
    with pytest.raises(AllCandidatesFailed) as ei:
        await ex.chat(REQ, cands("a", "b"))
    assert isinstance(ei.value.last_error, RateLimited)


async def test_concurrency_full_skips_to_next():
    slow = FakeProvider("a", latency_ms=200)
    fast = FakeProvider("b", latency_ms=0)
    ex, rts = executor(slow, fast)
    rts["a"].limiter = AIMDLimiter(initial_limit=1, min_limit=1, max_limit=1)
    first = asyncio.create_task(ex.chat(REQ, cands("a", "b")))
    await asyncio.sleep(0.01)
    _, c, log = await ex.chat(REQ, cands("a", "b"))
    assert log.attempts[0].outcome == "concurrency_full" and c.provider == "b"
    await first


async def test_stream_falls_back_before_first_chunk():
    a = Failing("a", RateLimited("slow", provider="a"), stream_after=0)
    b = FakeProvider("b", latency_ms=0, reply="x y")
    ex, _ = executor(a, b)
    stream, c, log, ttft = await ex.open_stream(REQ, cands("a", "b"))
    chunks = [ch async for ch in stream]
    assert c.provider == "b" and len(chunks) >= 3 and ttft >= 0
    assert [x.outcome for x in log.attempts] == ["rate_limited", "success"]


async def test_stream_error_after_first_chunk_does_not_fall_back():
    a = Failing("a", ServerError("cut", provider="a"), stream_after=2)
    b = FakeProvider("b", latency_ms=0)
    ex, rts = executor(a, b)
    stream, c, log, _ = await ex.open_stream(REQ, cands("a", "b"))
    got = []
    with pytest.raises(ServerError):
        async for ch in stream:
            got.append(ch)
    assert len(got) == 2 and b.calls == 0
    assert log.attempts[-1].outcome == "server_error"
    assert rts["a"].limiter.in_flight == 0


async def test_stream_client_disconnect_releases_slot():
    b = FakeProvider("b", latency_ms=0, reply="a b c d")
    ex, rts = executor(b)
    stream, _, log, _ = await ex.open_stream(REQ, cands("b"))
    await stream.__anext__()
    await stream.aclose()  # 클라이언트가 중간에 끊음
    assert rts["b"].limiter.in_flight == 0
    assert log.attempts[-1].outcome == "cancelled"
    assert rts["b"].breaker.state is State.CLOSED


async def test_candidate_timeout_overrides_global():
    # 전역 10초여도 후보 timeout 0.05초에 포기하고 다음 후보로 넘어간다
    a = Hanging("a")
    b = FakeProvider("b", latency_ms=0)
    ex, _ = executor(a, b, timeout=10.0)
    started = asyncio.get_running_loop().time()
    _, c, log = await ex.chat(REQ, [Candidate("a", "a-model", 0.05), Candidate("b", "b-model")])
    assert c.provider == "b"
    assert [x.outcome for x in log.attempts] == ["timeout", "success"]
    assert asyncio.get_running_loop().time() - started < 1.0


async def test_candidate_timeout_applies_to_stream_first_chunk():
    a = Hanging("a")
    b = FakeProvider("b", latency_ms=0)
    ex, _ = executor(a, b, timeout=10.0)
    stream, c, log, _ = await ex.open_stream(REQ, [Candidate("a", "a-model", 0.05), Candidate("b", "b-model")])
    assert [ch async for ch in stream]
    assert c.provider == "b" and log.attempts[0].outcome == "timeout"


class Recording(Provider):
    """받은 요청을 기록하고, fail 이 있으면 그 에러를 던진다."""

    def __init__(self, name, fail=None):
        super().__init__(name)
        self.fail = fail
        self.seen: list[ChatRequest] = []

    async def chat(self, request, model):
        self.seen.append(request)
        if self.fail:
            raise self.fail
        return await FakeProvider(self.name, latency_ms=0).chat(request, model)

    async def chat_stream(self, request, model):
        self.seen.append(request)
        async for chunk in FakeProvider(self.name, latency_ms=0).chat_stream(request, model):
            yield chunk


SAMPLED = ChatRequest.model_validate({"model": "a", "messages": [{"role": "user", "content": "hi"}],
                                      "temperature": 0.2, "top_p": 0.9, "seed": 7})


async def test_drop_params_only_for_that_provider():
    # a 는 temperature 를 받지 않는 제공사. a 가 실패해 b 로 넘어가면 b 는 원래 값을 받아야 한다
    a = Recording("a", fail=ServerError("down", provider="a"))
    b = Recording("b")
    ex, rts = executor(a, b)
    rts["a"].drop_params = frozenset({"temperature"})
    await ex.chat(SAMPLED, cands("a", "b"))
    assert a.seen[0].temperature is None and a.seen[0].top_p == 0.9
    assert a.seen[0].model_extra["seed"] == 7  # 다른 필드는 그대로
    assert b.seen[0].temperature == 0.2
    assert SAMPLED.temperature == 0.2  # 원본은 바뀌지 않음


async def test_drop_params_in_stream():
    a = Recording("a")
    ex, rts = executor(a)
    rts["a"].drop_params = frozenset({"temperature", "top_p"})
    stream, _, _, _ = await ex.open_stream(SAMPLED, cands("a"))
    assert [ch async for ch in stream]
    assert a.seen[0].temperature is None and a.seen[0].top_p is None
