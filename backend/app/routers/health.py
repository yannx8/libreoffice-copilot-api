from fastapi import APIRouter, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..adapters import ai, languagetool
from ..db import engine
from ..schemas import HealthResponse
from ..settings import get_settings

router = APIRouter(tags=["Operations"])


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"model": HealthResponse, "description": "The database is down"}},
)
def health(response: Response) -> HealthResponse:
    """State of the services this API depends on. Without the AI or LanguageTool, manual editing still works."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        database = True
    except SQLAlchemyError:
        database = False
        response.status_code = 503
    states = {"database": database, "ai": ai.is_up(), "languagetool": languagetool.is_up()}
    settings = get_settings()
    return HealthResponse(
        status="ok" if all(states.values()) else "degraded",
        checks={name: "up" if up else "down" for name, up in states.items()},
        ai_provider=settings.ai_provider,
        ai_model=settings.ai_model,
    )
