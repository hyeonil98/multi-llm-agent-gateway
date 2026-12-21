"""비용: 토큰 × 가격, 와일드카드, 가격/usage 없음."""

from gateway.config import Price
from gateway.observability.cost import CostCalculator
from gateway.schemas.openai import Usage

U = Usage(prompt_tokens=1000, completion_tokens=500, total_tokens=1500)


def test_cost():
    calc = CostCalculator({"claude/c": Price(input=3, output=15), "local/*": Price(input=0, output=0)})
    assert calc.cost_usd("claude", "c", U) == (1000 * 3 + 500 * 15) / 1_000_000
    assert calc.cost_usd("local", "anything", U) == 0
    assert calc.cost_usd("gpt", "g", U) is None  # 가격표 없음 → 모름
    assert calc.cost_usd("claude", "c", None) is None
