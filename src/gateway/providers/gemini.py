"""Google Gemini API(generateContent) 어댑터.

공통 형식(OpenAI) ↔ Gemini 형식의 주요 차이
| 항목        | OpenAI                     | Gemini                                          |
|-------------|----------------------------|-------------------------------------------------|
| 메시지      | messages[].content         | contents[].parts[]                              |
| role        | user / assistant           | user / model                                    |
| system      | role=system 메시지         | systemInstruction                               |
| 도구 호출   | assistant.tool_calls       | parts 의 functionCall {name, args}              |
| 도구 결과   | role=tool + tool_call_id   | parts 의 functionResponse {name, response}      |
| 호출 ID     | 있음                       | 없을 수 있음 → 게이트웨이가 만든다              |
| 생성 옵션   | 최상위 필드                | generationConfig                                |
| 토큰        | prompt/completion_tokens   | usageMetadata.promptTokenCount 등               |

참고: https://ai.google.dev/api/generate-content
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx

from gateway.providers import _http
from gateway.providers._convert import (
    merge_same_role,
    parse_arguments,
    parse_data_url,
    text_of,
    tool_names_by_id,
)
from gateway.providers.base import BadRequest, Provider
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

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

FINISH_REASON_MAP: dict[str, FinishReason] = {
    "STOP": "stop",
    "MAX_TOKENS": "length",
    "SAFETY": "content_filter",
    "RECITATION": "content_filter",
    "BLOCKLIST": "content_filter",
    "PROHIBITED_CONTENT": "content_filter",
    "SPII": "content_filter",
    "IMAGE_SAFETY": "content_filter",
}


def map_finish_reason(reason: str | None, *, has_tool_call: bool) -> FinishReason | None:
    if reason is None:
        return None
    # Gemini 는 함수 호출로 끝나도 STOP 을 준다. OpenAI 클라이언트는 tool_calls 를 기대한다.
    if has_tool_call and reason == "STOP":
        return "tool_calls"
    return FINISH_REASON_MAP.get(reason, "stop")


def usage_from_gemini(u: dict[str, Any]) -> Usage:
    prompt = u.get("promptTokenCount") or 0
    # thinking 모델은 생각 토큰을 따로 세지만 출력 요금으로 청구되므로 completion 에 더한다.
    completion = (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0)
    return Usage(prompt_tokens=prompt, completion_tokens=completion,
                 total_tokens=u.get("totalTokenCount") or prompt + completion)


def _new_call_id() -> str:
    return f"call_{uuid.uuid4().hex[:24]}"


class GeminiProvider(Provider):
    def __init__(
        self,
        name: str,
        *,
        api_key: str,
        base_url: str | None = None,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(name)
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self._client = httpx.AsyncClient(
            timeout=timeout, transport=transport, headers={"x-goog-api-key": api_key},
        )

    # ------------------------------------------------------------------ 요청 변환

    def _parts(self, content: str | list[dict[str, Any]] | None) -> list[dict[str, Any]]:
        if content is None:
            return []
        if isinstance(content, str):
            return [{"text": content}] if content else []
        parts: list[dict[str, Any]] = []
        for part in content:
            if part.get("type") == "text":
                parts.append({"text": part.get("text", "")})
            elif part.get("type") == "image_url":
                url = (part.get("image_url") or {}).get("url", "")
                if not url.startswith("data:"):
                    # Gemini 는 외부 URL 을 직접 못 읽는다 (File API 업로드가 필요)
                    raise BadRequest("Gemini adapter supports only data: URL images",
                                     provider=self.name)
                mime, data = parse_data_url(url, provider=self.name)
                parts.append({"inlineData": {"mimeType": mime, "data": data}})
        return parts

    def build_body(self, request: ChatRequest) -> dict[str, Any]:
        names = tool_names_by_id(request.messages)
        system_parts: list[str] = []
        contents: list[dict[str, Any]] = []
        for m in request.messages:
            if m.role == "system":
                system_parts.append(text_of(m.content))
            elif m.role == "user":
                contents.append({"role": "user", "parts": self._parts(m.content)})
            elif m.role == "assistant":
                parts = self._parts(m.content)
                for tc in m.tool_calls or []:
                    parts.append({"functionCall": {
                        "name": tc.function.name,
                        "args": parse_arguments(tc.function.arguments, provider=self.name),
                    }})
                contents.append({"role": "model", "parts": parts})
            elif m.role == "tool":
                name = names.get(m.tool_call_id or "")
                if not name:
                    raise BadRequest(f"unknown tool_call_id: {m.tool_call_id}", provider=self.name)
                contents.append({"role": "user", "parts": [{
                    "functionResponse": {"name": name, "response": {"result": text_of(m.content)}},
                }]})

        body: dict[str, Any] = {"contents": merge_same_role(contents, parts_key="parts")}
        if system_parts:
            body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

        gen: dict[str, Any] = {}
        if request.temperature is not None:
            gen["temperature"] = request.temperature
        if request.top_p is not None:
            gen["topP"] = request.top_p
        if (limit := request.output_token_limit()) is not None:
            gen["maxOutputTokens"] = limit
        if request.stop:
            gen["stopSequences"] = [request.stop] if isinstance(request.stop, str) else request.stop
        if gen:
            body["generationConfig"] = gen

        if request.tools:
            body["tools"] = [{"functionDeclarations": [
                {
                    "name": t["function"]["name"],
                    "description": t["function"].get("description", ""),
                    **({"parameters": t["function"]["parameters"]}
                       if t["function"].get("parameters") else {}),
                }
                for t in request.tools
                if t.get("type") == "function"
            ]}]
        tc = request.tool_choice
        mode = {"auto": "AUTO", "required": "ANY", "none": "NONE"}.get(tc) if isinstance(tc, str) else None
        if mode:
            body["toolConfig"] = {"functionCallingConfig": {"mode": mode}}
        elif isinstance(tc, dict) and tc.get("type") == "function":
            body["toolConfig"] = {"functionCallingConfig": {
                "mode": "ANY", "allowedFunctionNames": [tc["function"]["name"]],
            }}
        return body

    # ------------------------------------------------------------------ 응답 변환

    @staticmethod
    def _split_parts(candidate: dict[str, Any]) -> tuple[str, list[ToolCall]]:
        texts: list[str] = []
        calls: list[ToolCall] = []
        for part in (candidate.get("content") or {}).get("parts") or []:
            if part.get("thought"):  # 생각 요약은 답변 본문에서 뺀다
                continue
            if "text" in part:
                texts.append(part["text"])
            elif "functionCall" in part:
                fc = part["functionCall"]
                calls.append(ToolCall(
                    id=fc.get("id") or _new_call_id(),
                    function=FunctionCall(name=fc["name"],
                                          arguments=json.dumps(fc.get("args") or {},
                                                               ensure_ascii=False)),
                ))
        return "".join(texts), calls

    async def chat(self, request: ChatRequest, model: str) -> ChatResponse:
        data = await _http.post_json(
            self._client, f"{self.base_url}/models/{model}:generateContent",
            headers={}, body=self.build_body(request), provider=self.name,
        )
        candidates = data.get("candidates") or []
        if not candidates:
            # 프롬프트 자체가 차단되면 candidates 없이 promptFeedback.blockReason 만 온다
            message = Message(role="assistant", content="")
            finish: FinishReason | None = "content_filter"
        else:
            text, calls = self._split_parts(candidates[0])
            message = Message(role="assistant", content=text or None, tool_calls=calls or None)
            finish = map_finish_reason(candidates[0].get("finishReason"), has_tool_call=bool(calls))
        return ChatResponse(
            model=data.get("modelVersion", model),
            choices=[Choice(message=message, finish_reason=finish)],
            usage=usage_from_gemini(data.get("usageMetadata") or {}),
        )

    async def chat_stream(self, request: ChatRequest, model: str) -> AsyncIterator[ChatChunk]:
        chunk_id = f"chatcmpl-{uuid.uuid4().hex}"
        usage: dict[str, Any] = {}
        tool_count = 0
        started = False

        def chunk(delta: Delta, finish: FinishReason | None = None) -> ChatChunk:
            return ChatChunk(id=chunk_id, model=model,
                             choices=[ChunkChoice(delta=delta, finish_reason=finish)])

        async for data in _http.stream_sse(
            self._client, f"{self.base_url}/models/{model}:streamGenerateContent?alt=sse",
            headers={}, body=self.build_body(request), provider=self.name,
        ):
            event = json.loads(data)
            if not started:
                started = True
                yield chunk(Delta(role="assistant", content=""))
            # usageMetadata 는 매 이벤트마다 누적값으로 온다 → 마지막 값만 쓰면 된다
            usage = event.get("usageMetadata") or usage
            candidates = event.get("candidates") or []
            if not candidates:
                if (event.get("promptFeedback") or {}).get("blockReason"):
                    yield chunk(Delta(), "content_filter")
                continue
            text, calls = self._split_parts(candidates[0])
            if text:
                yield chunk(Delta(content=text))
            for call in calls:
                # Gemini 는 함수 호출을 조각내지 않고 한 번에 준다
                yield chunk(Delta(tool_calls=[DeltaToolCall(
                    index=tool_count, id=call.id, type="function",
                    function=DeltaFunctionCall(name=call.function.name,
                                               arguments=call.function.arguments),
                )]))
                tool_count += 1
            if reason := candidates[0].get("finishReason"):
                yield chunk(Delta(), map_finish_reason(reason, has_tool_call=tool_count > 0))

        if request.wants_stream_usage():
            yield ChatChunk(id=chunk_id, model=model, choices=[], usage=usage_from_gemini(usage))

    async def aclose(self) -> None:
        await self._client.aclose()
