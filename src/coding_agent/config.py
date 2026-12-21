"""에이전트 설정 (config/agent.yaml)."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GatewaySettings(_Strict):
    base_url: str = "http://localhost:8000/v1"
    api_key_env: str | None = "GATEWAY_API_KEY"  # 게이트웨이 인증을 켰을 때만 필요
    timeout_seconds: float = 300


class RoleSettings(_Strict):
    alias: str  # 게이트웨이 별칭
    prompt: str  # 시스템 프롬프트 파일 (설정 파일 기준 상대 경로 가능)
    temperature: float | None = None
    max_tokens: int | None = 8192


class LoopSettings(_Strict):
    max_review_rounds: int = Field(default=3, ge=1)


class AgentConfig(_Strict):
    gateway: GatewaySettings = Field(default_factory=GatewaySettings)
    roles: dict[str, RoleSettings]
    loop: LoopSettings = Field(default_factory=LoopSettings)
    workspace_dir: str = "./.workspace"
    trace_dir: str = "./traces"
    # 검수 전에 작업 폴더에서 돌릴 테스트 명령 (없으면 테스트 없이 리뷰만)
    test_command: str | None = "python -m pytest -q"
    test_timeout_seconds: float = 120


def load_agent_config(path: str | Path) -> tuple[AgentConfig, Path]:
    """설정과, 상대 경로의 기준이 되는 폴더를 돌려준다."""
    p = Path(path)
    cfg = AgentConfig.model_validate(yaml.safe_load(p.read_text(encoding="utf-8")) or {})
    return cfg, p.resolve().parent.parent  # config/agent.yaml → 저장소 루트
