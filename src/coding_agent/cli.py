"""실행 진입점.

    python -m coding_agent.cli "작업 설명"
    python -m coding_agent.cli @tasks/my_task.md --workspace ./.workspace/my_task
    python -m coding_agent.cli "..." --single dev      # 모든 역할을 dev 별칭 하나로 (비교 실험)
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from coding_agent.config import load_agent_config
from coding_agent.gateway_client import GatewayClient
from coding_agent.orchestrator import Orchestrator
from coding_agent.roles import load_roles, single_model
from coding_agent.tracelog import TraceLog
from coding_agent.workspace import Workspace


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="역할 분담 코딩 에이전트")
    ap.add_argument("task", help="작업 설명, 또는 @파일경로")
    ap.add_argument("--config", default="config/agent.yaml")
    ap.add_argument("--workspace", help="작업 폴더 (기본: 설정의 workspace_dir)")
    ap.add_argument("--single", metavar="ALIAS", help="모든 역할을 이 별칭 하나로 실행")
    ap.add_argument("--rounds", type=int, help="최대 검수 횟수 덮어쓰기")
    ap.add_argument("--no-tests", action="store_true", help="테스트 명령 실행 안 함")
    ap.add_argument("--no-docs", action="store_true", help="문서 단계 건너뜀")
    args = ap.parse_args(argv)

    task = Path(args.task[1:]).read_text(encoding="utf-8") if args.task.startswith("@") else args.task
    cfg, base = load_agent_config(args.config)
    roles = load_roles(cfg, base)
    if args.single:
        roles = single_model(roles, args.single)
    key = os.environ.get(cfg.gateway.api_key_env or "", "") or None
    client = GatewayClient(cfg.gateway.base_url, key, timeout=cfg.gateway.timeout_seconds)
    ws = Workspace(args.workspace or cfg.workspace_dir)
    trace = TraceLog(cfg.trace_dir)

    result = Orchestrator(
        client, roles, ws, trace,
        max_review_rounds=args.rounds or cfg.loop.max_review_rounds,
        test_command=None if args.no_tests else cfg.test_command,
        test_timeout=cfg.test_timeout_seconds,
        write_docs=not args.no_docs,
    ).run(task)

    status = "PASS" if result.passed else "NOT PASSED"
    print(f"{status} | 검수 {result.rounds}회 | 지적 {result.issues_total}개 "
          f"{dict(result.issues_by_category)} | 호출 {result.calls}회, 폴백 {result.fallbacks}회 "
          f"| 비용 ${result.cost_usd:.4f} (모름 {result.cost_unknown_calls}회)")
    print(f"작업 폴더: {ws.root}\n실행 기록: {trace.path}")
    for issue in result.remaining_issues:
        print("  남은 지적:", issue.render())
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
