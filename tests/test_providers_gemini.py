"""Gemini 어댑터: OpenAI 형식 ↔ Gemini 형식 변환."""

import json

import pytest

from gateway.providers.base import BadRequest
from gateway.providers.gemini import GeminiProvider
from gateway.schemas.openai import ChatRequest
from helpers import json_handler, sse_handler


def make(transport=None):
    return GeminiProvider("gemini", api_key="k", transport=transport)


def test_build_body():
    req = ChatRequest.model_validate({
        "model": "docs", "max_tokens": 64, "temperature": 0.2, "tool_choice": "auto",
        "tools": [{"type": "function", "function": {"name": "f", "parameters": {"type": "object"}}}],
        "messages": [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "q"},
            {"role": "assistant", "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "f", "arguments": "{\"x\": 1}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "42"},
        ],
    })
    body = make().build_body(req)
    assert body["systemInstruction"] == {"parts": [{"text": "sys"}]}
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user"]
    assert body["contents"][1]["parts"][0] == {"functionCall": {"name": "f", "args": {"x": 1}}}
    # tool 메시지에는 이름이 없지만 앞의 tool_calls 에서 찾아서 넣는다
    assert body["contents"][2]["parts"][0]["functionResponse"]["name"] == "f"
    assert body["generationConfig"] == {"temperature": 0.2, "maxOutputTokens": 64}
    assert body["toolConfig"] == {"functionCallingConfig": {"mode": "AUTO"}}


def test_unknown_tool_call_id_is_bad_request():
    req = ChatRequest.model_validate({"model": "m", "messages": [
        {"role": "user", "content": "q"}, {"role": "tool", "tool_call_id": "nope", "content": "x"}]})
    with pytest.raises(BadRequest):
        make().build_body(req)


def test_remote_image_url_is_bad_request():
    req = ChatRequest.model_validate({"model": "m", "messages": [{"role": "user", "content": [
        {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}}]}]})
    with pytest.raises(BadRequest):
        make().build_body(req)


async def test_chat_function_call_and_usage():
    body = {
        "candidates": [{"content": {"role": "model", "parts": [
            {"text": "ok"}, {"functionCall": {"name": "f", "args": {"x": 1}}}]},
            "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 3,
                          "thoughtsTokenCount": 2, "totalTokenCount": 10},
        "modelVersion": "gemini-x",
    }
    seen = []
    p = make(json_handler(200, body, seen))
    req = ChatRequest.model_validate({"model": "docs", "messages": [{"role": "user", "content": "q"}]})
    resp = await p.chat(req, "gemini-x")
    assert str(seen[0].url).endswith("/models/gemini-x:generateContent")
    assert seen[0].headers["x-goog-api-key"] == "k"
    c = resp.choices[0]
    assert c.finish_reason == "tool_calls"  # STOP + functionCall
    assert c.message.tool_calls[0].id.startswith("call_")
    assert json.loads(c.message.tool_calls[0].function.arguments) == {"x": 1}
    assert resp.usage.completion_tokens == 5 and resp.usage.total_tokens == 10


async def test_blocked_prompt_is_content_filter():
    p = make(json_handler(200, {"promptFeedback": {"blockReason": "SAFETY"}}))
    req = ChatRequest.model_validate({"model": "m", "messages": [{"role": "user", "content": "q"}]})
    resp = await p.chat(req, "m")
    assert resp.choices[0].finish_reason == "content_filter"


async def test_stream():
    events = [
        {"candidates": [{"content": {"parts": [{"text": "Hel"}]}}],
         "usageMetadata": {"promptTokenCount": 4}},
        {"candidates": [{"content": {"parts": [{"text": "lo"}]}, "finishReason": "MAX_TOKENS"}],
         "usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 2, "totalTokenCount": 6}},
    ]
    seen = []
    req = ChatRequest.model_validate({"model": "m", "stream": True,
                                      "stream_options": {"include_usage": True},
                                      "messages": [{"role": "user", "content": "q"}]})
    chunks = [c async for c in make(sse_handler(events, seen)).chat_stream(req, "gemini-x")]
    assert "streamGenerateContent" in str(seen[0].url) and "alt=sse" in str(seen[0].url)
    assert chunks[0].choices[0].delta.role == "assistant"
    assert "".join(c.choices[0].delta.content or "" for c in chunks if c.choices) == "Hello"
    assert chunks[-2].choices[0].finish_reason == "length"
    assert chunks[-1].usage.total_tokens == 6
