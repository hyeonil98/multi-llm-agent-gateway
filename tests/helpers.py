"""테스트 도우미: httpx.MockTransport 로 가짜 제공사 HTTP 서버를 만든다."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx


def json_handler(status: int, body: dict[str, Any], seen: list[httpx.Request] | None = None,
                 headers: dict[str, str] | None = None) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body, headers=headers)
    return httpx.MockTransport(handle)


def sse_handler(events: list[Any], seen: list[httpx.Request] | None = None) -> httpx.MockTransport:
    """events 의 각 항목을 `data: ...` 줄로 보낸다. 문자열은 그대로, dict 는 JSON 으로."""
    lines = []
    for e in events:
        lines.append(f"data: {e if isinstance(e, str) else json.dumps(e)}\n\n")
    payload = "".join(lines).encode()

    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(200, content=payload, headers={"content-type": "text/event-stream"})
    return httpx.MockTransport(handle)


def raising_handler(exc_factory: Callable[[httpx.Request], Exception]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        raise exc_factory(request)
    return httpx.MockTransport(handle)


def sent_json(request: httpx.Request) -> dict[str, Any]:
    return json.loads(request.content)
