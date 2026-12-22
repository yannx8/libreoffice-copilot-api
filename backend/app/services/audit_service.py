from typing import Any

from sqlalchemy import insert
from sqlalchemy.engine import Connection

from ..tables import audit_events


def record(
    conn: Connection, action: str, *, actor_id: int | None, document_id: int | None = None, **detail: Any
) -> None:
    """Add an audit event to the current transaction. The caller commits it with the action it describes."""
    conn.execute(
        insert(audit_events).values(actor_id=actor_id, action=action, document_id=document_id, detail=detail)
    )
