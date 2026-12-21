"""LLM 제공사 어댑터.

create_provider() 가 설정의 type 값으로 알맞은 어댑터를 만든다.
새 제공사를 추가하려면 Provider 를 상속한 클래스를 만들고 아래 표에 type 을 등록한다.
"""

from __future__ import annotations

from typing import Any

from gateway.providers.base import Provider


def create_provider(name: str, type_: str, options: dict[str, Any]) -> Provider:
    # import 를 함수 안에 둔 이유: 쓰지 않는 제공사 모듈까지 로딩하지 않기 위해
    if type_ == "anthropic":
        from gateway.providers.claude import ClaudeProvider
        return ClaudeProvider(name, **options)
    if type_ == "openai":
        from gateway.providers.gpt import GPTProvider
        return GPTProvider(name, **options)
    if type_ == "gemini":
        from gateway.providers.gemini import GeminiProvider
        return GeminiProvider(name, **options)
    if type_ == "vllm":
        from gateway.providers.vllm import VLLMProvider
        return VLLMProvider(name, **options)
    if type_ == "fake":
        from gateway.providers.fake import FakeProvider
        return FakeProvider(name, **options)
    raise ValueError(f"unknown provider type: {type_!r} (provider {name!r})")
