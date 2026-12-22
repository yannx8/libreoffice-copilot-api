"""Who may do what on one document. Every document route starts here."""

from typing import Literal

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.engine import Connection, RowMapping

from ..errors import ApiProblem
from ..tables import document_members, document_versions, documents, users

Action = Literal["see", "read", "review", "edit"]
ALLOWED: dict[str, tuple[Action, ...]] = {
    "owner": ("see", "read", "review", "edit"),
    "reviewer": ("see", "read", "review"),
    "reader": ("see",),  # Exported final versions only.
}

_latest = (
    select(func.max(document_versions.c.number))
    .where(document_versions.c.document_id == documents.c.id)
    .correlate(documents)
    .scalar_subquery()
)


def visible_documents(user_id: int):
    """Documents the user owns or was given access to, with what they are on each one."""
    return (
        select(
            documents,
            users.c.email.label("owner"),
            case((documents.c.owner_id == user_id, "owner"), else_=document_members.c.access).label("access"),
            _latest.label("latest_version"),
        )
        .join(users, users.c.id == documents.c.owner_id)
        .outerjoin(
            document_members,
            and_(document_members.c.document_id == documents.c.id, document_members.c.user_id == user_id),
        )
        .where(or_(documents.c.owner_id == user_id, document_members.c.user_id == user_id))
    )


def get_document(conn: Connection, user: RowMapping, document_id: int, action: Action) -> RowMapping:
    """404 to anyone without access, so nobody can find out which documents exist."""
    document = (
        conn.execute(visible_documents(user["id"]).where(documents.c.id == document_id)).mappings().one_or_none()
    )
    if document is None:
        raise ApiProblem(404, "DOCUMENT_NOT_FOUND", "Document not found")
    if action not in ALLOWED[document["access"]]:
        raise ApiProblem(403, "FORBIDDEN", "Your access to this document does not allow this action")
    return document
