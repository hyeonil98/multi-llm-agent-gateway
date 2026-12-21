"""게이트웨이 호출 클라이언트.

게이트웨이는 OpenAI 호환이라 공식 OpenAI SDK 의 base_url 만 바꿔서 쓴다.
응답 헤더(x-gateway-*)에서 실제로 답한 provider/model, 시도 기록, 비용을 읽어 실행 기록에 남긴다.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

import httpx
from openai import OpenAI


@dataclass
class Completion:
    text: str
    alias: str
    provider: str | None
    model: str | None
    attempts: str  # 예: "claude/x:rate_limited,gpt/y:success"
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float | None
    latency_s: float
    finish_reason: str | None

    @property
    def fell_back(self) -> bool:
        """첫 후보가 아닌 곳에서 답했는지."""
        return "," in self.attempts


class ChatClient(Protocol):
    def complete(self, alias: str, messages: list[dict[str, Any]], *,
                 temperature: float | None = None, max_tokens: int | None = None) -> Completion: ...


class GatewayClient:
    def __init__(self, base_url: str, api_key: str | None = None, *, timeout: float = 300,
                 http_client: httpx.Client | None = None) -> None:
        # 게이트웨이 인증을 안 켰으면 키는 아무 값이나 괜찮다 (SDK 가 빈 값을 허용하지 않아서 채움)
        self._sdk = OpenAI(base_url=base_url, api_key=api_key or "unused", timeout=timeout,
                           max_retries=0,  # 재시도는 게이트웨이의 폴백이 담당한다
                           http_client=http_client)

    def complete(self, alias: str, messages: list[dict[str, Any]], *,
                 temperature: float | None = None, max_tokens: int | None = None) -> Completion:
        kwargs: dict[str, Any] = {"model": alias, "messages": messages}
        if temperature is not None:
            kwargs["temperature"] = temperature
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        t0 = time.perf_counter()
        raw = self._sdk.chat.completions.with_raw_response.create(**kwargs)
        latency = time.perf_counter() - t0
        resp = raw.parse()
        h = raw.headers
        usage = resp.usage
        cost = h.get("x-gateway-cost-usd")
        choice = resp.choices[0]
        return Completion(
            text=choice.message.content or "",
            alias=alias,
            provider=h.get("x-gateway-provider"),
            model=h.get("x-gateway-model") or resp.model,
            attempts=h.get("x-gateway-attempts", ""),
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
            cost_usd=float(cost) if cost else None,
            latency_s=latency,
            finish_reason=choice.finish_reason,
        )
