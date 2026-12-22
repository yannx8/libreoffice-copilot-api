import json
import logging
import time
import traceback
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response

from .errors import error_response
from .settings import get_settings

logger = logging.getLogger("copilot.requests")


async def limit_body(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Refuse a large body before any of it is read. The margin is for the multipart headers around a file."""
    if request.method in ("POST", "PUT"):
        length = request.headers.get("content-length", "")
        if "transfer-encoding" in request.headers or (length and not length.isdigit()):
            return error_response(request, 411, "LENGTH_REQUIRED", "Send the size of the request body")
        if int(length or 0) > get_settings().max_upload_bytes + 65_536:
            return error_response(request, 413, "FILE_TOO_LARGE", "The file is too large")
    return await call_next(request)


async def unhandled_error(request: Request, error: Exception) -> Response:
    """Turn an unexpected error into the standard 500.

    The type and the stack, without the message: a database error message can quote a whole row.
    """
    stack = "".join(traceback.format_tb(error.__traceback__))
    logger.error("Unhandled %s, request %s\n%s", type(error).__name__, request.state.request_id, stack)
    return error_response(request, 500, "INTERNAL_ERROR", "Unexpected error. Quote the request id to report it.")


async def request_context(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Give each request an id and log one JSON line.

    Only the method, path, status and duration are logged: never headers, query strings or bodies,
    which is where tokens, passwords and document text travel.
    """
    request.state.request_id = uuid.uuid4().hex
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    logger.info(
        json.dumps(
            {
                "requestId": request.state.request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "durationMs": round((time.perf_counter() - started) * 1000),
            }
        )
    )
    return response
