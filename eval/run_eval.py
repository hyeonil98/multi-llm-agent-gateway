"""에이전트 평가: 같은 과제를 '역할 분담'과 '단일 모델'로 돌려 비교하고, 미리 정한 기준으로 판정한다.

    python eval/run_eval.py                          # 모든 과제 × 두 모드
    python eval/run_eval.py --tasks 001-lru-cache --modes roles
    python eval/run_eval.py --repeat 2 --save
    python eval/run_eval.py --first-only --repeat 3  # 1회차 개발만 (과제 고르기용, 검수 없음)

모드
- roles  : 설정대로 developer=dev, reviewer=review, documenter=docs
- single : 모든 역할을 --single-alias 하나로 (같은 모델이 쓰고 검수)

진행 (과제 × 반복마다)
1. 새 작업 폴더에 과제의 starter/ (기존 코드, 있으면)를 복사한다
2. 1회차 개발을 한 번만 한다. 1회차는 두 모드 모두 developer=dev 라서 모드와 무관하다
3. 그 결과를 모드마다 복사해 검수·수정을 이어간다 (같은 출발점에서 검수 방식만 다르다)
4. 숨은 테스트(tasks/*/tests)로 1회차 결과와 모드별 최종 결과를 채점한다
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
import traceback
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


def cost_text(usd: float, unknown_calls: int) -> str:
    """가격표에 없는 호출이 섞이면 실제보다 싸 보이므로 빠진 호출 수를 함께 적는다."""
    return f"${usd:.3f}" + (f" (+모름 {unknown_calls}회)" if unknown_calls else "")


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
    ap.add_argument("--max-cost-usd", type=float, help="누적 비용이 이 값에 닿으면 다음 과제를 시작하지 않음")
    ap.add_argument("--out", default=str(ROOT / ".eval_runs"), help="작업 폴더들을 만들 위치")
    ap.add_argument("--save", action="store_true", help="docs/measurements/ 에 결과 저장")
    ap.add_argument("--no-docs", action="store_true", help="문서 단계를 건너뜀 (숨은 테스트 채점에 영향 없음)")
    ap.add_argument("--first-only", action="store_true",
                    help="1회차 개발만 하고 채점. 검수·수정과 판정은 하지 않음 (실패하는 과제 고르기용)")
    args = ap.parse_args()

    cfg, base = load_agent_config(args.config)
    base_roles = load_roles(cfg, base)
    key = os.environ.get(cfg.gateway.api_key_env or "", "") or None
    client = GatewayClient(cfg.gateway.base_url, key, timeout=cfg.gateway.timeout_seconds)
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    trace_dir = ROOT / cfg.trace_dir / f"eval_{stamp}"

    names = args.tasks.split(",") if args.tasks else sorted(p.name for p in TASKS_DIR.iterdir() if p.is_dir())
    modes = [] if args.first_only else [m.strip() for m in args.modes.split(",")]
    mode_roles = {m: single_model(base_roles, args.single_alias) if m == "single" else base_roles for m in modes}
    rows: list[str] = []
    stats: dict[str, ModeStats] = {m: ModeStats() for m in modes}
    by_diff: dict[tuple[str, str], list[int]] = {}  # (mode, 난이도) -> [통과, 유효 실행]
    first = {"runs": 0, "passed": 0, "tokens": 0, "wall_s": 0.0, "infra": 0}  # 공유 1회차
    first_rows: list[str] = []
    # 과제 -> [통과, 테스트 실패, 에이전트 중단, 인프라 중단]
    first_by_task: dict[str, list[int]] = {n: [0, 0, 0, 0] for n in names}
    rescued = {m: 0 for m in modes}  # 1회차 실패 → 최종 통과
    broken = {m: 0 for m in modes}   # 1회차 통과 → 최종 실패
    cost = {m: [0.0, 0] for m in modes}  # [USD, 가격을 모르는 호출 수]. 토큰처럼 공유 1회차 몫을 포함
    spent = [0.0]  # 실제로 쓴 비용 (공유 1회차는 한 번만 센다)
    run_root = Path(args.out) / stamp

    def new_orch(roles, ws, trace):
        return Orchestrator(client, roles, ws, trace, max_review_rounds=cfg.loop.max_review_rounds,
                            test_command=cfg.test_command, test_timeout=cfg.test_timeout_seconds,
                            write_docs=not args.no_docs)

    def run_unit(name: str, rep: int) -> None:
        task_dir = TASKS_DIR / name
        task = (task_dir / "task.md").read_text(encoding="utf-8")
        diff = difficulty(task_dir)
        suffix = f"{name}_r{rep}"
        # 1. 공유 1회차
        base = Workspace(run_root / "shared" / suffix)
        if (task_dir / "starter").is_dir():
            shutil.copytree(task_dir / "starter", base.root, dirs_exist_ok=True)
        trace = TraceLog(trace_dir, run_id=f"shared_{suffix}")
        orch0 = new_orch(base_roles, base, trace)
        t0 = time.monotonic()
        shared_status, shared_error = "ok", None
        try:
            orch0.develop_first(task)
        except INFRA_ERRORS as e:
            shared_status, shared_error = f"infra:{type(e).__name__}", str(e)
        except (AgentError, ValueError) as e:
            shared_status, shared_error = f"agent:{type(e).__name__}", str(e)
        shared_wall = time.monotonic() - t0
        spent[0] += orch0._result.cost_usd
        shared_tokens = orch0._result.tokens
        shared_cost, shared_unknown = orch0._result.cost_usd, orch0._result.cost_unknown_calls
        first_ok = False
        if not shared_status.startswith("infra:"):
            first_ok = score(base.fork(run_root / "first_scored" / suffix), task_dir,
                             cfg.test_timeout_seconds) and shared_status == "ok"
            first["runs"] += 1
            first["passed"] += first_ok
        else:
            first["infra"] += 1
        kind = (3 if shared_status.startswith("infra:") else 2 if shared_status != "ok" else 0 if first_ok else 1)
        first_by_task[name][kind] += 1
        first_mark = ("O", "X", f"X ({shared_status})", f"- ({shared_status})")[kind]
        first_rows.append(f"| {name} | {diff} | {rep} | {first_mark} | {shared_tokens:,} | "
                          f"{cost_text(shared_cost, shared_unknown)} | {shared_wall:.0f} |")
        first["tokens"] += shared_tokens
        first["wall_s"] += shared_wall
        trace.write("eval_first", task=name, rep=rep, status=shared_status, error=shared_error,
                    hidden_tests_passed=first_ok, tokens=shared_tokens, wall_s=round(shared_wall, 1),
                    cost_usd=round(shared_cost, 6), cost_unknown_calls=shared_unknown)
        print(f"[{suffix}] 1회차 {shared_status} 숨은 테스트 {'O' if first_ok else 'X'} "
              f"({shared_tokens:,} 토큰, {shared_wall:.0f}s)", flush=True)

        # 2. 모드별 이어가기
        for mode in modes:
            s = stats[mode]
            ws = base.fork(run_root / mode / suffix)
            trace = TraceLog(trace_dir, run_id=f"{mode}_{suffix}")
            orch = new_orch(mode_roles[mode], ws, trace)
            status, error = shared_status, shared_error
            t0 = time.monotonic()
            if status == "ok":
                try:
                    orch.refine(task)
                except INFRA_ERRORS as e:
                    status, error = f"infra:{type(e).__name__}", str(e)
                except (AgentError, ValueError) as e:  # 형식 오류 등 에이전트 쪽 실패 → 실패로 센다
                    status, error = f"agent:{type(e).__name__}", str(e)
            wall = shared_wall + time.monotonic() - t0
            r = orch._result
            spent[0] += r.cost_usd
            tokens = shared_tokens + r.tokens
            run_cost, run_unknown = shared_cost + r.cost_usd, shared_unknown + r.cost_unknown_calls
            hidden_ok = not status.startswith("infra:") and score(ws, task_dir, cfg.test_timeout_seconds)
            # 에이전트가 중단되면 남은 코드가 숨은 테스트를 통과해도 실패로 센다 (평가 절차 2절)
            passed = hidden_ok and status == "ok"
            trace.write("eval", task=name, mode=mode, rep=rep, status=status, error=error,
                        first_passed=first_ok, hidden_tests_passed=hidden_ok, passed=passed,
                        wall_s=round(wall, 1), tokens=tokens,
                        cost_usd=round(run_cost, 6), cost_unknown_calls=run_unknown)

            s.runs += 1
            if status.startswith("infra:"):
                s.infra_errors += 1
            else:
                s.agent_errors += status.startswith("agent:")
                s.passed += passed
                rescued[mode] += passed and not first_ok
                broken[mode] += first_ok and not passed
                d = by_diff.setdefault((mode, diff), [0, 0])
                d[0] += passed
                d[1] += 1
            s.tokens += tokens
            cost[mode][0] += run_cost
            cost[mode][1] += run_unknown
            s.wall_s += wall
            s.rounds += r.rounds
            s.issues += r.issues_total
            s.fallbacks += r.fallbacks

            cats = " ".join(f"{c}:{r.issues_by_category[c]}" for c in CATEGORIES if r.issues_by_category[c])
            infra = status.startswith("infra:")
            mark = "-" if infra else ("O" if hidden_ok else "X")
            note = "" if status == "ok" else f" ({status}{', 실패로 셈' if hidden_ok else ''})"
            rows.append(f"| {name} | {diff} | {mode} | {rep} | {'-' if infra else ('O' if first_ok else 'X')} | "
                        f"{mark}{note} | {'O' if r.passed else 'X'} | "
                        f"{r.rounds} | {r.issues_total} | {cats or '-'} | {r.fallbacks} | "
                        f"{tokens:,} | {cost_text(run_cost, run_unknown)} | {wall:.0f} |")
            print(rows[-1], flush=True)

    units = [(name, rep) for name in names for rep in range(1, args.repeat + 1)]
    stopped = ""  # 끝까지 못 간 이유. 비어 있지 않으면 판정하지 않는다
    for done, (name, rep) in enumerate(units, 1):
        try:
            run_unit(name, rep)
        except KeyboardInterrupt:
            stopped = f"사용자 중단 ({name}_r{rep} 도중)"
        except Exception as e:  # noqa: BLE001 - 이미 쓴 비용의 결과를 잃지 않도록 여기까지를 보고한다
            traceback.print_exc()
            stopped = f"오류 {type(e).__name__} ({name}_r{rep} 도중)"
        print(f"진행 {done}/{len(units)}, 누적 비용 ${spent[0]:.2f}", flush=True)
        if not stopped and done < len(units):
            # 인프라 중단이 허용치를 넘으면 끝까지 돌려도 무효이므로 더 쓰지 않는다
            limit = Criteria().max_infra_error_rate * len(units)
            if first["infra"] > limit or any(s.infra_errors > limit for s in stats.values()):
                stopped = f"인프라 중단이 허용치 초과 ({done}/{len(units)} 실행 뒤)"
            elif args.max_cost_usd is not None and spent[0] >= args.max_cost_usd:
                stopped = f"비용 상한 ${args.max_cost_usd:g} 도달 ({done}/{len(units)} 실행 뒤)"
        if stopped:
            break

    header = ("| 과제 | 난이도 | 모드 | 반복 | 1회차 숨은 테스트 | 최종 숨은 테스트 | 검수 통과 | "
              "검수 횟수 | 지적 수 | 지적 분류 | 폴백 | 토큰 | 비용 | 시간 s |\n" + "|---" * 14 + "|")
    summary = ["| 모드 | 통과율 | 인프라 중단 | 에이전트 중단 | 실행당 토큰 | 실행당 비용 | 실행당 시간 s | "
               "평균 검수 횟수 | 실행당 지적 | 폴백 합계 | 검수로 살림 | 검수로 망침 |",
               "|---" * 12 + "|"]
    for mode, s in stats.items():
        n = max(s.runs, 1)
        summary.append(f"| {mode} | {s.pass_rate * 100:.0f}% ({s.passed}/{s.valid_runs}) | {s.infra_errors} | "
                       f"{s.agent_errors} | {s.tokens // n:,} | {cost_text(cost[mode][0] / n, cost[mode][1])} | "
                       f"{s.wall_s / n:.0f} | {s.rounds / n:.1f} | "
                       f"{s.issues / n:.1f} | {s.fallbacks} | {rescued[mode]} | {broken[mode]} |")
    diffs = [d for d in ("easy", "medium", "hard", "?") if any(k[1] == d for k in by_diff)]
    diff_table = ["| 난이도 | " + " | ".join(modes) + " |", "|---|" + "---|" * len(modes)]
    for d in diffs:
        cells = [f"{by_diff[(m, d)][0]}/{by_diff[(m, d)][1]}" if (m, d) in by_diff else "-" for m in modes]
        diff_table.append(f"| {d} | " + " | ".join(cells) + " |")

    verdict_md = ""
    if stopped:
        verdict_md = f"## 판정: 없음 (중단)\n\n- {stopped}. 끝까지 돌지 않아 결론을 내지 않는다\n"
    elif args.first_only:
        verdict_md = "## 판정: 없음 (1회차만 실행)\n\n- 과제를 고르기 위한 실행이라 두 방식을 비교하지 않는다\n"
    elif "roles" in stats and "single" in stats:
        c = Criteria()
        v = judge(stats["roles"], stats["single"], len(names), c)
        ratio = (f"{stats['roles'].tokens / stats['single'].tokens:.2f}배" if stats["single"].tokens
                 else "계산 불가")
        roles_usd, single_usd = cost["roles"][0], cost["single"][0]
        cost_ratio = (f"{roles_usd / single_usd:.2f}배" if single_usd and not cost["roles"][1] + cost["single"][1]
                      else "계산 불가 (가격을 모르는 호출이 있거나 비용이 0)")
        verdict_md = (f"## 판정: {v.label}\n\n" + "".join(f"- {x}\n" for x in v.reasons) +
                      f"- 토큰: roles 는 single 의 {ratio}\n"
                      f"- 비용: roles 는 single 의 {cost_ratio}\n"
                      "- 기준 ([평가 절차](../eval-protocol.md#4-판정-규칙)): "
                      f"인프라 중단 {c.max_infra_error_rate:.0%} 이하, "
                      f"과제 {c.min_tasks}개 이상, 우세는 통과 수 {c.min_pass_diff} 이상 "
                      f"그리고 통과율 {c.min_rate_diff * 100:.0f}%p 이상 차이\n")

    fr = first["runs"] or 1
    first_md = (f"\n## 공유 1회차 (검수 전)\n\n- 숨은 테스트 통과 {first['passed']}/{first['runs']} "
                f"({first['passed'] / fr * 100:.0f}%) — 검수 없이 1회차 결과만 냈을 때의 기준선\n"
                f"- 실행당 토큰 {first['tokens'] // fr:,}, 실행당 시간 {first['wall_s'] / fr:.0f}s "
                "(모드별 토큰·시간에 포함됨)\n"
                + ("" if args.first_only else
                   "- 검수로 살림: 1회차 실패 → 최종 통과. 검수로 망침: 1회차 통과 → 최종 실패\n"))
    spent_md = f"\n- 전체 실제 비용: ${spent[0]:.2f} (공유 1회차는 한 번만 셈)\n"
    first_tables = ("\n## 과제별 1회차\n\n| 과제 | 통과 | 테스트 실패 | 에이전트 중단 | 인프라 중단 |\n" +
                    "|---" * 5 + "|\n" +
                    "".join(f"| {n} | " + " | ".join(map(str, v)) + " |\n" for n, v in first_by_task.items()) +
                    "\n## 1회차 실행별\n\n| 과제 | 난이도 | 반복 | 숨은 테스트 | 토큰 | 비용 | 시간 s |\n" +
                    "|---" * 7 + "|\n" + "\n".join(first_rows) + "\n")
    if args.first_only:
        text = verdict_md + spent_md + first_md + first_tables
    else:
        text = (verdict_md + spent_md + first_md + "\n## 모드별\n\n" + "\n".join(summary) + "\n\n## 난이도별 통과\n\n" +
                "\n".join(diff_table) + "\n\n## 실행별\n\n" + header + "\n" + "\n".join(rows) + "\n")
    print("\n" + text)
    print(f"실행 기록: {trace_dir}")
    if args.save:
        path = ROOT / "docs" / "measurements" / f"{stamp}_agent-eval.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        aliases = {k: v.alias for k, v in base_roles.items()}
        mode_text = "1회차만" if args.first_only else f"{args.modes} (single 별칭: {args.single_alias})"
        path.write_text(f"# 에이전트 평가 {stamp}\n\n- 모드: {mode_text}\n"
                        f"- roles 별칭: {aliases}\n- 과제 {len(names)}개 × 반복 {args.repeat}회, "
                        f"최대 검수 횟수 {cfg.loop.max_review_rounds}, 문서 단계 {'끔' if args.no_docs else '켬'}\n"
                        "- 1회차 개발은 한 번만 하고 두 모드가 같은 결과에서 이어감 "
                        "([평가 절차 5절](../eval-protocol.md#5-1회차-공유-2026-12-23-부터))\n"
                        f"- 숨은 테스트 '-': 인프라 중단이라 채점하지 않음 (통과율 분모에서 제외)\n\n{text}\n"
                        f"## 해석\n\n(사람이 적는다: 판정의 원인, 과제별로 갈린 곳, 다음에 바꿀 것)\n",
                        encoding="utf-8")
        print(f"saved: {path.relative_to(ROOT)}")
    return 1 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
