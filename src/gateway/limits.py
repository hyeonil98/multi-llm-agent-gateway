"""요청 크기 제한.

본문을 다 읽은 뒤에 재면 큰 요청이 이미 메모리에 올라와 있다. 그래서 FastAPI 가 본문을 읽기 전에
받는 만큼 세다가 상한을 넘으면 413 으로 끊는다. Content-Length 는 없거나 틀릴 수 있어서
값이 이미 상한을 넘을 때 빨리 거절하는 데만 쓰고, 실제로 받은 바이트를 따로 센다.
"""

from __future__ import annotations

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from gateway.schemas.openai import ErrorDetail, ErrorResponse


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > self.max_bytes:
            await self._reject(scope, receive, send)
            return

        body = bytearray()
        disconnect: Message | None = None
        while True:
            message = await receive()
            if message["type"] != "http.request":
                disconnect = message  # 본문을 다 보내기 전에 끊김. 앱이 평소대로 처리하게 그대로 넘긴다
                break
            body += message.get("body", b"")
            if len(body) > self.max_bytes:
                await self._reject(scope, receive, send)
                return
            if not message.get("more_body", False):
                break

        replayed = False

        async def replay() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": disconnect is not None}
            if disconnect is not None:
                return disconnect
            return await receive()  # 이후에는 연결 끊김 알림이 온다

        await self.app(scope, replay, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        body = ErrorResponse(error=ErrorDetail(
            message=f"request body exceeds {self.max_bytes} bytes",
            type="invalid_request_error", code="request_too_large"))
        await JSONResponse(body.model_dump(), status_code=413)(scope, receive, send)
