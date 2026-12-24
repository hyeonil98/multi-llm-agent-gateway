"""설정 로딩.

YAML(config/gateway.yaml)을 읽어 타입이 있는 설정 객체로 검증한다.
API 키는 YAML 에 직접 쓰지 않고 환경 변수 이름(api_key_env)만 적는다.

잘못된 설정(오타, 없는 provider 참조, 음수 값 등)은 서버 시작 시점에 바로 실패하게 한다.
요청을 받다가 설정 문제로 터지는 것보다 훨씬 찾기 쉽다.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

log = logging.getLogger(__name__)

ProviderType = Literal["anthropic", "openai", "gemini", "vllm", "fake"]
# drop_params 로 뺄 수 있는 요청 필드. 제공사마다 받지 않는 샘플링 파라미터가 있어서 둔다
DroppableParam = Literal["temperature", "top_p"]


class _Strict(BaseModel):
    # 설정 파일의 오타(예: fallbaks)를 조용히 무시하지 않도록 모르는 키는 에러
    model_config = ConfigDict(extra="forbid")


class ProviderConfig(_Strict):
    type: ProviderType
    api_key_env: str | None = None  # 키를 읽을 환경 변수 이름
    base_url: str | None = None
    base_url_env: str | None = None  # base_url 을 환경 변수에서 읽을 때
    # 어댑터 생성자에 그대로 넘기는 추가 옵션 (예: claude 의 default_max_tokens, fake 의 capacity)
    options: dict[str, Any] = Field(default_factory=dict)
    # 이 제공사로 보낼 때 요청에서 빼는 필드. 최신 모델은 기본값이 아닌 temperature/top_p 를 400 으로 거절한다
    drop_params: list[DroppableParam] = Field(default_factory=list)


class Target(_Strict):
    provider: str
    model: str
    # 이 후보 하나의 응답 대기 시간. 없으면 별칭의 값, 그것도 없으면 resilience.timeout_seconds
    timeout_seconds: float | None = Field(default=None, gt=0)


class ModelRoute(_Strict):
    primary: Target
    fallbacks: list[Target] = Field(default_factory=list)
    # 이 별칭의 후보마다 적용할 응답 대기 시간. 느리거나 불안정한 제공사를 빨리 포기하고 폴백하려고 쓴다
    timeout_seconds: float | None = Field(default=None, gt=0)

    def targets(self) -> list[Target]:
        return [self.primary, *self.fallbacks]

    def timeout_for(self, target: Target) -> float | None:
        """후보 값 > 별칭 값 순서로 고른다. 둘 다 없으면 None (전역 값을 쓴다)."""
        return target.timeout_seconds if target.timeout_seconds is not None else self.timeout_seconds


class Price(_Strict):
    """1M 토큰당 USD."""

    input: float = Field(ge=0)
    output: float = Field(ge=0)


class AIMDConfig(_Strict):
    initial_limit: float = Field(default=4, gt=0)
    min_limit: float = Field(default=1, gt=0)
    max_limit: float = Field(default=32, gt=0)
    additive_increase: float = Field(default=1, gt=0)
    multiplicative_decrease: float = Field(default=0.5, gt=0, lt=1)
    # 슬롯이 빌 때까지 기다리는 최대 시간. 넘으면 다음 후보로 넘어간다
    acquire_timeout_seconds: float = Field(default=5, ge=0)

    @model_validator(mode="after")
    def _check_range(self) -> AIMDConfig:
        if not self.min_limit <= self.initial_limit <= self.max_limit:
            raise ValueError("aimd: min_limit <= initial_limit <= max_limit 이어야 함")
        return self


class CircuitBreakerConfig(_Strict):
    failure_threshold: int = Field(default=5, ge=1)
    open_seconds: float = Field(default=30, gt=0)
    half_open_max_calls: int = Field(default=1, ge=1)


class ResilienceConfig(_Strict):
    aimd: AIMDConfig = Field(default_factory=AIMDConfig)
    circuit_breaker: CircuitBreakerConfig = Field(default_factory=CircuitBreakerConfig)
    # 한 후보에 대한 응답(스트리밍은 첫 청크) 대기 시간
    timeout_seconds: float = Field(default=60, gt=0)


class ServerConfig(_Strict):
    # 이 환경 변수에 쉼표로 구분한 키를 넣으면 게이트웨이 앞단 인증을 켠다. 비어 있으면 인증 없음
    api_keys_env: str | None = "GATEWAY_API_KEYS"
    log_level: str = "INFO"
    # 인증을 켰을 때 /healthz 를 뺀 모든 경로(/metrics, /readyz, /docs 등)에 키를 요구할지. False 면 /v1/* 만.
    # 제공사·모델 이름과 비용이 보여서 기본은 요구한다
    protect_ops: bool = True
    # 요청 본문 상한. 이미지를 base64 로 넣는 요청을 생각해 넉넉하게 둔다
    max_body_bytes: int = Field(default=20 * 1024 * 1024, gt=0)
    # 요청 하나의 출력 토큰 상한. 넘으면 400, 요청에 값이 없으면 이 값을 넣는다. None 이면 제한 없음
    max_output_tokens: int | None = Field(default=None, gt=0)


class GatewayConfig(_Strict):
    server: ServerConfig = Field(default_factory=ServerConfig)
    providers: dict[str, ProviderConfig]
    models: dict[str, ModelRoute]
    # 키: "provider/model" 또는 "provider/*" (그 provider 의 모든 모델)
    pricing: dict[str, Price] = Field(default_factory=dict)
    resilience: ResilienceConfig = Field(default_factory=ResilienceConfig)

    @model_validator(mode="after")
    def _check_references(self) -> GatewayConfig:
        for alias, route in self.models.items():
            for t in route.targets():
                if t.provider not in self.providers:
                    raise ValueError(f"models.{alias}: 정의되지 않은 provider '{t.provider}'")
                # 어댑터의 HTTP 클라이언트가 전역 값으로 끊기 때문에 그보다 길게 잡아도 효과가 없다
                limit = self.resilience.timeout_seconds
                if (timeout := route.timeout_for(t)) is not None and timeout > limit:
                    raise ValueError(
                        f"models.{alias}: {t.provider}/{t.model} 의 timeout_seconds({timeout})가 "
                        f"resilience.timeout_seconds({limit})보다 김"
                    )
        for key in self.pricing:
            if "/" not in key:
                raise ValueError(f"pricing 키는 'provider/model' 형식이어야 함: {key!r}")
        return self


def provider_options(name: str, cfg: ProviderConfig, env: Mapping[str, str]) -> dict[str, Any] | None:
    """어댑터 생성자에 넘길 인자를 만든다. 필요한 환경 변수가 비어 있으면 None (그 provider 는 끔)."""
    opts: dict[str, Any] = dict(cfg.options)
    if cfg.api_key_env:
        key = env.get(cfg.api_key_env, "").strip()
        if not key:
            log.warning("provider %s: 환경 변수 %s 가 비어 있어 비활성화", name, cfg.api_key_env)
            return None
        opts["api_key"] = key
    base_url = cfg.base_url
    if cfg.base_url_env:
        base_url = env.get(cfg.base_url_env, "").strip() or base_url
    if base_url:
        opts["base_url"] = base_url
    if cfg.type == "vllm" and "base_url" not in opts:
        log.warning("provider %s: vllm 은 base_url 이 필요해서 비활성화", name)
        return None
    return opts


def load_config(path: str | os.PathLike[str]) -> GatewayConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return GatewayConfig.model_validate(data)
