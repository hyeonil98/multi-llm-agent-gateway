"""OpenAI Chat Completions 형식을 그대로 쓰는 제공사의 공통 어댑터.

OpenAI(gpt.py)와 vLLM(vllm.py)은 형식이 같아서 변환이 거의 없다.
- 요청: 공통 형식 그대로 보내되 model 만 실제 모델 이름으로 바꾼다.
- 응답: 그대로 ChatResponse / ChatChunk 로 검증한다.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from gateway.providers import _http
from gateway.providers.base import Provider, ServerError
from gateway.schemas.openai import FINISH_REASONS, ChatChunk, ChatRequest, ChatResponse


def _normalize_finish_reasons(data: dict[str, Any]) -> None:
    """공통 형식에 없는 finish_reason(예: 구버전 function_call, vLLM 의 abort)을 맞춘다."""
    for choice in data.get("choices") or []:
        fr = choice.get("finish_reason")
        if fr is None or fr in FINISH_REASONS:
            continue
        choice["finish_reason"] = "tool_calls" if fr == "function_call" else "stop"


class OpenAICompatProvider(Provider):
    def __init__(
        self,
        name: str,
        *,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(name)
        self.base_url = base_url.rstrip("/")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        # transport 인자는 테스트에서 가짜 서버(httpx.MockTransport)를 꽂을 때 쓴다.
        self._client = httpx.AsyncClient(timeout=timeout, headers=headers, transport=transport)

    def build_body(self, request: ChatRequest, model: str) -> dict[str, Any]:
        body = request.model_dump(exclude_none=True)  # extra 필드(seed 등)도 함께 들어간다
        body["model"] = model
        return body

    async def chat(self, request: ChatRequest, model: str) -> ChatResponse:
        body = self.build_body(request, model)
        body["stream"] = False
        body.pop("stream_options", None)
        data = await _http.post_json(
            self._client, f"{self.base_url}/chat/completions",
            headers={}, body=body, provider=self.name,
        )
        _normalize_finish_reasons(data)
        return ChatResponse.model_validate(data)

    async def chat_stream(self, request: ChatRequest, model: str) -> AsyncIterator[ChatChunk]:
        body = self.build_body(request, model)
        body["stream"] = True
        async for data in _http.stream_sse(
            self._client, f"{self.base_url}/chat/completions",
            headers={}, body=body, provider=self.name,
        ):
            if data == "[DONE]":
                return
            try:
                payload = json.loads(data)
            except ValueError as e:
                raise ServerError("invalid SSE JSON", provider=self.name) from e
            if "error" in payload:  # 스트림 중간에 에러 객체를 보내는 서버가 있다
                raise ServerError(str(payload["error"]), provider=self.name)
            _normalize_finish_reasons(payload)
            yield ChatChunk.model_validate(payload)

    async def aclose(self) -> None:
        await self._client.aclose()
