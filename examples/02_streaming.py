"""스트리밍: stream=True 도 OpenAI SDK 그대로 쓴다.

첫 청크가 오기 전에 실패하면 게이트웨이가 다음 후보로 넘어가고,
첫 청크가 나간 뒤에는 폴백하지 않는다 (앞뒤가 다른 답이 섞이지 않게).

    uv run python examples/02_streaming.py
"""

import os
import time

from openai import OpenAI

client = OpenAI(base_url=os.getenv("GATEWAY_URL", "http://localhost:8000/v1"),
                api_key=os.getenv("GATEWAY_API_KEY", "not-needed"), max_retries=0)

start = time.perf_counter()
first = None
stream = client.chat.completions.create(
    model="default",
    messages=[{"role": "user", "content": "한 문장으로 자기소개 해줘"}],
    stream=True,
    stream_options={"include_usage": True},  # 마지막 청크에 토큰 사용량
)
for chunk in stream:
    if chunk.choices and chunk.choices[0].delta.content:
        if first is None:
            first = time.perf_counter() - start
        print(chunk.choices[0].delta.content, end="", flush=True)
    if chunk.usage:
        print(f"\n토큰: {chunk.usage.prompt_tokens} + {chunk.usage.completion_tokens}")

print(f"첫 토큰까지 {first * 1000:.0f}ms, 전체 {(time.perf_counter() - start) * 1000:.0f}ms")
