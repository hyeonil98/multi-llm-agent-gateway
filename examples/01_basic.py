"""기본 호출: OpenAI SDK 의 base_url 만 게이트웨이로 바꾼다.

응답 본문은 OpenAI 형식 그대로이고, 어느 제공사가 답했는지·몇 번 시도했는지·비용은 헤더로 온다.

    # 다른 터미널에서 API 키 없이 게이트웨이 띄우기
    GATEWAY_CONFIG=config/gateway.fake.yaml uv run uvicorn gateway.main:create_app --factory --port 8000
    uv run python examples/01_basic.py
"""

import os

from openai import OpenAI

client = OpenAI(
    base_url=os.getenv("GATEWAY_URL", "http://localhost:8000/v1"),
    api_key=os.getenv("GATEWAY_API_KEY", "not-needed"),  # 게이트웨이 인증을 켰을 때만 의미 있음
    max_retries=0,  # 재시도·폴백은 게이트웨이가 한다
)

raw = client.chat.completions.with_raw_response.create(
    model="default",  # 모델 이름이 아니라 게이트웨이 별칭
    messages=[{"role": "user", "content": "안녕"}],
)
resp = raw.parse()

print("답변    :", resp.choices[0].message.content)
print("토큰    :", resp.usage.prompt_tokens, "+", resp.usage.completion_tokens)
print("제공사  :", raw.headers.get("x-gateway-provider"), "/", raw.headers.get("x-gateway-model"))
print("시도    :", raw.headers.get("x-gateway-attempts"))
print("비용 USD:", raw.headers.get("x-gateway-cost-usd", "알 수 없음 (가격표에 없음)"))
