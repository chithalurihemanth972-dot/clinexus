"""Application errors and the single error-response format.

Every error leaves the API as::

    {"error": {"code": "...", "message": "...", "request_id": "..."}}

Validation errors also carry ``details`` (location, message and type only; the
submitted input is never echoed back). Stack traces and raw exception text are
never returned to clients. They are logged server-side, with redaction.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_ctx

logger = logging.getLogger("clinexus.errors")

REQUEST_ID_HEADER = "X-Request-ID"


class AppError(Exception):
    """Base class for errors the API deliberately reports to clients."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"
    message: str = "An unexpected error occurred."

    def __init__(self, message: str | None = None, *, code: str | None = None, status_code: int | None = None) -> None:
        self.message = message or self.message
        self.code = code or self.code
        self.status_code = status_code or self.status_code
        super().__init__(self.message)


_HTTP_CODES: dict[int, tuple[str, str]] = {
    400: ("BAD_REQUEST", "The request could not be processed."),
    401: ("UNAUTHORIZED", "Authentication is required."),
    403: ("FORBIDDEN", "You do not have permission to perform this action."),
    404: ("NOT_FOUND", "The requested resource was not found."),
    405: ("METHOD_NOT_ALLOWED", "This method is not allowed for the requested resource."),
    406: ("NOT_ACCEPTABLE", "The requested representation is not available."),
    409: ("CONFLICT", "The request conflicts with the current state of the resource."),
    413: ("PAYLOAD_TOO_LARGE", "The request payload is too large."),
    415: ("UNSUPPORTED_MEDIA_TYPE", "The request media type is not supported."),
    422: ("VALIDATION_ERROR", "The request is invalid."),
    429: ("RATE_LIMITED", "Too many requests."),
}

INTERNAL_ERROR = ("INTERNAL_ERROR", "An unexpected error occurred.")


def current_request_id(request: Request | None = None) -> str | None:
    if request is not None:
        rid = request.scope.get("state", {}).get("request_id")
        if rid:
            return rid
    return request_id_ctx.get()


def error_payload(code: str, message: str, request_id: str | None, details: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message, "request_id": request_id}
    if details is not None:
        body["details"] = details
    return {"error": body}


def error_response(
    status_code: int,
    code: str,
    message: str,
    request_id: str | None,
    *,
    details: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    out_headers = dict(headers or {})
    if request_id:
        out_headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(
        status_code=status_code,
        content=error_payload(code, message, request_id, details),
        headers=out_headers,
    )


async def _app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    return error_response(exc.status_code, exc.code, exc.message, current_request_id(request))


async def _http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code, message = _HTTP_CODES.get(exc.status_code, ("HTTP_ERROR", "The request could not be completed."))
    # keep protocol headers such as Allow (405); never echo exc.detail
    return error_response(exc.status_code, code, message, current_request_id(request), headers=exc.headers)


async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {"loc": [str(part) for part in err.get("loc", ())], "msg": err.get("msg", ""), "type": err.get("type", "")}
        for err in exc.errors()
    ]
    code, message = _HTTP_CODES[422]
    return error_response(422, code, message, current_request_id(request), details=details)


async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    # Defensive: RequestContextMiddleware normally converts these first.
    logger.error("unhandled exception", exc_info=exc)
    code, message = INTERNAL_ERROR
    return error_response(500, code, message, current_request_id(request))


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validation_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, _unhandled_handler)
