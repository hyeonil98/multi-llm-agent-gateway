"""가짜 제공사: 용량 초과 시 429, 에러율."""

import asyncio

import pytest

from gateway.providers.base import RateLimited, ServerError
from gateway.providers.fake import FakeProvider
from gateway.schemas.openai import ChatRequest

REQ = ChatRequest.model_validate({"model": "m", "messages": [{"role": "user", "content": "hi"}]})


async def test_capacity_exceeded_returns_429():
    p = FakeProvider("f", latency_ms=30, capacity=2)
    results = await asyncio.gather(*(p.chat(REQ, "m") for _ in range(5)), return_exceptions=True)
    limited = [r for r in results if isinstance(r, RateLimited)]
    assert len(limited) == 3
    assert p.max_in_flight == 2


async def test_error_rate_one_always_fails():
    p = FakeProvider("f", latency_ms=0, error_rate=1.0)
    with pytest.raises(ServerError):
        await p.chat(REQ, "m")


async def test_stream_with_usage():
    req = ChatRequest.model_validate({"model": "m", "stream": True,
                                      "stream_options": {"include_usage": True},
                                      "messages": [{"role": "user", "content": "hi"}]})
    chunks = [c async for c in FakeProvider("f", latency_ms=0, reply="a b").chat_stream(req, "m")]
    assert chunks[-1].usage is not None
