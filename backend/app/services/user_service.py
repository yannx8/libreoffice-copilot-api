from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, RowMapping

from ..errors import ApiProblem
from ..security import PUBLIC_USER_COLUMNS, hash_password, verify_password
from ..tables import users
from . import audit_service


def authenticate(conn: Connection, email: str, password: str) -> RowMapping:
    user = conn.execute(select(users).where(users.c.email == email)).mappings().one_or_none()
    # FIXME: P2 failed logins are audited but not limited. Done when repeated failures get a 429 and a test proves it.
    if not verify_password(password, user["password_hash"] if user else None):
        audit_service.record(conn, "auth.login_failed", actor_id=user["id"] if user else None)
        conn.commit()
        raise ApiProblem(401, "INVALID_CREDENTIALS", "Incorrect email or password")
    audit_service.record(conn, "auth.login_succeeded", actor_id=user["id"])
    conn.commit()
    return user


def create_user(conn: Connection, *, email: str, password: str, role: str, actor_id: int | None) -> RowMapping:
    created = (
        conn.execute(
            insert(users)
            .values(email=email, password_hash=hash_password(password), role=role)
            .on_conflict_do_nothing(index_elements=[users.c.email])
            .returning(*PUBLIC_USER_COLUMNS)
        )
        .mappings()
        .one_or_none()
    )
    if created is None:
        raise ApiProblem(409, "EMAIL_TAKEN", "A user with this email already exists")
    audit_service.record(conn, "user.created", actor_id=actor_id, user_id=created["id"], role=role)
    conn.commit()
    return created


def list_users(conn: Connection, limit: int, offset: int) -> tuple[Sequence[RowMapping], int]:
    total = conn.execute(select(func.count()).select_from(users)).scalar_one()
    rows = conn.execute(select(*PUBLIC_USER_COLUMNS).order_by(users.c.id).limit(limit).offset(offset)).mappings().all()
    return rows, total
