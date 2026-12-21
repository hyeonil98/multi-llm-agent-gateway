"""OpenAI(GPT) 어댑터. 형식이 공통 형식과 같아서 openai_compat 을 거의 그대로 쓴다.

다른 점 하나: 최신 OpenAI 모델(gpt-5 계열, o 시리즈)은 구버전 이름 max_tokens 를 거절하고
max_completion_tokens 만 받는다. 클라이언트가 어느 이름으로 보내든 신버전 이름으로 바꿔 보낸다.
(vLLM 등 다른 OpenAI 호환 서버는 max_tokens 를 쓰므로 openai_compat 은 그대로 둔다)
"""

from __future__ import annotations

from typing import Any

from gateway.providers.openai_compat import OpenAICompatProvider
from gateway.schemas.openai import ChatRequest

DEFAULT_BASE_URL = "https://api.openai.com/v1"


class GPTProvider(OpenAICompatProvider):
    def __init__(self, name: str, *, api_key: str, base_url: str | None = None, **kw) -> None:
        super().__init__(name, base_url=base_url or DEFAULT_BASE_URL, api_key=api_key, **kw)

    def build_body(self, request: ChatRequest, model: str) -> dict[str, Any]:
        body = super().build_body(request, model)
        body.pop("max_tokens", None)
        if (limit := request.output_token_limit()) is not None:
            body["max_completion_tokens"] = limit
        return body
