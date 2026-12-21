"""에이전트 평가: 같은 과제를 '역할 분담'과 '단일 모델'로 돌려 비교한다.

    python eval/run_eval.py                          # 모든 과제 × 두 모드
    python eval/run_eval.py --tasks 001-lru-cache --modes roles
    python eval/run_eval.py --single-alias dev --save

모드
- roles  : 설정대로 developer=dev, reviewer=review, documenter=docs
- single : 모든 역할을 --single-alias 하나로 (같은 모델이 쓰고 검수)

과제마다 새 작업 폴더에서 에이전트를 돌린 뒤, 숨은 테스트(tasks/*/tests)를 복사해서 채점한다.
게이트웨이가 떠 있어야 한다.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from coding_agent.config import load_agent_config  # noqa: E402
from coding_agent.gateway_client import GatewayClient  # noqa: E402
from coding_agent.orchestrator import AgentError, Orchestrator  # noqa: E402
from coding_agent.review import CATEGORIES  # noqa: E402
from coding_agent.roles import load_roles, single_model  # noqa: E402
from coding_agent.tracelog import TraceLog  # noqa: E402
from coding_agent.workspace import Workspace  # noqa: E402

TASKS_DIR = ROOT / "eval" / "tasks"


def score(ws: Workspace, task_dir: Path, timeout: float) -> bool:
    hidden = ws.root / "_eval_tests"
    shutil.rmtree(hidden, ignore_errors=True)
    shutil.copytree(task_dir / "tests", hidden)
    run = ws.run(f"python -m pytest -q {hidden.name} -p no:cacheprovider", timeout)
    return run.ok


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(ROOT / "config" / "agent.yaml"))
    ap.add_argument("--tasks", help="쉼표로 구분한 과제 폴더 이름 (기본: 전부)")
    ap.add_argument("--modes", default="roles,single")
    ap.add_argument("--single-alias", default="dev")
    ap.add_argument("--out", default=str(ROOT / ".eval_runs"), help="작업 폴더들을 만들 위치")
    ap.add_argument("--save", action="store_true", help="docs/measurements/ 에 결과 저장")
    args = ap.parse_args()

    cfg, base = load_agent_config(args.config)
    base_roles = load_roles(cfg, base)
    key = os.environ.get(cfg.gateway.api_key_env or "", "") or None
    client = GatewayClient(cfg.gateway.base_url, key, timeout=cfg.gateway.timeout_seconds)
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    trace_dir = ROOT / cfg.trace_dir / f"eval_{stamp}"

    names = args.tasks.split(",") if args.tasks else sorted(p.name for p in TASKS_DIR.iterdir() if p.is_dir())
    rows: list[str] = []
    totals: dict[str, dict[str, float]] = {}
    for mode in [m.strip() for m in args.modes.split(",")]:
        roles = single_model(base_roles, args.single_alias) if mode == "single" else base_roles
        t = totals.setdefault(mode, {"tasks": 0, "passed": 0, "rounds": 0, "issues": 0, "cost": 0.0,
                                     "fallbacks": 0})
        for name in names:
            task_dir = TASKS_DIR / name
            ws_dir = Path(args.out) / stamp / mode / name
            ws = Workspace(ws_dir)
            trace = TraceLog(trace_dir, run_id=f"{mode}_{name}")
            orch = Orchestrator(client, roles, ws, trace,
                                max_review_rounds=cfg.loop.max_review_rounds,
                                test_command=cfg.test_command, test_timeout=cfg.test_timeout_seconds)
            try:
                r = orch.run((task_dir / "task.md").read_text(encoding="utf-8"))
                hidden_ok = score(ws, task_dir, cfg.test_timeout_seconds)
                err = ""
            except (AgentError, ValueError) as e:  # 형식 오류 등으로 에이전트가 중단된 경우
                r, hidden_ok, err = orch._result, False, f" ({type(e).__name__})"
            trace.write("eval", task=name, mode=mode, hidden_tests_passed=hidden_ok)
            cats = " ".join(f"{c}:{r.issues_by_category[c]}" for c in CATEGORIES if r.issues_by_category[c])
            rows.append(f"| {name} | {mode} | {'O' if hidden_ok else 'X'}{err} | "
                        f"{'O' if r.passed else 'X'} | {r.rounds} | {r.issues_total} | {cats or '-'} | "
                        f"{r.fallbacks} | {r.cost_usd:.4f}{'+?' if r.cost_unknown_calls else ''} |")
            t["tasks"] += 1
            t["passed"] += hidden_ok
            t["rounds"] += r.rounds
            t["issues"] += r.issues_total
            t["cost"] += r.cost_usd
            t["fallbacks"] += r.fallbacks
            print(rows[-1], flush=True)

    header = ("| 과제 | 모드 | 숨은 테스트 | 검수 통과 | 검수 횟수 | 지적 수 | 지적 분류 | 폴백 | 비용 USD |\n"
              "|---|---|---|---|---|---|---|---|---|")
    summary = ["| 모드 | 과제 통과율 | 평균 검수 횟수 | 과제당 지적 | 폴백 합계 | 과제당 비용 USD |",
               "|---|---|---|---|---|---|"]
    for mode, t in totals.items():
        n = max(t["tasks"], 1)
        summary.append(f"| {mode} | {t['passed'] / n * 100:.0f}% ({int(t['passed'])}/{int(t['tasks'])}) | "
                       f"{t['rounds'] / n:.1f} | {t['issues'] / n:.1f} | {int(t['fallbacks'])} | "
                       f"{t['cost'] / n:.4f} |")
    text = header + "\n" + "\n".join(rows) + "\n\n" + "\n".join(summary) + "\n"
    print("\n" + "\n".join(summary))
    print(f"실행 기록: {trace_dir}")
    if args.save:
        path = ROOT / "docs" / "measurements" / f"{stamp}_agent-eval.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        aliases = {k: v.alias for k, v in base_roles.items()}
        path.write_text(f"# 에이전트 평가 {stamp}\n\n- 모드: {args.modes} (single 별칭: {args.single_alias})\n"
                        f"- roles 별칭: {aliases}\n- 최대 검수 횟수: {cfg.loop.max_review_rounds}\n"
                        f"- 비용 '+?': 가격표에 없는 호출이 섞여 실제보다 적게 잡힘\n\n{text}",
                        encoding="utf-8")
        print(f"saved: {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
