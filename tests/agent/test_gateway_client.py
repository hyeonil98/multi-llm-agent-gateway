"""GatewayClient 가 실제 게이트웨이(가짜 제공사)의 응답 헤더를 읽는지."""

from fastapi.testclient import TestClient

from coding_agent.gateway_client import GatewayClient
from gateway.config import GatewayConfig
from gateway.main import create_app


def test_reads_gateway_headers():
    cfg = GatewayConfig.model_validate({
        "server": {"api_keys_env": None},
        "providers": {"down": {"type": "fake", "options": {"latency_ms": 0, "error_rate": 1}},
                      "up": {"type": "fake", "options": {"latency_ms": 0, "reply": "ok"}}},
        "models": {"dev": {"primary": {"provider": "down", "model": "d"},
                           "fallbacks": [{"provider": "up", "model": "u"}]}},
        "pricing": {"up/u": {"input": 1, "output": 1}},
    })
    with TestClient(create_app(cfg, env={})) as http:
        c = GatewayClient("http://testserver/v1", http_client=http).complete(
            "dev", [{"role": "user", "content": "hi"}])
    assert c.text == "ok"
    assert c.provider == "up" and c.model == "u"
    assert c.fell_back and c.attempts.endswith("up/u:success")
    assert c.cost_usd is not None and c.cost_usd > 0
