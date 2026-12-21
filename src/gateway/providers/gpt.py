"""OpenAI(GPT) 어댑터. 형식이 공통 형식과 같아서 openai_compat 을 그대로 쓴다."""

from __future__ import annotations

from gateway.providers.openai_compat import OpenAICompatProvider

DEFAULT_BASE_URL = "https://api.openai.com/v1"


class GPTProvider(OpenAICompatProvider):
    def __init__(self, name: str, *, api_key: str, base_url: str | None = None, **kw) -> None:
        super().__init__(name, base_url=base_url or DEFAULT_BASE_URL, api_key=api_key, **kw)
