"""provider 들이 같이 쓰는 작은 변환 함수."""

from __future__ import annotations

import json
from typing import Any

from gateway.providers.base import BadRequest
from gateway.schemas.openai import Message


def text_of(content: str | list[dict[str, Any]] | None) -> str:
    """content 에서 텍스트만 이어 붙인다 (system 메시지, tool 결과 등에 사용)."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") for p in content if p.get("type") == "text")


def parse_data_url(url: str, *, provider: str) -> tuple[str, str]:
    """'data:image/png;base64,AAAA' → ('image/png', 'AAAA')."""
    try:
        header, data = url.split(",", 1)
        media_type = header[5:].split(";", 1)[0]
    except ValueError as e:
        raise BadRequest("invalid data URL", provider=provider) from e
    if ";base64" not in header:
        raise BadRequest("only base64 data URLs are supported", provider=provider)
    return media_type, data


def parse_arguments(arguments: str, *, provider: str) -> dict[str, Any]:
    """OpenAI 의 tool call arguments(JSON 문자열) → dict (Claude/Gemini 는 dict 를 받는다)."""
    if not arguments:
        return {}
    try:
        value = json.loads(arguments)
    except ValueError as e:
        raise BadRequest(f"tool call arguments is not valid JSON: {arguments[:100]}",
                         provider=provider) from e
    if not isinstance(value, dict):
        raise BadRequest("tool call arguments must be a JSON object", provider=provider)
    return value


def tool_names_by_id(messages: list[Message]) -> dict[str, str]:
    """assistant 의 tool_calls 에서 {tool_call_id: 함수 이름} 표를 만든다.

    OpenAI 의 tool 메시지에는 id 만 있고 함수 이름이 없는데, Gemini 는 이름이 필요해서 쓴다.
    """
    names: dict[str, str] = {}
    for m in messages:
        for tc in m.tool_calls or []:
            names[tc.id] = tc.function.name
    return names


def merge_same_role(messages: list[dict[str, Any]], *, parts_key: str) -> list[dict[str, Any]]:
    """연속된 같은 role 메시지를 하나로 합친다.

    Claude 와 Gemini 는 user / assistant 가 번갈아 와야 한다. 예를 들어 OpenAI 형식에서
    tool 결과 메시지 3개가 연속으로 오면, 변환 후에는 user 메시지 3개가 되므로 합쳐야 한다.
    """
    merged: list[dict[str, Any]] = []
    for m in messages:
        if merged and merged[-1]["role"] == m["role"]:
            merged[-1][parts_key].extend(m[parts_key])
        else:
            merged.append({"role": m["role"], parts_key: list(m[parts_key])})
    return merged
