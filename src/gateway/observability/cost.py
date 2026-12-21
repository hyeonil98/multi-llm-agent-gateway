"""요청별 비용 계산.

pricing 표(1M 토큰당 USD)와 usage 로 비용을 계산한다.
- 키는 "provider/model". "provider/*" 는 그 provider 의 모든 모델 (로컬 vLLM 을 0 으로 둘 때 편함)
- 가격표에 없으면 None 을 돌려준다. 0 으로 처리하면 "공짜"와 "모름"이 섞여서 비용이 적게 보인다.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from gateway.schemas.openai import Usage


class PriceLike(Protocol):
    input: float
    output: float


class CostCalculator:
    def __init__(self, pricing: Mapping[str, PriceLike]) -> None:
        self._pricing = dict(pricing)

    def price_for(self, provider: str, model: str) -> PriceLike | None:
        return self._pricing.get(f"{provider}/{model}") or self._pricing.get(f"{provider}/*")

    def cost_usd(self, provider: str, model: str, usage: Usage | None) -> float | None:
        if usage is None:
            return None
        price = self.price_for(provider, model)
        if price is None:
            return None
        return (usage.prompt_tokens * price.input + usage.completion_tokens * price.output) / 1_000_000
