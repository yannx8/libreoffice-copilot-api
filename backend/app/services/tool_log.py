"""One row per call to LibreOffice, LanguageTool or the AI: how it went, never what the text said."""

import time
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import insert
from sqlalchemy.engine import Connection

from ..adapters.provider import ProviderError
from ..adapters.uno_client import OfficeRefused
from ..tables import tool_calls


@contextmanager
def tool_call(
    conn: Connection, tool: str, operation: str, edit_request_id: int | None = None, **summary: object
) -> Iterator[dict]:
    """Record the call. On success it joins the caller's transaction; on failure it is committed at once.

    So a failing call must come before the caller writes anything it would want to roll back.
    """
    call: dict = {"attempts": 1, "summary": dict(summary)}
    started = time.perf_counter()

    def record(status: str) -> None:
        conn.execute(
            insert(tool_calls).values(
                edit_request_id=edit_request_id,
                tool=tool,
                operation=operation,
                status=status,
                attempts=call["attempts"],
                duration_ms=round((time.perf_counter() - started) * 1000),
                summary=call["summary"],
            )
        )

    try:
        yield call
    except (ProviderError, OfficeRefused) as error:
        call["attempts"] = getattr(error, "attempts", 1)
        call["summary"]["code"] = error.code
        record(getattr(error, "kind", "error"))
        conn.commit()
        raise
    record("success")
