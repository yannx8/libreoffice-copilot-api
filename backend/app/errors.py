from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from .adapters.provider import ProviderError
from .adapters.uno_client import OfficeRefused
from .schemas import ErrorResponse


class ApiProblem(Exception):
    def __init__(self, status: int, code: str, message: str, headers: dict[str, str] | None = None):
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers


def error_response(
    request: Request, status: int, code: str, message: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    body = {"error": {"code": code, "message": message, "requestId": request.state.request_id}}
    return JSONResponse(status_code=status, content=body, headers=headers)


async def problem_handler(request: Request, exc: ApiProblem) -> JSONResponse:
    return error_response(request, exc.status, exc.code, exc.message, exc.headers)


async def provider_handler(request: Request, exc: ProviderError) -> JSONResponse:
    status = {"unavailable": 503, "timeout": 504}.get(exc.kind, 502)
    return error_response(request, status, exc.code, exc.message)


async def office_refused_handler(request: Request, exc: OfficeRefused) -> JSONResponse:
    return error_response(request, 422, exc.code, exc.message)


async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Names the field and the rule, but never echoes the rejected value: it may be a password.
    problems = [f"{'.'.join(str(part) for part in error['loc'][1:]) or 'body'}: {error['msg']}" for error in exc.errors()]
    return error_response(request, 422, "INVALID_INPUT", "; ".join(problems))


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Errors raised by the framework itself: unknown route, wrong method, unreadable body."""
    code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
    return error_response(request, exc.status_code, code, str(exc.detail), exc.headers)


def error_docs(*statuses: int) -> dict[int | str, dict]:
    """OpenAPI entries for the errors a route can return."""
    descriptions = {
        401: "Missing, invalid or expired credentials",
        403: "Authenticated, but the role does not allow this",
        404: "Does not exist, or you have no access to it",
        409: "Conflicts with the current state",
        411: "The upload does not announce its size",
        413: "The file is too large",
        415: "The file type is not supported",
        422: "Invalid input",
        502: "A provider returned an unusable answer",
        503: "A provider is unavailable",
        504: "The operation took too long and was stopped",
    }
    return {status: {"model": ErrorResponse, "description": descriptions[status]} for status in statuses}
