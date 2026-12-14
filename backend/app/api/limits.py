import asyncio
import time
from threading import Lock

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

JSON_LIMIT = 2 * 1024 * 1024


class RequestLimits:
    def __init__(self, app: ASGIApp, *, per_client: int, total: int, audio_limit: int):
        self.app = app
        self.per_client = per_client
        self.total = total
        self.audio_limit = audio_limit
        self.window = -1
        self.counts: dict[str, int] = {}
        self.requests = 0
        self.lock = Lock()

    def _accept(self, key: str) -> bool:
        window = int(time.monotonic() // 60)
        with self.lock:
            if window != self.window:
                self.window = window
                self.counts.clear()
                self.requests = 0
            count = self.counts.get(key, 0)
            if self.requests >= self.total or count >= self.per_client:
                return False
            self.counts[key] = count + 1
            self.requests += 1
            return True

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def protected_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
            await send(message)

        path = scope["path"]
        guarded = (
            path == "/transcribe"
            or path == "/sessions"
            or path.startswith("/sessions/")
            or path.startswith("/answer/")
        )
        if not guarded or scope["method"] == "OPTIONS":
            await self.app(scope, receive, protected_send)
            return

        client = scope.get("client")
        if not self._accept(client[0] if client else "unknown"):
            response = JSONResponse(
                {"detail": "Too many requests. Try again in a minute."},
                status_code=429,
                headers={"Retry-After": "60"},
            )
            await response(scope, receive, protected_send)
            return

        if scope["method"] not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, protected_send)
            return
        limit = self.audio_limit if path == "/transcribe" else JSON_LIMIT
        content_length = Headers(scope=scope).get("content-length")
        if content_length is not None:
            try:
                declared = int(content_length)
            except ValueError:
                declared = -1
            if declared < 0:
                response = JSONResponse({"detail": "Invalid content length."}, 400)
                await response(scope, receive, protected_send)
                return
            if declared > limit:
                response = JSONResponse(
                    {"detail": "Request body exceeds size limit."}, 413
                )
                await response(scope, receive, protected_send)
                return
        body = bytearray()
        deadline = asyncio.get_running_loop().time() + 15
        while True:
            try:
                async with asyncio.timeout_at(deadline):
                    message = await receive()
            except TimeoutError:
                response = JSONResponse({"detail": "Request body timed out."}, 408)
                await response(scope, receive, protected_send)
                return
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                response = JSONResponse(
                    {"detail": "Request body exceeds size limit."}, 413
                )
                await response(scope, receive, protected_send)
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        delivered = False

        async def replay() -> Message:
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, protected_send)
