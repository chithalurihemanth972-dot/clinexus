"""Request context middleware: request id, security headers, access log, last-resort 500.

Pure ASGI (no BaseHTTPMiddleware) so it adds no buffering and sees every response.

- Request id: a valid incoming ``X-Request-ID`` (8-64 chars of ``[A-Za-z0-9._-]``) is
  kept for correlation. Anything else is replaced by a new UUID4, so a client
  cannot inject arbitrary text into logs. The id is echoed in the response header,
  stored in ``scope["state"]["request_id"]`` and in a context variable for logging.
- Access log: method, path (never the query string, which may carry identifiers),
  status and duration.
- Unhandled exceptions: logged with redaction, then answered with the standard
  INTERNAL_ERROR body. Nothing from the exception reaches the client.
"""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.exceptions import INTERNAL_ERROR, REQUEST_ID_HEADER, error_response
from app.core.logging import request_id_ctx

access_logger = logging.getLogger("clinexus.access")
error_logger = logging.getLogger("clinexus.errors")

_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

SECURITY_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
}


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(REQUEST_ID_HEADER)
        request_id = incoming if incoming and _VALID_REQUEST_ID.match(incoming) else str(uuid.uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_ctx.set(request_id)

        started = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
                for name, value in SECURITY_HEADERS.items():
                    if name not in headers:
                        headers[name] = value
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            error_logger.exception("unhandled exception")
            if response_started:
                raise  # headers already sent; nothing safe left to do but close the connection
            code, message = INTERNAL_ERROR
            response = error_response(500, code, message, request_id)
            await response(scope, receive, send_wrapper)
        finally:
            access_logger.info(
                "request",
                extra={
                    "fields": {
                        "method": scope.get("method"),
                        "path": scope.get("path"),
                        "status": status_code,
                        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                    }
                },
            )
            request_id_ctx.reset(token)
