"""검수 결과 형식과 파싱.

리뷰어에게 아래 JSON 만 내도록 요구한다. 형식이 정해져 있어야
(1) 지적 목록을 그대로 개발자에게 돌려줄 수 있고 (2) 지적 수와 종류를 셀 수 있다.

    {
      "verdict": "pass" | "fix",
      "summary": "한두 문장",
      "issues": [
        {"severity": "high|medium|low", "category": "bug|test|security|performance|style|other",
         "file": "경로", "line": 12, "message": "무엇이 왜 문제인지"}
      ]
    }
"""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

Category = Literal["bug", "test", "security", "performance", "style", "other"]
Severity = Literal["high", "medium", "low"]

CATEGORIES: tuple[str, ...] = ("bug", "test", "security", "performance", "style", "other")


class ReviewIssue(BaseModel):
    severity: Severity = "medium"
    category: Category = "other"
    file: str | None = None
    line: int | None = None
    message: str

    @field_validator("category", mode="before")
    @classmethod
    def _unknown_category(cls, v: object) -> object:
        # 모델이 목록에 없는 분류를 내도 버리지 않고 other 로 받는다
        return v if v in CATEGORIES else "other"

    @field_validator("severity", mode="before")
    @classmethod
    def _unknown_severity(cls, v: object) -> object:
        return v if v in ("high", "medium", "low") else "medium"

    def render(self) -> str:
        loc = f"{self.file}:{self.line}" if self.file and self.line else (self.file or "-")
        return f"[{self.severity}/{self.category}] {loc} {self.message}"


class ReviewResult(BaseModel):
    verdict: Literal["pass", "fix"]
    summary: str = ""
    issues: list[ReviewIssue] = Field(default_factory=list)

    @property
    def blocking(self) -> list[ReviewIssue]:
        """수정이 필요한 지적 (low 는 참고용으로 보고 통과를 막지 않는다)."""
        return [i for i in self.issues if i.severity != "low"]


class ReviewParseError(ValueError):
    pass


_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.S)


def parse_review(text: str) -> ReviewResult:
    """모델 출력에서 JSON 을 찾아 ReviewResult 로. 코드 블록 → 가장 바깥 {...} 순서로 시도."""
    candidates = [m.group(1) for m in _FENCE.finditer(text)]
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    last_error: Exception | None = None
    for raw in candidates:
        try:
            return ReviewResult.model_validate(json.loads(raw))
        except (ValueError, ValidationError) as e:
            last_error = e
    raise ReviewParseError(f"review output is not valid JSON: {last_error}")
