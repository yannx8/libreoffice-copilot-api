import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException

from .adapters.provider import ProviderError
from .adapters.uno_client import OfficeRefused
from .errors import (
    ApiProblem,
    http_exception_handler,
    office_refused_handler,
    problem_handler,
    provider_handler,
    validation_handler,
)
from .request_log import limit_body, request_context, unhandled_error
from .routers import auth, changes, documents, health, users, versions
from .services import ai_service
from .settings import get_settings

logging.basicConfig(level=logging.INFO, format="%(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    ai_service.close_interrupted()
    yield


app = FastAPI(
    title="LibreOffice AI Copilot API",
    version="0.1.0",
    description="Local-first document assistant. The AI proposes, a human approves, LibreOffice applies.",
    openapi_url="/api/v1/openapi.json",
    lifespan=lifespan,
)

# The last middleware added is the outermost, so CORS headers are also set on error responses.
app.middleware("http")(limit_body)
app.middleware("http")(request_context)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origin_list,
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["X-Request-ID", "Content-Disposition"],
)

app.add_exception_handler(ApiProblem, problem_handler)
app.add_exception_handler(ProviderError, provider_handler)
app.add_exception_handler(OfficeRefused, office_refused_handler)
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_handler)
app.add_exception_handler(Exception, unhandled_error)

api = APIRouter(prefix="/api/v1")
for module in (health, auth, users, documents, versions, changes):
    api.include_router(module.router)
app.include_router(api)
