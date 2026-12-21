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
