"""API 통합 테스트: 가짜 제공사로 앱 전체를 띄워 OpenAI 호환 동작을 확인한다."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from gateway.config import GatewayConfig
from gateway.main import create_app

CFG = {
    "server": {"api_keys_env": "GW_KEYS"},
    "providers": {
        "down": {"type": "fake", "options": {"latency_ms": 0, "error_rate": 1.0}},
        "up": {"type": "fake", "options": {"latency_ms": 0, "reply": "hello there"}},
    },
    "models": {
        "default": {"primary": {"provider": "down", "model": "d"},
                    "fallbacks": [{"provider": "up", "model": "u"}]},
        "broken": {"primary": {"provider": "down", "model": "d"}},
    },
    "pricing": {"up/u": {"input": 1, "output": 1}},
    "resilience": {"circuit_breaker": {"failure_threshold": 100}},
}
MSG = [{"role": "user", "content": "hi"}]


@pytest.fixture
def client():
    app = create_app(GatewayConfig.model_validate(CFG), env={"GW_KEYS": "k1,k2"})
    with TestClient(app, headers={"Authorization": "Bearer k1"}) as c:
        yield c


def test_chat_falls_back_and_sets_headers(client):
    r = client.post("/v1/chat/completions", json={"model": "default", "messages": MSG})
    assert r.status_code == 200
    body = r.json()
    assert body["object"] == "chat.completion"
    assert body["model"] == "u"  # 실제로 답한 모델
    assert body["choices"][0]["message"]["content"] == "hello there"
    assert "name" not in body["choices"][0]["message"]  # None 필드는 빠짐
    assert r.headers["x-gateway-provider"] == "up"
    assert r.headers["x-gateway-attempts"] == "down/d:server_error,up/u:success"


def test_all_failed_returns_openai_error(client):
    r = client.post("/v1/chat/completions", json={"model": "broken", "messages": MSG})
    assert r.status_code == 502
    assert r.json()["error"]["type"] == "api_error"


def test_unknown_model_404(client):
    r = client.post("/v1/chat/completions", json={"model": "nope", "messages": MSG})
    assert r.status_code == 404 and r.json()["error"]["code"] == "model_not_found"


def test_validation_error_is_openai_format(client):
    r = client.post("/v1/chat/completions", json={"model": "default", "messages": []})
    assert r.status_code == 400 and r.json()["error"]["type"] == "invalid_request_error"


def test_auth_required():
    app = create_app(GatewayConfig.model_validate(CFG), env={"GW_KEYS": "k1"})
    with TestClient(app) as c:
        assert c.post("/v1/chat/completions", json={"model": "default", "messages": MSG}).status_code == 401
        assert c.get("/healthz").status_code == 200  # 생존 확인은 인증 없음


def test_stream_sse(client):
    with client.stream("POST", "/v1/chat/completions",
                       json={"model": "default", "messages": MSG, "stream": True}) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        lines = [ln for ln in r.iter_lines() if ln.startswith("data: ")]
    assert lines[-1] == "data: [DONE]"
    chunks = [json.loads(ln[6:]) for ln in lines[:-1]]
    text = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks if c["choices"])
    assert text.strip() == "hello there"
    # 클라이언트가 include_usage 를 안 했으므로 usage 청크는 안 나간다
    assert all("usage" not in c for c in chunks)


def test_stream_usage_when_requested(client):
    with client.stream("POST", "/v1/chat/completions",
                       json={"model": "default", "messages": MSG, "stream": True,
                             "stream_options": {"include_usage": True}}) as r:
        lines = [ln for ln in r.iter_lines() if ln.startswith("data: {")]
    assert "usage" in json.loads(lines[-1][6:])


def test_models_health_ready_metrics(client):
    client.post("/v1/chat/completions", json={"model": "default", "messages": MSG})
    assert [m["id"] for m in client.get("/v1/models").json()["data"]] == ["default", "broken"]
    assert client.get("/healthz").json() == {"status": "ok"}
    ready = client.get("/readyz").json()
    assert ready["ready"] is True and set(ready["providers"]) == {"down", "up"}
    text = client.get("/metrics").text
    assert 'gateway_fallback_total{alias="default",from_provider="down",to_provider="up"} 1.0' in text
    assert "gateway_cost_usd_total" in text


def test_openai_sdk_compatible(client):
    """실제 OpenAI SDK 가 base_url 만 바꿔서 게이트웨이를 쓸 수 있는지."""
    openai = pytest.importorskip("openai")
    sdk = openai.OpenAI(base_url="http://testserver/v1", api_key="k1", http_client=client)
    resp = sdk.chat.completions.create(model="default", messages=MSG)
    assert resp.choices[0].message.content == "hello there"
    with pytest.raises(openai.NotFoundError):
        sdk.chat.completions.create(model="nope", messages=MSG)


def test_warns_when_auth_disabled(capsys):
    # 인증 없이 외부에 노출하면 누구나 제공사 키로 호출할 수 있어서, 시작할 때 경고를 남긴다
    # (setup_logging 이 루트 핸들러를 stdout JSON 으로 바꾸므로 caplog 대신 stdout 을 본다)
    create_app(GatewayConfig.model_validate(CFG), env={})
    assert "인증이 꺼져 있음" in capsys.readouterr().out


def test_no_auth_warning_when_keys_set(capsys):
    create_app(GatewayConfig.model_validate(CFG), env={"GW_KEYS": "k1"})
    assert "인증이 꺼져 있음" not in capsys.readouterr().out


def _app(env=None, **server):
    cfg = {**CFG, "server": {"api_keys_env": "GW_KEYS", **server}}
    return create_app(GatewayConfig.model_validate(cfg), env=env or {})


@pytest.mark.parametrize("path", ["/metrics", "/readyz", "/docs", "/openapi.json"])
def test_ops_endpoints_need_key_when_auth_enabled(path):
    with TestClient(_app({"GW_KEYS": "k1"})) as c:
        assert c.get(path).status_code == 401
        assert c.get(path, headers={"Authorization": "Bearer k1"}).status_code == 200
    with TestClient(_app({"GW_KEYS": "k1"}, protect_ops=False)) as c:
        assert c.get(path).status_code == 200
    with TestClient(_app()) as c:  # 인증을 끄면 전처럼 열려 있다
        assert c.get(path).status_code == 200


def test_body_limit():
    with TestClient(_app(max_body_bytes=200)) as c:
        ok = {"model": "default", "messages": MSG}
        assert c.post("/v1/chat/completions", json=ok).status_code == 200
        big = {"model": "default", "messages": [{"role": "user", "content": "x" * 300}]}
        r = c.post("/v1/chat/completions", json=big)
        assert r.status_code == 413 and r.json()["error"]["code"] == "request_too_large"
        # Content-Length 없이 나눠 보내도 실제 받은 양으로 막는다
        chunks = iter([b"x" * 150, b"x" * 150])
        r = c.post("/v1/chat/completions", content=chunks, headers={"content-type": "application/json"})
        assert "content-length" not in r.request.headers
        assert r.status_code == 413


def test_body_limit_checks_auth_first():
    with TestClient(_app({"GW_KEYS": "k1"}, max_body_bytes=10)) as c:
        assert c.post("/v1/chat/completions", json={"model": "default", "messages": MSG}).status_code == 401


def test_body_limit_keeps_streaming():
    with TestClient(_app(max_body_bytes=1000)) as c:
        r = c.post("/v1/chat/completions", json={"model": "default", "messages": MSG, "stream": True})
        assert r.status_code == 200 and r.text.rstrip().endswith("data: [DONE]")


@pytest.mark.parametrize("extra, status", [
    ({}, 200), ({"max_tokens": 100}, 200), ({"max_tokens": 101}, 400), ({"max_completion_tokens": 101}, 400),
    ({"max_tokens": 101, "max_completion_tokens": 5}, 400), ({"n": 1}, 200), ({"n": 5}, 400),
])
def test_output_limit(extra, status):
    with TestClient(_app(max_output_tokens=100)) as c:
        r = c.post("/v1/chat/completions", json={"model": "default", "messages": MSG, **extra})
        assert r.status_code == status
        if status == 400:
            assert r.json()["error"]["code"] == "output_limit_exceeded"


def test_output_limit_fills_missing_value():
    app = _app(max_output_tokens=100)
    seen = []
    provider = app.state.gateway.runtimes["up"].provider
    original = provider.chat

    async def spy(request, model):
        seen.append(request.output_token_limit())
        return await original(request, model)

    provider.chat = spy
    with TestClient(app) as c:
        c.post("/v1/chat/completions", json={"model": "default", "messages": MSG})
    assert seen == [100]


def test_disconnect_while_sending_body():
    # 본문을 보내다 끊어도 처리되지 않은 예외가 나지 않아야 한다
    incoming = [{"type": "http.request", "body": b"{", "more_body": True}]
    sent = []

    async def receive():
        return incoming.pop(0) if incoming else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
             "path": "/v1/chat/completions", "raw_path": b"/v1/chat/completions", "query_string": b"",
             "root_path": "", "scheme": "http", "headers": [(b"content-type", b"application/json")],
             "client": ("test", 1), "server": ("test", 80)}
    asyncio.run(_app()(scope, receive, send))
    assert sent[0]["status"] == 400
