"""Limit how many HTTP requests run at the same time in this process."""
import asyncio
from weakref import WeakKeyDictionary

from starlette.types import ASGIApp, Receive, Scope, Send


class RequestLimitMiddleware:
    """Pure ASGI middleware: at most `limit` requests run, the others wait for their turn.

    The slot is held until the inner app returns, not until the response is sent: FastAPI
    closes the `get_db` session after sending the response, so an earlier release would let
    more requests hold a database connection than the limit allows.
    """

    def __init__(self, app: ASGIApp, limit: int, exempt_prefixes: tuple[str, ...] = ()) -> None:
        self.app = app
        self.limit = limit
        self.exempt_prefixes = exempt_prefixes
        # An asyncio.Semaphore belongs to the first event loop that has to wait on it. The server
        # has one loop, but tests call the same app from several threads, each with its own loop.
        self._slots: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = WeakKeyDictionary()

    def _loop_slots(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        slots = self._slots.get(loop)
        if slots is None:
            slots = self._slots[loop] = asyncio.Semaphore(self.limit)
        return slots

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].startswith(self.exempt_prefixes):
            await self.app(scope, receive, send)
            return
        async with self._loop_slots():
            await self.app(scope, receive, send)
