"""테스트와 부하 측정용 가짜 제공사.

실제 API 를 부르지 않고, 지연과 에러를 설정값대로 만들어 낸다.
같은 조건을 몇 번이고 재현할 수 있어서 '고정 동시성 vs AIMD' 같은 비교에 쓴다.

- latency_ms / jitter_ms : 응답 지연 (평균, ±흔들림)
- capacity : 동시에 처리할 수 있는 요청 수. 넘으면 429 (실제 제공사의 rate limit 흉내)
- error_rate : 이 확률로 500
- timeout_rate : 이 확률로 타임아웃
"""

from __future__ import annotations

import asyncio
import random
import uuid
from collections.abc import AsyncIterator

from gateway.providers.base import Provider, ProviderTimeout, RateLimited, ServerError
from gateway.schemas.openai import (
    ChatChunk,
    ChatRequest,
    ChatResponse,
    Choice,
    ChunkChoice,
    Delta,
    Message,
    Usage,
)


class FakeProvider(Provider):
    def __init__(
        self,
        name: str,
        *,
        latency_ms: float = 50,
        jitter_ms: float = 0,
        capacity: int | None = None,
        error_rate: float = 0.0,
        timeout_rate: float = 0.0,
        reply: str = "fake reply",
        seed: int | None = None,
    ) -> None:
        super().__init__(name)
        self.latency_ms = latency_ms
        self.jitter_ms = jitter_ms
        self.capacity = capacity
        self.error_rate = error_rate
        self.timeout_rate = timeout_rate
        self.reply = reply
        self._rng = random.Random(seed)
        self.in_flight = 0
        self.max_in_flight = 0  # 측정용: 실제로 몰린 최대 동시 요청 수
        self.calls = 0

    async def _simulate(self) -> None:
        self.calls += 1
        if self.capacity is not None and self.in_flight >= self.capacity:
            # 실제 제공사처럼 짧게 거절한다
            await asyncio.sleep(0.005)
            raise RateLimited("fake capacity exceeded", provider=self.name, status_code=429)
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            delay = self.latency_ms + self._rng.uniform(-self.jitter_ms, self.jitter_ms)
            await asyncio.sleep(max(delay, 0) / 1000)
            r = self._rng.random()
            if r < self.timeout_rate:
                raise ProviderTimeout("fake timeout", provider=self.name)
            if r < self.timeout_rate + self.error_rate:
                raise ServerError("fake server error", provider=self.name, status_code=500)
        finally:
            self.in_flight -= 1

    @staticmethod
    def _usage(request: ChatRequest, text: str) -> Usage:
        # 토큰 수는 대충 글자 수 / 4 로 흉내 낸다
        prompt = sum(len(str(m.content or "")) for m in request.messages) // 4 + 1
        completion = len(text) // 4 + 1
        return Usage(prompt_tokens=prompt, completion_tokens=completion,
                     total_tokens=prompt + completion)

    async def chat(self, request: ChatRequest, model: str) -> ChatResponse:
        await self._simulate()
        return ChatResponse(
            model=model,
            choices=[Choice(message=Message(role="assistant", content=self.reply),
                            finish_reason="stop")],
            usage=self._usage(request, self.reply),
        )

    async def chat_stream(self, request: ChatRequest, model: str) -> AsyncIterator[ChatChunk]:
        await self._simulate()
        cid = f"chatcmpl-{uuid.uuid4().hex}"
        yield ChatChunk(id=cid, model=model,
                        choices=[ChunkChoice(delta=Delta(role="assistant", content=""))])
        for word in self.reply.split(" "):
            yield ChatChunk(id=cid, model=model,
                            choices=[ChunkChoice(delta=Delta(content=word + " "))])
        yield ChatChunk(id=cid, model=model,
                        choices=[ChunkChoice(delta=Delta(), finish_reason="stop")])
        if request.wants_stream_usage():
            yield ChatChunk(id=cid, model=model, choices=[],
                            usage=self._usage(request, self.reply))
