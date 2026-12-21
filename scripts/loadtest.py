"""부하 테스트: 같은 조건에서 '고정 동시성 / AIMD / AIMD+서킷+폴백'을 비교한다.

실제 API 대신 가짜 제공사(providers/fake.py)를 써서 조건을 마음대로 만들고 똑같이 재현한다.
게이트웨이 HTTP 계층은 빼고 폴백 실행기(FallbackExecutor)를 직접 부른다. 비교하려는 것이
동시성 제어와 폴백 로직이라서, HTTP 오버헤드가 섞이지 않게 하기 위해서다.

시나리오 (기본값)
- primary : 평균 지연 200ms, 동시 처리 용량 8. 넘으면 즉시 429 (제공사 rate limit 흉내)
- backup  : 평균 지연 400ms, 용량 무제한 (느리지만 안정적인 대체 제공사)
- 클라이언트 동시 요청 32개, 총 600건

모드
- fixed    : primary 만, 동시성 고정 32 (= 클라이언트가 보내는 대로 다 보냄)
- aimd     : primary 만, AIMD 로 동시성 조절 (초과분은 게이트웨이에서 대기)
- full     : AIMD + 서킷 브레이커 + backup 폴백

실행
    python scripts/loadtest.py                    # 세 모드 모두, 표 출력
    python scripts/loadtest.py --save             # docs/measurements/ 에 결과 저장
    python scripts/loadtest.py --capacity 4 --concurrency 64 --requests 1000
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from gateway.providers.fake import FakeProvider  # noqa: E402
from gateway.resilience.aimd import AIMDLimiter  # noqa: E402
from gateway.resilience.circuit_breaker import CircuitBreaker  # noqa: E402
from gateway.routing.fallback import AllCandidatesFailed, FallbackExecutor, ProviderRuntime  # noqa: E402
from gateway.routing.router import Candidate  # noqa: E402
from gateway.schemas.openai import ChatRequest  # noqa: E402

REQ = ChatRequest.model_validate({"model": "default", "messages": [{"role": "user", "content": "hi"}]})


@dataclass
class Result:
    mode: str
    ok: int
    failed: int
    latencies: list[float]
    elapsed: float
    rate_limited: int
    fallbacks: int
    final_limit: float
    primary_peak: int

    def pct(self, p: float) -> float:
        if not self.latencies:
            return float("nan")
        xs = sorted(self.latencies)
        return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]

    def row(self) -> str:
        total = self.ok + self.failed
        return (f"| {self.mode} | {self.ok / total * 100:.1f}% | {self.pct(50) * 1000:.0f} | "
                f"{self.pct(95) * 1000:.0f} | {self.ok / self.elapsed:.1f} | {self.rate_limited} | "
                f"{self.fallbacks} | {self.final_limit:.1f} | {self.primary_peak} |")


HEADER = ("| 모드 | 성공률 | P50 ms | P95 ms | 처리량 req/s | 429 받은 횟수 | 폴백 성공 | "
          "최종 동시성 한도 | primary 최대 동시 |\n|---|---|---|---|---|---|---|---|---|")


async def run_mode(mode: str, args: argparse.Namespace) -> Result:
    primary = FakeProvider("primary", latency_ms=args.latency, jitter_ms=args.latency * 0.25,
                           capacity=args.capacity, error_rate=args.error_rate, seed=args.seed)
    backup = FakeProvider("backup", latency_ms=args.latency * 2, jitter_ms=args.latency * 0.5,
                          seed=args.seed + 1)

    if mode == "fixed":
        limiter = AIMDLimiter(initial_limit=args.concurrency, min_limit=args.concurrency,
                              max_limit=args.concurrency)
    else:
        limiter = AIMDLimiter(initial_limit=4, min_limit=1, max_limit=args.concurrency)
    # fixed/aimd 는 서킷을 사실상 끈다 (임계값을 매우 크게)
    threshold = 5 if mode == "full" else 10**9
    runtimes = {
        "primary": ProviderRuntime(primary, limiter,
                                   CircuitBreaker(failure_threshold=threshold, open_seconds=2)),
        "backup": ProviderRuntime(backup, AIMDLimiter(initial_limit=args.concurrency,
                                                      min_limit=1, max_limit=args.concurrency * 2),
                                  CircuitBreaker(failure_threshold=threshold, open_seconds=2)),
    }
    # full 모드는 슬롯 대기를 짧게 해서, 오래 기다리느니 backup 으로 넘어가게 한다
    acquire_timeout = args.acquire_timeout if mode == "full" else 30.0
    ex = FallbackExecutor(runtimes, timeout_seconds=10, acquire_timeout_seconds=acquire_timeout)
    cands = [Candidate("primary", "p")] + ([Candidate("backup", "b")] if mode == "full" else [])

    latencies: list[float] = []
    ok = failed = rate_limited = fallbacks = 0
    queue: asyncio.Queue[int] = asyncio.Queue()
    for i in range(args.requests):
        queue.put_nowait(i)

    async def client() -> None:
        nonlocal ok, failed, rate_limited, fallbacks
        while True:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            t0 = time.perf_counter()
            try:
                _, c, log = await ex.chat(REQ, cands)
                ok += 1
                latencies.append(time.perf_counter() - t0)
                fallbacks += c.provider != "primary"
            except AllCandidatesFailed as e:
                failed += 1
                log = e.log
            rate_limited += sum(a.outcome == "rate_limited" for a in log.attempts)

    started = time.perf_counter()
    await asyncio.gather(*(client() for _ in range(args.concurrency)))
    elapsed = time.perf_counter() - started
    return Result(mode, ok, failed, latencies, elapsed, rate_limited, fallbacks,
                  limiter.limit, primary.max_in_flight)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modes", default="fixed,aimd,full")
    ap.add_argument("--concurrency", type=int, default=32, help="클라이언트 동시 요청 수")
    ap.add_argument("--requests", type=int, default=600, help="모드별 총 요청 수")
    ap.add_argument("--capacity", type=int, default=8, help="primary 의 동시 처리 용량")
    ap.add_argument("--latency", type=float, default=200, help="primary 평균 지연(ms). backup 은 2배")
    ap.add_argument("--error-rate", type=float, default=0.0, help="primary 500 에러 확률")
    ap.add_argument("--acquire-timeout", type=float, default=0.2, help="full 모드의 슬롯 대기 한도(초)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--save", action="store_true", help="docs/measurements/ 에 markdown 으로 저장")
    args = ap.parse_args()

    results = [asyncio.run(run_mode(m.strip(), args)) for m in args.modes.split(",")]
    cond = (f"동시 요청 {args.concurrency}, 모드별 {args.requests}건, primary 용량 {args.capacity} "
            f"/ 지연 {args.latency:.0f}ms±25% / 500 에러율 {args.error_rate}, "
            f"backup 지연 {args.latency * 2:.0f}ms±25%, seed {args.seed}")
    table = "\n".join([HEADER, *(r.row() for r in results)])
    print(cond)
    print(table)
    for r in results:
        if r.latencies:
            print(f"{r.mode}: 평균 {statistics.mean(r.latencies) * 1000:.0f}ms, 소요 {r.elapsed:.1f}s")

    if args.save:
        out_dir = ROOT / "docs" / "measurements"
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        path = out_dir / f"{stamp}_loadtest.md"
        cmd = "python " + " ".join(["scripts/loadtest.py", *sys.argv[1:]])
        path.write_text(
            f"# 부하 테스트 {stamp}\n\n- 조건: {cond}\n- 명령: `{cmd}`\n"
            f"- 환경: 가짜 제공사(in-process), Python {sys.version.split()[0]}\n\n{table}\n",
            encoding="utf-8")
        print(f"saved: {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
