"""로컬 vLLM 어댑터. vLLM 은 OpenAI 호환 서버(`vllm serve`)를 제공하므로 openai_compat 을 쓴다.

차이점
- API 키가 없어도 된다 (`--api-key` 로 띄웠다면 넣는다).
- 로컬 모델이라 비용은 0 으로 집계한다 (config 의 pricing 에 넣지 않으면 0).
"""

from __future__ import annotations

from gateway.providers.openai_compat import OpenAICompatProvider


class VLLMProvider(OpenAICompatProvider):
    def __init__(self, name: str, *, base_url: str, api_key: str | None = None, **kw) -> None:
        super().__init__(name, base_url=base_url, api_key=api_key, **kw)
