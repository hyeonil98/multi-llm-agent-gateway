"""GET /v1/models — 설정된 별칭 목록을 OpenAI 형식으로."""

from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/v1/models")
async def list_models(request: Request) -> dict:
    gw = request.app.state.gateway
    return {
        "object": "list",
        "data": [{"id": alias, "object": "model", "created": 0, "owned_by": "gateway"}
                 for alias in gw.router.aliases],
    }
