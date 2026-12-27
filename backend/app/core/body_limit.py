"""Reject request bodies above 1 MB (contract 4.4, 10.2)."""
from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import ErrorType, _body

MAX_BODY_BYTES = 1_048_576
MESSAGE = "Payload Too Large"


class BodyLimitMiddleware:
    """Pure ASGI middleware. It must run inside the request ID middleware, which sets the trace ID."""

    def __init__(self, app: ASGIApp, limit: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        length = Headers(scope=scope).get("content-length", "")
        if length.isdecimal() and int(length) > self.limit:
            response = _body(Request(scope), 413, MESSAGE, ErrorType.PAYLOAD_TOO_LARGE.value, MESSAGE)
            await response(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            # A chunked body has no Content-Length, so count what actually arrives.
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.limit:
                # FastAPI lets only its own HTTPException through while it reads a body.
                raise HTTPException(413, MESSAGE)
            return message

        await self.app(scope, limited_receive, send)
