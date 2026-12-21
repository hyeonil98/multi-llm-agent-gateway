"""에이전트 평가: 같은 과제를 '역할 분담'과 '단일 모델'로 돌려 비교하고, 미리 정한 기준으로 판정한다.

    python eval/run_eval.py                          # 모든 과제 × 두 모드
    python eval/run_eval.py --tasks 001-lru-cache --modes roles
    python eval/run_eval.py --repeat 2 --save

모드
- roles  : 설정대로 developer=dev, reviewer=review, documenter=docs
- single : 모든 역할을 --single-alias 하나로 (같은 모델이 쓰고 검수)

과제마다 새 작업 폴더에서 에이전트를 돌린 뒤, 숨은 테스트(tasks/*/tests)를 복사해서 채점한다.
판정 기준: docs/eval-protocol.md, src/coding_agent/eval_criteria.py
게이트웨이가 떠 있어야 한다.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import shutil
import sys
import time
from pathlib import Path

import httpx
import openai
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from coding_agent.config import load_agent_config  # noqa: E402
from coding_agent.eval_criteria import Criteria, ModeStats, judge  # noqa: E402
from coding_agent.gateway_client import GatewayClient  # noqa: E402
from coding_agent.orchestrator import AgentError, Orchestrator  # noqa: E402
from coding_agent.review import CATEGORIES  # noqa: E402
from coding_agent.roles import load_roles, single_model  # noqa: E402
from coding_agent.tracelog import TraceLog  # noqa: E402
from coding_agent.workspace import Workspace  # noqa: E402

TASKS_DIR = ROOT / "eval" / "tasks"
# 게이트웨이·네트워크 쪽 실패. 에이전트 잘못이 아니므로 통과율 분모에서 뺀다
INFRA_ERRORS = (openai.APIError, httpx.HTTPError)


def score(ws: Workspace, task_dir: Path, timeout: float) -> bool:
    hidden = ws.root / "_eval_tests"
    shutil.rmtree(hidden, ignore_errors=True)
    shutil.copytree(task_dir / "tests", hidden)
    run = ws.run(f"python -m pytest -q {hidden.name} -p no:cacheprovider", timeout)
    return run.ok


def difficulty(task_dir: Path) -> str:
    meta = task_dir / "meta.yaml"
    return yaml.safe_load(meta.read_text(encoding="utf-8")).get("difficulty", "?") if meta.exists() else "?"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(ROOT / "config" / "agent.yaml"))
    ap.add_argument("--tasks", help="쉼표로 구분한 과제 폴더 이름 (기본: 전부)")
    ap.add_argument("--modes", default="roles,single")
    ap.add_argument("--single-alias", default="dev")
    ap.add_argument("--repeat", type=int, default=1, help="과제마다 반복 횟수")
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
    modes = [m.strip() for m in args.modes.split(",")]
    rows: list[str] = []
    stats: dict[str, ModeStats] = {m: ModeStats() for m in modes}
    by_diff: dict[tuple[str, str], list[int]] = {}  # (mode, 난이도) -> [통과, 유효 실행]
    for mode in modes:
        roles = single_model(base_roles, args.single_alias) if mode == "single" else base_roles
        s = stats[mode]
        for name in names:
            task_dir = TASKS_DIR / name
            diff = difficulty(task_dir)
            for rep in range(1, args.repeat + 1):
                run_id = f"{mode}_{name}" + (f"_r{rep}" if args.repeat > 1 else "")
                ws = Workspace(Path(args.out) / stamp / mode / f"{name}_r{rep}")
                trace = TraceLog(trace_dir, run_id=run_id)
                orch = Orchestrator(client, roles, ws, trace,
                                    max_review_rounds=cfg.loop.max_review_rounds,
                                    test_command=cfg.test_command, test_timeout=cfg.test_timeout_seconds)
                t0 = time.monotonic()
                status = "ok"
                try:
                    orch.run((task_dir / "task.md").read_text(encoding="utf-8"))
                except INFRA_ERRORS as e:
                    status = f"infra:{type(e).__name__}"
                except (AgentError, ValueError) as e:  # 형식 오류 등 에이전트 쪽 실패 → 실패로 센다
                    status = f"agent:{type(e).__name__}"
                wall = time.monotonic() - t0
                r = orch._result
                hidden_ok = (status == "ok" or status.startswith("agent:")) and \
                    score(ws, task_dir, cfg.test_timeout_seconds)
                trace.write("eval", task=name, mode=mode, rep=rep, status=status,
                            hidden_tests_passed=hidden_ok, wall_s=round(wall, 1), tokens=r.tokens)

                s.runs += 1
                if status.startswith("infra:"):
                    s.infra_errors += 1
                else:
                    s.agent_errors += status.startswith("agent:")
                    s.passed += hidden_ok
                    d = by_diff.setdefault((mode, diff), [0, 0])
                    d[0] += hidden_ok
                    d[1] += 1
                s.tokens += r.tokens
                s.wall_s += wall
                s.rounds += r.rounds
                s.issues += r.issues_total
                s.fallbacks += r.fallbacks

                cats = " ".join(f"{c}:{r.issues_by_category[c]}" for c in CATEGORIES if r.issues_by_category[c])
                mark = "-" if status.startswith("infra:") else ("O" if hidden_ok else "X")
                note = "" if status == "ok" else f" ({status})"
                rows.append(f"| {name} | {diff} | {mode} | {rep} | {mark}{note} | {'O' if r.passed else 'X'} | "
                            f"{r.rounds} | {r.issues_total} | {cats or '-'} | {r.fallbacks} | "
                            f"{r.tokens:,} | {wall:.0f} |")
                print(rows[-1], flush=True)

    header = ("| 과제 | 난이도 | 모드 | 반복 | 숨은 테스트 | 검수 통과 | 검수 횟수 | 지적 수 | 지적 분류 | 폴백 | "
              "토큰 | 시간 s |\n|---|---|---|---|---|---|---|---|---|---|---|---|")
    summary = ["| 모드 | 통과율 | 인프라 중단 | 에이전트 중단 | 실행당 토큰 | 실행당 시간 s | 평균 검수 횟수 | "
               "실행당 지적 | 폴백 합계 |", "|---|---|---|---|---|---|---|---|---|"]
    for mode, s in stats.items():
        n = max(s.runs, 1)
        summary.append(f"| {mode} | {s.pass_rate * 100:.0f}% ({s.passed}/{s.valid_runs}) | {s.infra_errors} | "
                       f"{s.agent_errors} | {s.tokens // n:,} | {s.wall_s / n:.0f} | {s.rounds / n:.1f} | "
                       f"{s.issues / n:.1f} | {s.fallbacks} |")
    diffs = [d for d in ("easy", "medium", "hard", "?") if any(k[1] == d for k in by_diff)]
    diff_table = ["| 난이도 | " + " | ".join(modes) + " |", "|---|" + "---|" * len(modes)]
    for d in diffs:
        cells = [f"{by_diff[(m, d)][0]}/{by_diff[(m, d)][1]}" if (m, d) in by_diff else "-" for m in modes]
        diff_table.append(f"| {d} | " + " | ".join(cells) + " |")

    verdict_md = ""
    if "roles" in stats and "single" in stats:
        c = Criteria()
        v = judge(stats["roles"], stats["single"], len(names), c)
        ratio = (f"{stats['roles'].tokens / stats['single'].tokens:.2f}배" if stats["single"].tokens
                 else "계산 불가")
        verdict_md = (f"## 판정: {v.label}\n\n" + "".join(f"- {x}\n" for x in v.reasons) +
                      f"- 토큰: roles 는 single 의 {ratio}\n"
                      "- 기준 ([평가 절차](../eval-protocol.md#4-판정-규칙)): "
                      f"인프라 중단 {c.max_infra_error_rate:.0%} 이하, "
                      f"과제 {c.min_tasks}개 이상, 우세는 통과 수 {c.min_pass_diff} 이상 "
                      f"그리고 통과율 {c.min_rate_diff * 100:.0f}%p 이상 차이\n")

    text = (verdict_md + "\n## 모드별\n\n" + "\n".join(summary) + "\n\n## 난이도별 통과\n\n" +
            "\n".join(diff_table) + "\n\n## 실행별\n\n" + header + "\n" + "\n".join(rows) + "\n")
    print("\n" + text)
    print(f"실행 기록: {trace_dir}")
    if args.save:
        path = ROOT / "docs" / "measurements" / f"{stamp}_agent-eval.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        aliases = {k: v.alias for k, v in base_roles.items()}
        path.write_text(f"# 에이전트 평가 {stamp}\n\n- 모드: {args.modes} (single 별칭: {args.single_alias})\n"
                        f"- roles 별칭: {aliases}\n- 과제 {len(names)}개 × 반복 {args.repeat}회, "
                        f"최대 검수 횟수 {cfg.loop.max_review_rounds}\n"
                        f"- 숨은 테스트 '-': 인프라 중단이라 채점하지 않음 (통과율 분모에서 제외)\n\n{text}\n"
                        f"## 해석\n\n(사람이 적는다: 판정의 원인, 과제별로 갈린 곳, 다음에 바꿀 것)\n",
                        encoding="utf-8")
        print(f"saved: {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
