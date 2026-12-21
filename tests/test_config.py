"""설정: 예시 파일 로딩, 잘못된 참조/오타 거절, 환경 변수 처리."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from gateway.config import GatewayConfig, ProviderConfig, load_config, provider_options

ROOT = Path(__file__).resolve().parents[1]


def test_example_config_loads():
    cfg = load_config(ROOT / "config" / "gateway.example.yaml")
    assert "default" in cfg.models and "dev" in cfg.models


def test_unknown_provider_reference_fails():
    with pytest.raises(ValidationError):
        GatewayConfig.model_validate({
            "providers": {"a": {"type": "fake"}},
            "models": {"m": {"primary": {"provider": "b", "model": "x"}}},
        })


def test_typo_key_fails():
    with pytest.raises(ValidationError):
        GatewayConfig.model_validate({
            "providers": {"a": {"type": "fake"}},
            "models": {"m": {"primary": {"provider": "a", "model": "x"}, "fallbaks": []}},
        })


def test_aimd_range_checked():
    with pytest.raises(ValidationError):
        GatewayConfig.model_validate({
            "providers": {}, "models": {},
            "resilience": {"aimd": {"initial_limit": 100, "max_limit": 10}},
        })


def test_provider_options_env():
    cfg = ProviderConfig(type="anthropic", api_key_env="K", options={"default_max_tokens": 10})
    assert provider_options("c", cfg, {"K": "secret"}) == {"default_max_tokens": 10, "api_key": "secret"}
    assert provider_options("c", cfg, {}) is None  # 키 없으면 끔
    v = ProviderConfig(type="vllm", base_url_env="U", base_url="http://fallback/v1")
    assert provider_options("l", v, {"U": "http://env/v1"})["base_url"] == "http://env/v1"
    assert provider_options("l", v, {})["base_url"] == "http://fallback/v1"
    assert provider_options("l", ProviderConfig(type="vllm"), {}) is None


def _timeout_cfg(route, global_timeout=60):
    return GatewayConfig.model_validate({
        "providers": {"a": {"type": "fake"}, "b": {"type": "fake"}},
        "models": {"m": route},
        "resilience": {"timeout_seconds": global_timeout},
    })


def test_alias_and_target_timeout():
    cfg = _timeout_cfg({
        "primary": {"provider": "a", "model": "x", "timeout_seconds": 10},
        "fallbacks": [{"provider": "b", "model": "y"}],
        "timeout_seconds": 20,
    })
    route = cfg.models["m"]
    assert [route.timeout_for(t) for t in route.targets()] == [10, 20]  # 후보 값 > 별칭 값


def test_timeout_defaults_to_none():
    route = _timeout_cfg({"primary": {"provider": "a", "model": "x"}}).models["m"]
    assert route.timeout_for(route.primary) is None


@pytest.mark.parametrize("route", [
    {"primary": {"provider": "a", "model": "x"}, "timeout_seconds": 61},
    {"primary": {"provider": "a", "model": "x", "timeout_seconds": 61}},
    {"primary": {"provider": "a", "model": "x"}, "timeout_seconds": 0},
])
def test_invalid_timeout_rejected(route):
    with pytest.raises(ValidationError):
        _timeout_cfg(route)


def test_drop_params():
    cfg = GatewayConfig.model_validate({
        "providers": {"a": {"type": "fake", "drop_params": ["temperature", "top_p"]}},
        "models": {"m": {"primary": {"provider": "a", "model": "x"}}},
    })
    assert cfg.providers["a"].drop_params == ["temperature", "top_p"]


def test_drop_params_unknown_field_rejected():
    # 오타나 지원하지 않는 필드는 조용히 무시하지 않고 시작 시 실패
    with pytest.raises(ValidationError):
        GatewayConfig.model_validate({
            "providers": {"a": {"type": "fake", "drop_params": ["temprature"]}},
            "models": {"m": {"primary": {"provider": "a", "model": "x"}}},
        })
