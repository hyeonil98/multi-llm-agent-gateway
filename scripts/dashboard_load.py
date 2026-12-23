"""Grafana 대시보드를 채우는 HTTP 부하. 가짜 제공사 설정으로 띄운 게이트웨이에만 쓴다.

일반 요청과 스트리밍(4분의 1)을 섞고 동시 요청 수를 4 → 16 → 40 → 16 → 4 로 바꾼다. 약 4분 걸린다.
실제 제공사 설정으로 띄운 게이트웨이에 보내면 API 비용이 든다.

    GATEWAY_CONFIG=config/gateway.fake.yaml docker compose -f deploy/docker-compose.yml up --build -d
    uv run python scripts/dashboard_load.py
    uv run python scripts/dashboard_load.py --scale 0.05   # 짧게 동작만 확인
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import time

import httpx

PHASES = [(4, 40), (16, 50), (40, 60), (16, 45), (4, 45)]  # (동시 요청 수, 초)


async def worker(client: httpx.AsyncClient, i: int, end: float, counts: collections.Counter) -> None:
    body = {"model": "default", "stream": i % 4 == 0,
            "messages": [{"role": "user", "content": "hello " * 20}]}
    while time.time() < end:
        try:
            r = await client.post("/v1/chat/completions", json=body)
            counts[r.status_code] += 1
            counts["by " + r.headers.get("x-gateway-provider", "-")] += 1
        except httpx.HTTPError as e:
            counts[type(e).__name__] += 1
        await asyncio.sleep(0.05)


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--scale", type=float, default=1.0, help="단계별 시간에 곱하는 값")
    args = p.parse_args()
    limits = httpx.Limits(max_connections=100)
    async with httpx.AsyncClient(base_url=args.base_url, timeout=30, limits=limits) as client:
        for n, seconds in PHASES:
            counts: collections.Counter = collections.Counter()
            end = time.time() + seconds * args.scale
            await asyncio.gather(*(worker(client, i, end, counts) for i in range(n)))
            print(f"동시 {n}, {seconds * args.scale:g}초: {dict(counts)}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
