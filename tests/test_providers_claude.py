"""Claude 어댑터: OpenAI 형식 ↔ Anthropic 형식 변환."""

import json

from gateway.providers.claude import ClaudeProvider
from gateway.schemas.openai import ChatRequest
from helpers import json_handler, sent_json, sse_handler

TOOLS = [{"type": "function", "function": {
    "name": "get_weather", "description": "날씨",
    "parameters": {"type": "object", "properties": {"city": {"type": "string"}}},
}}]


def make(transport, **kw):
    return ClaudeProvider("claude", api_key="k", transport=transport, **kw)


def test_build_body_converts_system_tools_and_tool_results():
    req = ChatRequest.model_validate({
        "model": "dev",
        "temperature": 1.5,
        "stop": "END",
        "tools": TOOLS,
        "tool_choice": "required",
        "messages": [
            {"role": "system", "content": "be brief"},
            {"role": "user", "content": "서울 날씨?"},
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "t1", "type": "function",
                 "function": {"name": "get_weather", "arguments": '{"city": "Seoul"}'}},
                {"id": "t2", "type": "function",
                 "function": {"name": "get_weather", "arguments": '{"city": "Busan"}'}},
            ]},
            {"role": "tool", "tool_call_id": "t1", "content": "맑음"},
            {"role": "tool", "tool_call_id": "t2", "content": "비"},
        ],
    })
    body = make(None, default_max_tokens=123).build_body(req, "claude-x")
    assert body["system"] == "be brief"
    assert body["max_tokens"] == 123  # 요청에 없으면 기본값
    assert body["temperature"] == 1.0  # Claude 상한
    assert body["stop_sequences"] == ["END"]
    assert body["tool_choice"] == {"type": "any"}
    assert body["tools"][0]["input_schema"]["properties"]["city"]["type"] == "string"
    roles = [m["role"] for m in body["messages"]]
    assert roles == ["user", "assistant", "user"]  # tool 결과 2개는 user 하나로 합쳐짐
    assert body["messages"][1]["content"][0] == {
        "type": "tool_use", "id": "t1", "name": "get_weather", "input": {"city": "Seoul"}}
    assert [b["tool_use_id"] for b in body["messages"][2]["content"]] == ["t1", "t2"]


def test_build_body_image_data_url():
    req = ChatRequest.model_validate({"model": "m", "messages": [{"role": "user", "content": [
        {"type": "text", "text": "what?"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
    ]}]})
    blocks = make(None).build_body(req, "m")["messages"][0]["content"]
    assert blocks[1] == {"type": "image",
                         "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}


async def test_chat_response_mapping():
    body = {
        "id": "msg_1", "model": "claude-x", "stop_reason": "tool_use",
        "content": [{"type": "text", "text": "확인할게요"},
                    {"type": "tool_use", "id": "t1", "name": "get_weather",
                     "input": {"city": "서울"}}],
        "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 2},
    }
    seen = []
    p = make(json_handler(200, body, seen))
    req = ChatRequest.model_validate({"model": "dev", "max_tokens": 50,
                                      "messages": [{"role": "user", "content": "hi"}]})
    resp = await p.chat(req, "claude-x")
    assert seen[0].headers["x-api-key"] == "k"
    assert seen[0].headers["anthropic-version"]
    assert sent_json(seen[0])["max_tokens"] == 50
    c = resp.choices[0]
    assert c.finish_reason == "tool_calls"
    assert c.message.content == "확인할게요"
    assert json.loads(c.message.tool_calls[0].function.arguments) == {"city": "서울"}
    assert resp.usage.prompt_tokens == 12 and resp.usage.completion_tokens == 5


async def test_stream_events_to_chunks():
    events = [
        {"type": "message_start", "message": {"id": "msg_1", "model": "claude-x",
                                              "usage": {"input_tokens": 7, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "ping"},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Hel"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "lo"}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1,
         "content_block": {"type": "tool_use", "id": "t1", "name": "f", "input": {}}},
        {"type": "content_block_delta", "index": 1,
         "delta": {"type": "input_json_delta", "partial_json": '{"a":'}},
        {"type": "content_block_delta", "index": 1,
         "delta": {"type": "input_json_delta", "partial_json": "1}"}},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 9}},
        {"type": "message_stop"},
    ]
    req = ChatRequest.model_validate({"model": "dev", "stream": True,
                                      "stream_options": {"include_usage": True},
                                      "messages": [{"role": "user", "content": "hi"}]})
    chunks = [c async for c in make(sse_handler(events)).chat_stream(req, "claude-x")]
    text = "".join(c.choices[0].delta.content or "" for c in chunks if c.choices)
    assert text == "Hello"
    args = "".join(tc.function.arguments or "" for c in chunks if c.choices
                   for tc in (c.choices[0].delta.tool_calls or []))
    assert args == '{"a":1}'
    assert chunks[-2].choices[0].finish_reason == "tool_calls"
    assert chunks[-1].usage.prompt_tokens == 7 and chunks[-1].usage.completion_tokens == 9


async def test_stream_error_event_is_overload():
    events = [{"type": "message_start", "message": {"id": "m", "usage": {}}},
              {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}]
    req = ChatRequest.model_validate({"model": "dev", "messages": [{"role": "user", "content": "x"}]})
    gen = make(sse_handler(events)).chat_stream(req, "m")
    await gen.__anext__()
    try:
        await gen.__anext__()
        raise AssertionError("expected error")
    except Exception as e:  # noqa: BLE001
        assert type(e).__name__ == "ServerError" and e.overload is True
