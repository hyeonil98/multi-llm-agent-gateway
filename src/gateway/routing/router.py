"""라우터: 클라이언트가 부른 별칭(model) → 시도할 후보 목록.

예) "default" → [claude/claude-x, gpt/gpt-x, local/qwen]

서킷이 OPEN 인 후보를 거르는 일은 여기서 하지 않고 fallback 이 시도 직전에 한다.
OPEN 여부는 시간이 지나면 바뀌기 때문에, 목록을 만든 시점이 아니라 시도하는 시점에 봐야 정확하다.
"""

from __future__ import annotations

import logging
from collections.abc import Container, Mapping
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Candidate:
    provider: str
    model: str
    # 이 후보의 응답 대기 시간(초). None 이면 FallbackExecutor 의 전역 값
    timeout_seconds: float | None = None

    def __str__(self) -> str:
        return f"{self.provider}/{self.model}"


class UnknownModel(Exception):
    def __init__(self, alias: str) -> None:
        super().__init__(f"unknown model: {alias}")
        self.alias = alias


class Router:
    def __init__(self, routes: Mapping[str, list[Candidate]], available: Container[str]) -> None:
        """routes: 별칭 → 후보 목록(설정 순서), available: 실제로 켜진 provider 이름들."""
        self._routes: dict[str, list[Candidate]] = {}
        for alias, candidates in routes.items():
            usable = [c for c in candidates if c.provider in available]
            dropped = [str(c) for c in candidates if c.provider not in available]
            if dropped:
                log.warning("model %s: 꺼진 provider 후보 제외 %s", alias, dropped)
            if usable:
                self._routes[alias] = usable
            else:
                log.warning("model %s: 쓸 수 있는 후보가 없어 별칭을 비활성화", alias)

    @property
    def aliases(self) -> list[str]:
        return list(self._routes)

    def candidates(self, alias: str) -> list[Candidate]:
        try:
            return list(self._routes[alias])
        except KeyError:
            raise UnknownModel(alias) from None
