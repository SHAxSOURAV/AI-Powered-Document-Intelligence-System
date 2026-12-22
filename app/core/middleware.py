"""Pure ASGI middleware attaching X-Request-ID and structured access logs."""

import logging
import re
import time
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)
_SAFE_REQ_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _extract_request_id(scope: Scope) -> str:
    for key, value in scope.get("headers") or ():
        if key.lower() == b"x-request-id":
            raw: str = value.decode("latin-1").strip()
            if _SAFE_REQ_ID.match(raw):
                return raw
            break
    return uuid4().hex


class RequestIDMiddleware:
    """ASGI middleware that preserves streaming (SSE) without buffering bodies."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _extract_request_id(scope)
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        start = time.perf_counter()
        status_code = 500

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message.get("status", 500))
                raw_headers = list(message.get("headers") or [])
                has_header = any(k.lower() == b"x-request-id" for k, _ in raw_headers)
                if not has_header:
                    raw_headers.append((b"x-request-id", request_id.encode("latin-1")))
                message["headers"] = raw_headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            path = scope.get("path", "")
            method = scope.get("method", "")
            log_fn = logger.debug if path.endswith("/health") else logger.info
            log_fn(
                "http_request request_id=%s method=%s path=%s status=%d duration_ms=%.1f",
                request_id,
                method,
                path,
                status_code,
                elapsed_ms,
            )
