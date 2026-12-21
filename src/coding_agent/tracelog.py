"""실행 기록 (JSONL).

한 줄에 한 단계. eval/run_eval.py 와 README '측정' 표의 원천 데이터다.
프롬프트·코드 본문은 남기지 않고 메타데이터만 남긴다 (용량, 민감 정보).
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from coding_agent.gateway_client import Completion


class TraceLog:
    def __init__(self, directory: str | Path, run_id: str | None = None) -> None:
        self.run_id = run_id or time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        self.path = Path(directory) / f"{self.run_id}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event: str, **fields: Any) -> None:
        record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "run_id": self.run_id, "event": event,
                  **fields}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    def call(self, step: str, round_: int, role: str, c: Completion, **extra: Any) -> None:
        self.write("llm_call", step=step, round=round_, role=role, alias=c.alias,
                   provider=c.provider, model=c.model, attempts=c.attempts, fell_back=c.fell_back,
                   prompt_tokens=c.prompt_tokens, completion_tokens=c.completion_tokens,
                   cost_usd=c.cost_usd, latency_s=round(c.latency_s, 3),
                   finish_reason=c.finish_reason, **extra)


def load(path: str | Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line]
