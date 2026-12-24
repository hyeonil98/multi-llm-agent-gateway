"""실제 제공사 소량 부하 테스트. **API 비용이 든다.** 요청 수와 비용 상한을 작게 잡는다.

별칭마다 동시 요청 수를 올려 가며 짧은 요청을 보내고 성공률, 지연, 시도 결과, 비용을 적는다.
제공사의 한도를 찾는 시험이 아니라, 가짜 제공사로 잰 게이트웨이가 실제 응답에서도 정상인지 보는 용도다.

    GATEWAY_CONFIG=config/gateway.live.yaml uv run uvicorn gateway.main:create_app --factory --env-file .env --port 8030
    uv run python scripts/live_load.py --save
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import datetime as dt
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PROMPT = "HTTP 상태 코드 429가 무슨 뜻인지 한국어 두 문장으로 설명해 줘. (요청 번호 {i})"
HEADER = ("| 별칭 | 동시 | 성공 | P50 ms | P95 ms | 최대 ms | 처리량 req/s | 시도 결과 | 끝난 뒤 AIMD 한도 | 비용 |\n" +
          "|---" * 10 + "|")


@dataclass
class Step:
    alias: str
    concurrency: int
    latencies: list[float] = field(default_factory=list)  # 성공한 요청만
    outcomes: collections.Counter = field(default_factory=collections.Counter)
    errors: collections.Counter = field(default_factory=collections.Counter)
    sent: int = 0
    unknown_cost: int = 0
    cost: float = 0.0
    elapsed: float = 0.0
    limit: float | None = None

    def pct(self, p: float) -> str:
        xs = sorted(self.latencies)
        return f"{xs[round(p / 100 * (len(xs) - 1))] * 1000:,.0f}" if xs else "-"

    def row(self) -> str:
        outcomes = " ".join(f"{k}:{v}" for k, v in sorted(self.outcomes.items())) or "-"
        cost = f"${self.cost:.4f}" + (f" (+모름 {self.unknown_cost}회)" if self.unknown_cost else "")
        limit = "-" if self.limit is None else f"{self.limit:.1f}"
        return (f"| {self.alias} | {self.concurrency} | {len(self.latencies)}/{self.sent} | {self.pct(50)} | "
                f"{self.pct(95)} | {self.pct(100)} | {len(self.latencies) / self.elapsed:.2f} | {outcomes} | "
                f"{limit} | {cost} |")


async def run_step(client: httpx.AsyncClient, alias: str, concurrency: int, requests: int,
                   max_tokens: int, budget_left: float) -> Step:
    step = Step(alias, concurrency)
    pending = iter(range(requests))

    async def worker() -> None:
        for i in pending:  # 이터레이터를 나눠 쓰므로 전체 합이 requests 개다
            if step.cost >= budget_left:
                return
            step.sent += 1
            t0 = time.perf_counter()
            try:
                r = await client.post("/v1/chat/completions", json={
                    "model": alias, "max_tokens": max_tokens,
                    "messages": [{"role": "user", "content": PROMPT.format(i=i)}]})
            except httpx.HTTPError as e:
                step.errors[type(e).__name__] += 1
                continue
            for a in filter(None, r.headers.get("x-gateway-attempts", "").split(",")):
                step.outcomes[a.rsplit(":", 1)[1]] += 1
            if r.status_code != 200:
                step.errors[f"HTTP {r.status_code}"] += 1
                continue
            step.latencies.append(time.perf_counter() - t0)
            if (usd := r.headers.get("x-gateway-cost-usd")) is None:
                step.unknown_cost += 1
            else:
                step.cost += float(usd)
            finish = r.json()["choices"][0].get("finish_reason")
            if finish != "stop":
                step.errors[f"finish_reason={finish}"] += 1

    started = time.perf_counter()
    await asyncio.gather(*(worker() for _ in range(concurrency)))
    step.elapsed = time.perf_counter() - started
    return step


async def limit_of(client: httpx.AsyncClient, provider: str) -> float | None:
    data = (await client.get("/readyz")).json()
    return data["providers"].get(provider, {}).get("concurrency_limit")


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base-url", default="http://127.0.0.1:8030")
    ap.add_argument("--aliases", default="live-claude,live-gpt,live-gemini")
    ap.add_argument("--concurrency", default="1,4,8", help="쉼표로 구분한 동시 요청 수")
    ap.add_argument("--requests", type=int, default=16, help="별칭·동시 요청 수마다 보낼 요청 수")
    ap.add_argument("--max-tokens", type=int, default=1024)
    ap.add_argument("--max-cost-usd", type=float, default=1.0, help="누적 비용이 이 값에 닿으면 멈춤")
    ap.add_argument("--save", action="store_true", help="docs/measurements/ 에 저장")
    args = ap.parse_args()

    steps: list[Step] = []
    spent, stopped = 0.0, False
    plan = [(a.strip(), int(c)) for a in args.aliases.split(",") for c in args.concurrency.split(",")]
    async with httpx.AsyncClient(base_url=args.base_url, timeout=120) as client:
        print(HEADER)
        for alias, concurrency in plan:
            if spent >= args.max_cost_usd:
                stopped = True
                break
            s = await run_step(client, alias, concurrency, args.requests, args.max_tokens,
                               args.max_cost_usd - spent)
            s.limit = await limit_of(client, alias.removeprefix("live-"))
            spent += s.cost
            stopped |= s.sent < args.requests
            steps.append(s)
            print(s.row(), flush=True)

    notes = [f"- {s.alias} 동시 {s.concurrency}: {dict(s.errors)}" for s in steps if s.errors]
    summary = f"전체 비용 ${spent:.4f}" + (" (비용 상한에 닿아 중단)" if stopped else "")
    print("\n".join([summary, *notes]))
    if args.save:
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        path = ROOT / "docs" / "measurements" / f"{stamp}_live-load.md"
        path.write_text(
            f"# 실제 제공사 소량 부하 테스트 {stamp}\n\n"
            f"- 조건: 별칭과 동시 요청 수마다 {args.requests}건, max_tokens {args.max_tokens}, 일반 호출\n"
            f"- 명령: `python {' '.join(['scripts/live_load.py', *sys.argv[1:]])}`\n"
            f"- {summary}\n\n{HEADER}\n" + "\n".join(s.row() for s in steps) + "\n" +
            ("\n## 실패와 잘린 답\n\n" + "\n".join(notes) + "\n" if notes else ""), encoding="utf-8")
        print(f"saved: {path.relative_to(ROOT)}")
    return 1 if stopped else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
