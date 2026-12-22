"""Every API error uses one shape (docs/api-contract.md section 1):

    { "error": { "code": "not_found", "message": "...", "requestId": "req_..." } }

Routers raise `ApiError`; `message` is shown to the user, so it must be safe to read:

    raise ApiError(404, "not_found", "We couldn't find that.")
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Mapping, Sequence

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

log = logging.getLogger(__name__)

# For errors raised by the framework itself. Its own wording is never passed on.
_BY_STATUS = {
    400: ("validation_failed", "That request wasn't valid."),
    401: ("not_signed_in", "Please sign in."),
    403: ("wrong_role", "Your account can't do that."),
    404: ("not_found", "We couldn't find that."),
    405: ("method_not_allowed", "That action isn't supported here."),
    429: ("rate_limited", "Too many requests. Try again shortly."),
}
_FALLBACK = ("request_failed", "That request couldn't be completed.")


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        fields: Sequence[str] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.fields = fields
        self.headers = headers


def _new_request_id() -> str:
    return f"req_{secrets.token_hex(4)}"


def error_response(
    status: int,
    code: str,
    message: str,
    *,
    fields: Sequence[str] | None = None,
    headers: Mapping[str, str] | None = None,
    request_id: str | None = None,
) -> JSONResponse:
    error = {"code": code, "message": message, "requestId": request_id or _new_request_id()}
    if fields is not None:
        error["fields"] = list(fields)
    return JSONResponse({"error": error}, status_code=status, headers=headers)


async def _api_error(_request: Request, exc: ApiError) -> JSONResponse:
    return error_response(exc.status, exc.code, exc.message, fields=exc.fields, headers=exc.headers)


async def _http_error(_request: Request, exc: HTTPException) -> JSONResponse:
    code, message = _BY_STATUS.get(exc.status_code, _FALLBACK)
    return error_response(exc.status_code, code, message, headers=exc.headers)


async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # Names only: the submitted values could be passwords or other private text.
    fields = {
        ".".join(str(part) for part in error["loc"][1:])
        for error in exc.errors()
        if error["type"] != "json_invalid"
    }
    code, message = _BY_STATUS[400]
    return error_response(400, code, message, fields=sorted(fields - {""}))


async def _unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    # The server logs the traceback itself; this line ties it to the id the user sees.
    request_id = _new_request_id()
    log.error(
        "unhandled %s on %s %s (%s)",
        type(exc).__name__,
        request.method,
        request.url.path,
        request_id,
    )
    return error_response(
        500, "internal_error", "Something went wrong on our side.", request_id=request_id
    )


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unhandled_error)
