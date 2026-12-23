"""폴백과 AIMD 를 눈으로 확인: 한꺼번에 요청을 몰아 보낸다.

config/gateway.fake.yaml 의 primary 는 동시에 8개까지만 받고 넘으면 429 를 낸다.
요청 60개를 동시에 보내면
  - 넘친 요청은 backup 으로 폴백해서 실패 없이 끝나고
  - AIMD 가 429 를 보고 primary 의 동시성 한도를 조절한다.

    uv run python examples/03_fallback_burst.py
"""

import asyncio
import os
from collections import Counter

import httpx
from openai import AsyncOpenAI

BASE = os.getenv("GATEWAY_URL", "http://localhost:8000/v1")
N = int(os.getenv("N", "60"))

client = AsyncOpenAI(base_url=BASE, api_key=os.getenv("GATEWAY_API_KEY", "not-needed"), max_retries=0)


async def one(i: int) -> tuple[str, str]:
    raw = await client.chat.completions.with_raw_response.create(
        model="default", messages=[{"role": "user", "content": f"요청 {i}"}])
    return raw.headers["x-gateway-provider"], raw.headers["x-gateway-attempts"]


async def main() -> None:
    results = await asyncio.gather(*(one(i) for i in range(N)), return_exceptions=True)
    ok = [r for r in results if not isinstance(r, Exception)]
    failed = [r for r in results if isinstance(r, Exception)]
    print(f"성공 {len(ok)}/{N}")
    if failed:
        # 모든 후보가 꽉 차면 게이트웨이가 무한정 기다리지 않고 503 으로 빨리 거절한다 (acquire_timeout_seconds)
        print("실패:", dict(Counter(getattr(e, "status_code", type(e).__name__) for e in failed)))
    print("답한 제공사:", dict(Counter(p for p, _ in ok)))
    fell_back = [a for _, a in ok if "," in a]
    print("폴백한 요청:", len(fell_back))
    if fell_back:
        print("  예:", fell_back[0])

    ready = httpx.get(BASE.removesuffix("/v1") + "/readyz").json()
    for name, p in ready["providers"].items():
        print(f"{name:8s} 서킷 {p['circuit']:9s} 동시성 한도 {p['concurrency_limit']}")


asyncio.run(main())
