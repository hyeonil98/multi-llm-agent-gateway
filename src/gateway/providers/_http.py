"""provider 들이 같이 쓰는 HTTP 호출 도우미.

여기서 하는 일은 두 가지뿐이다.
1. httpx 예외와 HTTP 에러 상태를 base.py 의 공통 에러로 바꾼다.
2. SSE(server-sent events) 응답에서 `data:` 줄만 꺼내 준다.

제공사별 형식 변환은 각 provider 파일이 한다.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx

from gateway.providers.base import (
    ProviderTimeout,
    ServerError,
    classify_http_error,
    error_message_from_body,
    parse_retry_after,
)


def _raise_for_status(resp: httpx.Response, body: bytes, provider: str) -> None:
    if resp.status_code < 400:
        return
    raise classify_http_error(
        resp.status_code,
        error_message_from_body(body),
        provider=provider,
        retry_after=parse_retry_after(resp.headers.get("retry-after")),
    )


async def post_json(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    body: dict[str, Any],
    provider: str,
) -> dict[str, Any]:
    """POST 후 JSON 응답을 돌려준다. 실패는 ProviderError 로."""
    try:
        resp = await client.post(url, headers=headers, json=body)
    except httpx.TimeoutException as e:
        raise ProviderTimeout(f"timeout: {e!r}", provider=provider) from e
    except httpx.TransportError as e:  # 연결 거부, DNS 실패 등
        raise ServerError(f"transport error: {e!r}", provider=provider) from e
    _raise_for_status(resp, resp.content, provider)
    try:
        return resp.json()
    except ValueError as e:
        raise ServerError("invalid JSON from provider", provider=provider,
                          status_code=resp.status_code) from e


async def stream_sse(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    body: dict[str, Any],
    provider: str,
) -> AsyncIterator[str]:
    """POST 후 SSE 의 data 값(문자열)을 하나씩 내보낸다.

    `event:` 줄이나 주석(`:`)은 무시한다. Anthropic 은 event 이름을 data 안의 "type" 에도
    넣어 주기 때문에 data 만 봐도 충분하다. `[DONE]` 도 그대로 넘기므로 호출하는 쪽에서 처리한다.
    """
    try:
        async with client.stream("POST", url, headers=headers, json=body) as resp:
            if resp.status_code >= 400:
                _raise_for_status(resp, await resp.aread(), provider)
            async for line in resp.aiter_lines():
                if line.startswith("data:"):
                    yield line[5:].strip()
    except httpx.TimeoutException as e:
        raise ProviderTimeout(f"timeout: {e!r}", provider=provider) from e
    except httpx.TransportError as e:
        raise ServerError(f"transport error: {e!r}", provider=provider) from e
