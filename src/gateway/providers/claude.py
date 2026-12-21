"""Anthropic Messages API 어댑터.

공통 형식(OpenAI) ↔ Anthropic 형식의 주요 차이
| 항목          | OpenAI                         | Anthropic                                   |
|---------------|--------------------------------|---------------------------------------------|
| system        | messages 안의 role=system      | 최상위 `system` 파라미터                    |
| 도구 호출     | assistant.tool_calls           | assistant content 의 `tool_use` 블록        |
| 도구 결과     | role=tool 메시지               | user content 의 `tool_result` 블록          |
| 인자          | JSON 문자열                    | dict (`input`)                              |
| max_tokens    | 선택                           | 필수 → 없으면 설정의 default_max_tokens      |
| temperature   | 0~2                            | 0~1 → 1 로 자른다                            |
| 종료 이유     | finish_reason                  | stop_reason (end_turn, max_tokens, tool_use) |
| 토큰          | prompt/completion_tokens       | input/output_tokens (+ 캐시 토큰)           |

참고: https://docs.anthropic.com/en/api/messages
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from gateway.providers import _http
from gateway.providers._convert import merge_same_role, parse_arguments, parse_data_url, text_of
from gateway.providers.base import Provider, ServerError
from gateway.schemas.openai import (
    ChatChunk,
    ChatRequest,
    ChatResponse,
    Choice,
    ChunkChoice,
    Delta,
    DeltaFunctionCall,
    DeltaToolCall,
    FinishReason,
    FunctionCall,
    Message,
    ToolCall,
    Usage,
)

DEFAULT_BASE_URL = "https://api.anthropic.com"
API_VERSION = "2023-06-01"

STOP_REASON_MAP: dict[str, FinishReason] = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "pause_turn": "stop",
    "max_tokens": "length",
    "tool_use": "tool_calls",
    "refusal": "content_filter",
}


def map_stop_reason(reason: str | None) -> FinishReason | None:
    if reason is None:
        return None
    return STOP_REASON_MAP.get(reason, "stop")


def usage_from_anthropic(u: dict[str, Any]) -> Usage:
    # input_tokens 에는 캐시에서 읽은 토큰이 빠져 있어서 더해야 실제 입력 크기가 된다.
    prompt = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) \
        + (u.get("cache_read_input_tokens") or 0)
    completion = u.get("output_tokens") or 0
    return Usage(prompt_tokens=prompt, completion_tokens=completion,
                 total_tokens=prompt + completion)


class ClaudeProvider(Provider):
    def __init__(
        self,
        name: str,
        *,
        api_key: str,
        base_url: str | None = None,
        default_max_tokens: int = 4096,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(name)
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.default_max_tokens = default_max_tokens
        self._client = httpx.AsyncClient(
            timeout=timeout,
            transport=transport,
            headers={"x-api-key": api_key, "anthropic-version": API_VERSION},
        )

    # ------------------------------------------------------------------ 요청 변환

    def _content_blocks(self, content: str | list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        if content is None:
            return []
        if isinstance(content, str):
            return [{"type": "text", "text": content}] if content else []
        blocks: list[dict[str, Any]] = []
        for part in content:
            kind = part.get("type")
            if kind == "text":
                blocks.append({"type": "text", "text": part.get("text", "")})
            elif kind == "image_url":
                url = (part.get("image_url") or {}).get("url", "")
                if url.startswith("data:"):
                    media_type, data = parse_data_url(url, provider=self.name)
                    source = {"type": "base64", "media_type": media_type, "data": data}
                else:
                    source = {"type": "url", "url": url}
                blocks.append({"type": "image", "source": source})
        return blocks

    def build_body(self, request: ChatRequest, model: str) -> dict[str, Any]:
        system_parts: list[str] = []
        messages: list[dict[str, Any]] = []
        for m in request.messages:
            if m.role == "system":
                system_parts.append(text_of(m.content))
            elif m.role == "user":
                messages.append({"role": "user", "content": self._content_blocks(m.content)})
            elif m.role == "assistant":
                blocks = self._content_blocks(m.content)
                for tc in m.tool_calls or []:
                    blocks.append({
                        "type": "tool_use",
                        "id": tc.id,
                        "name": tc.function.name,
                        "input": parse_arguments(tc.function.arguments, provider=self.name),
                    })
                messages.append({"role": "assistant", "content": blocks})
            elif m.role == "tool":
                messages.append({"role": "user", "content": [{
                    "type": "tool_result",
                    "tool_use_id": m.tool_call_id or "",
                    "content": text_of(m.content),
                }]})

        body: dict[str, Any] = {
            "model": model,
            "messages": merge_same_role(messages, parts_key="content"),
            "max_tokens": request.output_token_limit() or self.default_max_tokens,
        }
        if system_parts:
            body["system"] = "\n\n".join(system_parts)
        if request.temperature is not None:
            body["temperature"] = min(request.temperature, 1.0)
        if request.top_p is not None:
            body["top_p"] = request.top_p
        if request.stop:
            body["stop_sequences"] = [request.stop] if isinstance(request.stop, str) else request.stop
        if request.tools:
            body["tools"] = [
                {
                    "name": t["function"]["name"],
                    "description": t["function"].get("description", ""),
                    "input_schema": t["function"].get("parameters")
                    or {"type": "object", "properties": {}},
                }
                for t in request.tools
                if t.get("type") == "function"
            ]
        tc = request.tool_choice
        if tc == "auto":
            body["tool_choice"] = {"type": "auto"}
        elif tc == "required":
            body["tool_choice"] = {"type": "any"}
        elif tc == "none":
            body["tool_choice"] = {"type": "none"}
        elif isinstance(tc, dict) and tc.get("type") == "function":
            body["tool_choice"] = {"type": "tool", "name": tc["function"]["name"]}
        return body

    # ------------------------------------------------------------------ 일반 호출

    async def chat(self, request: ChatRequest, model: str) -> ChatResponse:
        data = await _http.post_json(
            self._client, f"{self.base_url}/v1/messages",
            headers={}, body=self.build_body(request, model), provider=self.name,
        )
        texts: list[str] = []
        tool_calls: list[ToolCall] = []
        for block in data.get("content") or []:
            if block.get("type") == "text":
                texts.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                tool_calls.append(ToolCall(
                    id=block["id"],
                    function=FunctionCall(name=block["name"],
                                          arguments=json.dumps(block.get("input") or {},
                                                               ensure_ascii=False)),
                ))
        message = Message(
            role="assistant",
            content="".join(texts) if texts else None,
            tool_calls=tool_calls or None,
        )
        return ChatResponse(
            **({"id": data["id"]} if data.get("id") else {}),
            model=data.get("model", model),
            choices=[Choice(message=message, finish_reason=map_stop_reason(data.get("stop_reason")))],
            usage=usage_from_anthropic(data.get("usage") or {}),
        )

    # ------------------------------------------------------------------ 스트리밍

    async def chat_stream(self, request: ChatRequest, model: str) -> AsyncIterator[ChatChunk]:
        body = self.build_body(request, model)
        body["stream"] = True

        chunk_id = ""
        model_name = model
        input_usage: dict[str, Any] = {}
        output_tokens = 0
        tool_index: dict[int, int] = {}  # Anthropic 블록 index → OpenAI tool_calls index

        def chunk(delta: Delta, finish: FinishReason | None = None) -> ChatChunk:
            return ChatChunk(id=chunk_id, model=model_name,
                             choices=[ChunkChoice(delta=delta, finish_reason=finish)])

        async for data in _http.stream_sse(
            self._client, f"{self.base_url}/v1/messages",
            headers={}, body=body, provider=self.name,
        ):
            event = json.loads(data)
            kind = event.get("type")

            if kind == "message_start":
                msg = event.get("message") or {}
                chunk_id = msg.get("id", "")
                model_name = msg.get("model", model)
                input_usage = msg.get("usage") or {}
                yield chunk(Delta(role="assistant", content=""))

            elif kind == "content_block_start":
                block = event.get("content_block") or {}
                if block.get("type") == "tool_use":
                    idx = len(tool_index)
                    tool_index[event["index"]] = idx
                    yield chunk(Delta(tool_calls=[DeltaToolCall(
                        index=idx, id=block.get("id"), type="function",
                        function=DeltaFunctionCall(name=block.get("name"), arguments=""),
                    )]))

            elif kind == "content_block_delta":
                delta = event.get("delta") or {}
                if delta.get("type") == "text_delta":
                    yield chunk(Delta(content=delta.get("text", "")))
                elif delta.get("type") == "input_json_delta":
                    yield chunk(Delta(tool_calls=[DeltaToolCall(
                        index=tool_index.get(event["index"], 0),
                        function=DeltaFunctionCall(arguments=delta.get("partial_json", "")),
                    )]))

            elif kind == "message_delta":
                output_tokens = (event.get("usage") or {}).get("output_tokens", output_tokens)
                reason = (event.get("delta") or {}).get("stop_reason")
                if reason:
                    yield chunk(Delta(), map_stop_reason(reason))

            elif kind == "message_stop":
                if request.wants_stream_usage():
                    usage = usage_from_anthropic({**input_usage, "output_tokens": output_tokens})
                    yield ChatChunk(id=chunk_id, model=model_name, choices=[], usage=usage)
                return

            elif kind == "error":
                err = event.get("error") or {}
                raise ServerError(
                    err.get("message", "stream error"),
                    provider=self.name,
                    overload=err.get("type") == "overloaded_error",
                )
            # ping 등 나머지 이벤트는 무시

    async def aclose(self) -> None:
        await self._client.aclose()
