"""역할 정의.

역할 = (게이트웨이 별칭, 시스템 프롬프트, 생성 옵션). 모델 이름은 여기 없다.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from coding_agent.config import AgentConfig

REQUIRED_ROLES = ("developer", "reviewer", "documenter")


@dataclass(frozen=True)
class Role:
    name: str
    alias: str
    system_prompt: str
    temperature: float | None = None
    max_tokens: int | None = None


def load_roles(cfg: AgentConfig, base_dir: Path) -> dict[str, Role]:
    missing = [r for r in REQUIRED_ROLES if r not in cfg.roles]
    if missing:
        raise ValueError(f"agent config: roles 에 {missing} 가 없음")
    roles: dict[str, Role] = {}
    for name, rs in cfg.roles.items():
        prompt_path = Path(rs.prompt)
        if not prompt_path.is_absolute():
            prompt_path = base_dir / prompt_path
        roles[name] = Role(name, rs.alias, prompt_path.read_text(encoding="utf-8"),
                           rs.temperature, rs.max_tokens)
    return roles


def single_model(roles: dict[str, Role], alias: str) -> dict[str, Role]:
    """비교 실험용: 모든 역할을 같은 별칭(같은 모델)으로 바꾼다. 프롬프트는 그대로."""
    return {name: replace(role, alias=alias) for name, role in roles.items()}
