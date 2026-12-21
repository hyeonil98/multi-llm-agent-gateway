"""OpenAI / vLLM 어댑터: 요청 전달, 응답 파싱, 스트리밍, 에러 분류."""

import httpx
import pytest

from gateway.providers.base import BadRequest, ProviderTimeout, RateLimited, ServerError
from gateway.providers.gpt import GPTProvider
from gateway.providers.vllm import VLLMProvider
from gateway.schemas.openai import ChatRequest
from helpers import json_handler, raising_handler, sent_json, sse_handler

REQ = ChatRequest.model_validate({
    "model": "default", "messages": [{"role": "user", "content": "hi"}], "seed": 7,
})

OK_BODY = {
    "id": "chatcmpl-1", "object": "chat.completion", "created": 1, "model": "gpt-x",
    "choices": [{"index": 0, "message": {"role": "assistant", "content": "hello"},
                 "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4,
              "prompt_tokens_details": {"cached_tokens": 0}},
}


async def test_chat_replaces_model_and_keeps_extra_fields():
    seen = []
    p = GPTProvider("gpt", api_key="k", transport=json_handler(200, OK_BODY, seen))
    resp = await p.chat(REQ, "gpt-x")
    body = sent_json(seen[0])
    assert body["model"] == "gpt-x"  # 별칭(default)이 아니라 실제 모델
    assert body["seed"] == 7  # extra 필드 통과
    assert body["stream"] is False
    assert seen[0].headers["authorization"] == "Bearer k"
    assert str(seen[0].url) == "https://api.openai.com/v1/chat/completions"
    assert resp.choices[0].message.content == "hello"
    assert resp.usage.total_tokens == 4


async def test_vllm_without_key_has_no_auth_header():
    seen = []
    p = VLLMProvider("local", base_url="http://vllm:8000/v1/", transport=json_handler(200, OK_BODY, seen))
    await p.chat(REQ, "qwen")
    assert "authorization" not in seen[0].headers
    assert str(seen[0].url) == "http://vllm:8000/v1/chat/completions"


async def test_unknown_finish_reason_is_normalized():
    body = {**OK_BODY, "choices": [{**OK_BODY["choices"][0], "finish_reason": "abort"}]}
    p = VLLMProvider("local", base_url="http://x/v1", transport=json_handler(200, body))
    resp = await p.chat(REQ, "m")
    assert resp.choices[0].finish_reason == "stop"


async def test_stream():
    events = [
        {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "m",
         "choices": [{"index": 0, "delta": {"role": "assistant", "content": ""}}]},
        {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "m",
         "choices": [{"index": 0, "delta": {"content": "hi"}, "finish_reason": "stop"}]},
        {"id": "c", "object": "chat.completion.chunk", "created": 1, "model": "m",
         "choices": [], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}},
        "[DONE]",
    ]
    p = GPTProvider("gpt", api_key="k", transport=sse_handler(events))
    chunks = [c async for c in p.chat_stream(REQ, "m")]
    assert len(chunks) == 3
    assert chunks[1].choices[0].delta.content == "hi"
    assert chunks[2].usage.total_tokens == 2


@pytest.mark.parametrize("status, cls", [(429, RateLimited), (500, ServerError), (400, BadRequest)])
async def test_http_errors_are_classified(status, cls):
    body = {"error": {"message": "nope", "type": "x"}}
    p = GPTProvider("gpt", api_key="k",
                    transport=json_handler(status, body, headers={"retry-after": "2"}))
    with pytest.raises(cls) as ei:
        await p.chat(REQ, "m")
    assert ei.value.message == "nope"
    assert ei.value.provider == "gpt"
    if cls is RateLimited:
        assert ei.value.retry_after == 2.0


async def test_stream_http_error_is_classified():
    p = GPTProvider("gpt", api_key="k", transport=json_handler(429, {"error": {"message": "slow"}}))
    with pytest.raises(RateLimited):
        [c async for c in p.chat_stream(REQ, "m")]


async def test_timeout_and_connection_errors():
    p = GPTProvider("gpt", api_key="k",
                    transport=raising_handler(lambda r: httpx.ReadTimeout("t", request=r)))
    with pytest.raises(ProviderTimeout):
        await p.chat(REQ, "m")
    p = GPTProvider("gpt", api_key="k",
                    transport=raising_handler(lambda r: httpx.ConnectError("refused", request=r)))
    with pytest.raises(ServerError):
        await p.chat(REQ, "m")


@pytest.mark.parametrize("limits, expected", [
    ({"max_tokens": 50}, 50),
    ({"max_completion_tokens": 60}, 60),
    ({"max_tokens": 50, "max_completion_tokens": 60}, 60),  # 신버전 이름 우선
])
async def test_gpt_sends_max_completion_tokens(limits, expected):
    # 최신 OpenAI 모델은 max_tokens 를 400 으로 거절한다
    seen = []
    p = GPTProvider("gpt", api_key="k", transport=json_handler(200, OK_BODY, seen))
    req = ChatRequest.model_validate({"model": "m", "messages": [{"role": "user", "content": "hi"}], **limits})
    await p.chat(req, "gpt-x")
    body = sent_json(seen[0])
    assert "max_tokens" not in body
    assert body["max_completion_tokens"] == expected


async def test_vllm_keeps_max_tokens():
    seen = []
    p = VLLMProvider("local", base_url="http://x/v1", transport=json_handler(200, OK_BODY, seen))
    req = ChatRequest.model_validate({"model": "m", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 50})
    await p.chat(req, "q")
    assert sent_json(seen[0])["max_tokens"] == 50
