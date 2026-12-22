from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.engine import Connection, RowMapping

from .db import get_connection
from .errors import ApiProblem
from .settings import get_settings
from .tables import users

# Every query except login uses these columns, so the hash cannot reach a response or a log.
PUBLIC_USER_COLUMNS = [column for column in users.c if column.name != "password_hash"]

hasher = PasswordHasher()
bearer = HTTPBearer(auto_error=False, description="Access token returned by POST /api/v1/auth/login")

# Checked when the email is unknown, so both failures take the same time
# and the response time does not reveal which emails exist.
_DUMMY_HASH = hasher.hash("no user has this password")


def hash_password(password: str) -> str:
    return hasher.hash(password)


def verify_password(password: str, stored_hash: str | None) -> bool:
    try:
        return hasher.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def make_token(user_id: int) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    claims = {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=settings.jwt_ttl_minutes)}
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm="HS256")


def _unauthenticated(message: str) -> ApiProblem:
    return ApiProblem(401, "UNAUTHENTICATED", message, headers={"WWW-Authenticate": "Bearer"})


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    conn: Connection = Depends(get_connection),
) -> RowMapping:
    """The token only proves identity. The role is read from the database, so a change applies at once."""
    if credentials is None:
        raise _unauthenticated("Authentication required")
    try:
        claims = jwt.decode(
            credentials.credentials,
            get_settings().jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise _unauthenticated("Invalid or expired access token") from None
    user = conn.execute(select(*PUBLIC_USER_COLUMNS).where(users.c.id == user_id)).mappings().one_or_none()
    if user is None:
        raise _unauthenticated("Invalid or expired access token")
    return user


def require_role(*roles: str) -> Callable[..., RowMapping]:
    def check(user: RowMapping = Depends(current_user)) -> RowMapping:
        if user["role"] not in roles:
            raise ApiProblem(403, "FORBIDDEN", "Your role does not allow this action")
        return user

    return check
