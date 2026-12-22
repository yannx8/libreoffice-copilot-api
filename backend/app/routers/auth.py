from fastapi import APIRouter, Depends
from sqlalchemy.engine import Connection

from ..db import get_connection
from ..errors import error_docs
from ..schemas import LoginRequest, LoginResponse, UserOut
from ..security import make_token
from ..services import user_service
from ..settings import get_settings

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=LoginResponse, responses=error_docs(401, 422))
def login(body: LoginRequest, conn: Connection = Depends(get_connection)) -> LoginResponse:
    """Exchange an email and password for a short-lived access token."""
    user = user_service.authenticate(conn, body.email, body.password.get_secret_value())
    return LoginResponse(
        access_token=make_token(user["id"]),
        expires_in=get_settings().jwt_ttl_minutes * 60,
        user=UserOut(id=user["id"], email=user["email"], role=user["role"], created_at=user["created_at"]),
    )
