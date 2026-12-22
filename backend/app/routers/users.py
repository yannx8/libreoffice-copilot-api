from fastapi import APIRouter, Depends, Query
from sqlalchemy.engine import Connection, RowMapping

from ..db import get_connection
from ..errors import error_docs
from ..schemas import UserCreate, UserOut, UserPage
from ..security import require_role
from ..services import user_service

router = APIRouter(prefix="/users", tags=["Users (admin)"])


@router.post("", status_code=201, response_model=UserOut, responses=error_docs(401, 403, 409, 422))
def create_user(
    body: UserCreate,
    admin: RowMapping = Depends(require_role("admin")),
    conn: Connection = Depends(get_connection),
) -> RowMapping:
    """Create an account. There is no public sign-up."""
    return user_service.create_user(
        conn, email=body.email, password=body.password.get_secret_value(), role=body.role, actor_id=admin["id"]
    )


@router.get(
    "",
    response_model=UserPage,
    responses=error_docs(401, 403, 422),
    dependencies=[Depends(require_role("admin"))],
)
def list_users(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1_000_000),
    conn: Connection = Depends(get_connection),
) -> dict:
    items, total = user_service.list_users(conn, limit, offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}
