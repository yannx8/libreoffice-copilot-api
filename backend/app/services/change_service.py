"""The approval engine: every change is proposed, decided by a person, and only then applied by LibreOffice."""

import hashlib
from collections.abc import Sequence

from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import Connection, RowMapping

from ..adapters import uno_client
from ..adapters.provider import ProviderError
from ..errors import ApiProblem
from ..tables import ai_suggestions, edit_requests, review_decisions, users
from . import audit_service, document_service, file_store
from .tool_log import tool_call

WRITER_FORMATS = ("odt", "docx")
WRITER_ONLY = ("insert_paragraphs", "insert_table", "apply_style", "insert_page_numbers")


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# --- Reading ---


def _changes(document_id: int):
    return (
        select(
            ai_suggestions,
            review_decisions.c.decision,
            review_decisions.c.comment,
            review_decisions.c.created_at.label("decided_at"),
            users.c.email.label("reviewer"),
        )
        .outerjoin(review_decisions, review_decisions.c.suggestion_id == ai_suggestions.c.id)
        .outerjoin(users, users.c.id == review_decisions.c.reviewer_id)
        .where(ai_suggestions.c.document_id == document_id)
    )


def present(row: RowMapping) -> dict:
    decision = None
    if row["decision"] is not None:
        decision = {
            "decision": row["decision"], "reviewer": row["reviewer"],
            "comment": row["comment"], "created_at": row["decided_at"],
        }
    return {**row, "decision": decision}


def get_change(conn: Connection, document_id: int, change_id: int) -> RowMapping:
    row = conn.execute(_changes(document_id).where(ai_suggestions.c.id == change_id)).mappings().one_or_none()
    if row is None:
        raise ApiProblem(404, "CHANGE_NOT_FOUND", "Change not found")
    return row


def list_changes(
    conn: Connection, document_id: int, status: str | None, limit: int, offset: int
) -> tuple[list[dict], int]:
    query = _changes(document_id)
    if status:
        query = query.where(ai_suggestions.c.status == status)
    total = conn.execute(select(func.count()).select_from(query.subquery())).scalar_one()
    rows = conn.execute(query.order_by(ai_suggestions.c.id.desc()).limit(limit).offset(offset)).mappings()
    return [present(row) for row in rows], total


def get_edit_request(conn: Connection, document_id: int, request_id: int) -> dict:
    request = (
        conn.execute(
            select(edit_requests).where(edit_requests.c.id == request_id, edit_requests.c.document_id == document_id)
        )
        .mappings()
        .one_or_none()
    )
    if request is None:
        raise ApiProblem(404, "EDIT_REQUEST_NOT_FOUND", "Request not found")
    rows = conn.execute(
        _changes(document_id).where(ai_suggestions.c.edit_request_id == request_id).order_by(ai_suggestions.c.id)
    ).mappings()
    return {**request, "changes": [present(row) for row in rows]}


# --- Proposing ---


def open_request(
    conn: Connection, user: RowMapping, document_id: int, version_id: int, kind: str, selection: dict,
    instruction: str | None = None, status: str = "running",
) -> int:
    return conn.execute(
        insert(edit_requests)
        .values(
            document_id=document_id, base_version_id=version_id, requested_by=user["id"],
            kind=kind, instruction=instruction, selection=selection, status=status,
        )
        .returning(edit_requests.c.id)
    ).scalar_one()


def close_request(conn: Connection, request_id: int, status: str, error_code: str | None = None) -> None:
    conn.execute(
        update(edit_requests)
        .where(edit_requests.c.id == request_id)
        .values(status=status, error_code=error_code, completed_at=func.now())
    )


def selected_blocks(blocks: Sequence[dict], indexes: Sequence[int]) -> list[dict]:
    if max(indexes) >= len(blocks):
        raise ApiProblem(422, "INVALID_SELECTION", "The selection is outside the document")
    chosen = [blocks[index] for index in sorted(set(indexes))]
    if any(block["kind"] == "value" for block in chosen):
        raise ApiProblem(422, "INVALID_SELECTION", "Numbers and formulas cannot be edited")
    return chosen


def replace_operation(block: dict, text: str, start: int = 0, end: int | None = None) -> dict:
    """Replace block text[start:end]. The hash ties the change to the exact text the user saw."""
    return {
        "type": "replace_text", "blockIndex": block["index"], "blockHash": text_hash(block["text"]),
        "start": start, "end": len(block["text"]) if end is None else end, "text": text,
    }


def add_change(
    conn: Connection, document_id: int, request_id: int, source: str, operation: dict,
    original: str | None, proposed: str | None, rationale: str | None = None,
) -> int:
    return conn.execute(
        insert(ai_suggestions)
        .values(
            document_id=document_id, edit_request_id=request_id, source=source, operation=operation,
            original_text=original, original_hash=operation.get("blockHash"),
            proposed_text=proposed, rationale=rationale,
        )
        .returning(ai_suggestions.c.id)
    ).scalar_one()


def propose_manual(
    conn: Connection, user: RowMapping, document: RowMapping, version_number: int, operation: dict
) -> dict:
    """The user's own edit follows the same path as an AI proposal. It also works when every provider is down."""
    kind = operation["type"]
    if kind in WRITER_ONLY and document["format"] not in WRITER_FORMATS:
        raise ApiProblem(422, "NOT_SUPPORTED", "This change is only available for text documents")
    version = document_service.require_current(conn, document["id"], version_number)
    blocks = file_store.load_blocks(version["file_key"])
    original = proposed = None
    if "blockIndex" in operation:
        block = selected_blocks(blocks, [operation["blockIndex"]])[0]
        if kind in WRITER_ONLY and block["kind"] != "paragraph":
            raise ApiProblem(422, "INVALID_SELECTION", "Choose a paragraph outside a table")
        operation = {**operation, "blockHash": text_hash(block["text"])}
        if kind == "replace_text":
            if operation["text"] == block["text"]:
                raise ApiProblem(422, "NO_CHANGE", "The new text is the same as the current text")
            operation = replace_operation(block, operation["text"])
            original, proposed = block["text"], operation["text"]
        elif kind == "insert_paragraphs":
            proposed = "\n".join(part["text"] for part in operation["paragraphs"])
        elif kind == "insert_table":
            proposed = "\n".join(" | ".join(row) for row in operation["rows"])
        else:
            original = block["text"]
    elif kind == "find_replace":
        count = sum(block["text"].count(operation["find"]) for block in blocks if block["kind"] != "value")
        if not count:
            raise ApiProblem(422, "NO_CHANGE", "This text is not in the document")
        operation = {**operation, "expectedCount": count}
        original, proposed = operation["find"], operation["replace"]
    request_id = open_request(conn, user, document["id"], version["id"], "manual", {"type": kind})
    close_request(conn, request_id, "completed")
    change_id = add_change(conn, document["id"], request_id, "manual", operation, original, proposed)
    audit_service.record(
        conn, "change.proposed", actor_id=user["id"], document_id=document["id"], change_id=change_id, source="manual"
    )
    conn.commit()
    return present(get_change(conn, document["id"], change_id))


# --- Deciding ---


def decide(
    conn: Connection, user: RowMapping, document_id: int, change_id: int,
    decision: str, comment: str | None, replacement: str | None,
) -> dict:
    change = get_change(conn, document_id, change_id)
    values: dict = {"status": decision}
    if replacement is not None and replacement != change["proposed_text"]:
        if decision != "approved" or replacement not in change["operation"].get("alternatives", []):
            raise ApiProblem(422, "INVALID_REPLACEMENT", "Choose one of the listed suggestions")
        values |= {"proposed_text": replacement, "operation": {**change["operation"], "text": replacement}}
    # The status is checked in the UPDATE itself: two people deciding at once cannot both succeed.
    decided = conn.execute(
        update(ai_suggestions)
        .where(ai_suggestions.c.id == change_id, ai_suggestions.c.status == "proposed")
        .values(**values)
    )
    if not decided.rowcount:
        conn.rollback()
        raise ApiProblem(409, "ALREADY_DECIDED", "This change is no longer waiting for a decision")
    conn.execute(
        insert(review_decisions).values(
            suggestion_id=change_id, reviewer_id=user["id"], decision=decision, comment=comment
        )
    )
    audit_service.record(
        conn, f"change.{decision}", actor_id=user["id"], document_id=document_id, change_id=change_id
    )
    conn.commit()
    return present(get_change(conn, document_id, change_id))


# --- Applying ---


def _texts(blocks: Sequence[dict]) -> list[str | None]:
    # Formula results may legitimately change when a cell they read changes.
    return [None if block["kind"] == "value" else block["text"] for block in blocks]


def _only_target_changed(before: Sequence[dict], after: Sequence[dict], operation: dict, touched: dict) -> bool:
    """Read-back check: every block the user did not approve a change for must have the same text as before."""
    old, new = _texts(before), _texts(after)
    kind = operation["type"]
    if kind in ("apply_style", "insert_page_numbers"):
        return old == new
    if kind == "find_replace":
        return new == [text and text.replace(operation["find"], operation["replace"]) for text in old]
    index = touched["index"]  # For an insertion, the first new block.
    kept_after = old[index + 1 :] if kind == "replace_text" else old[index:]
    tail_matches = new[len(new) - len(kept_after) :] == kept_after
    return len(new) >= index + len(kept_after) and old[:index] == new[:index] and tail_matches


def _rebase(conn: Connection, document_id: int, applied: RowMapping, old_text: str) -> None:
    """Move the other open corrections of the same paragraph, so accepting one does not block the rest.

    Only their position changes. A correction that overlaps the applied one is left alone and turns stale.
    """
    done = applied["operation"]
    new_hash = text_hash(old_text[: done["start"]] + done["text"] + old_text[done["end"] :])
    shift = len(done["text"]) - (done["end"] - done["start"])
    others = conn.execute(
        select(ai_suggestions.c.id, ai_suggestions.c.operation).where(
            ai_suggestions.c.document_id == document_id,
            ai_suggestions.c.id != applied["id"],
            ai_suggestions.c.status.in_(("proposed", "approved")),
            ai_suggestions.c.original_hash == done["blockHash"],
            ai_suggestions.c.source == "languagetool",
        )
    ).mappings().all()
    for other in others:
        operation = dict(other["operation"])
        if operation["blockIndex"] != done["blockIndex"]:
            continue
        if operation["start"] >= done["end"]:
            operation["start"] += shift
            operation["end"] += shift
        elif operation["end"] > done["start"]:
            continue
        operation["blockHash"] = new_hash
        conn.execute(
            update(ai_suggestions)
            .where(ai_suggestions.c.id == other["id"])
            .values(operation=operation, original_hash=new_hash)
        )


NOT_APPLICABLE = {
    "proposed": ("NOT_APPROVED", "Approve this change before applying it"),
    "rejected": ("CHANGE_REJECTED", "This change was rejected"),
    "applied": ("ALREADY_APPLIED", "This change was already applied"),
    "stale": ("CHANGE_STALE", "The text has changed since this proposal was made"),
}


def apply(conn: Connection, user: RowMapping, document: RowMapping, change_id: int) -> dict:
    document_id = document["id"]
    # ponytail: the lock is held while LibreOffice works, about 2 s. Use a job queue if documents get many editors.
    document_service.lock(conn, document_id)
    change = get_change(conn, document_id, change_id)
    if change["status"] != "approved":
        raise ApiProblem(409, *NOT_APPLICABLE[change["status"]])
    base = document_service.current_version(conn, document_id)
    before = file_store.load_blocks(base["file_key"])
    operation = change["operation"]
    key = file_store.new_key(document["format"])
    try:
        try:
            with tool_call(conn, "libreoffice", operation["type"], change["edit_request_id"]):
                result = uno_client.run(
                    "edit", file_store.path_of(base["file_key"]),
                    target=file_store.path_of(key), format=document["format"], operations=[operation],
                )
                if not _only_target_changed(before, result["blocks"], operation, result["touched"][0]):
                    raise ProviderError("error", "UNEXPECTED_EDIT", "The edit changed other text, so it was discarded")
        except uno_client.OfficeRefused as error:
            if error.code != "STALE":
                raise
            conn.execute(
                update(ai_suggestions)
                .where(ai_suggestions.c.id == change_id, ai_suggestions.c.status == "approved")
                .values(status="stale")
            )
            audit_service.record(
                conn, "change.stale", actor_id=user["id"], document_id=document_id, change_id=change_id
            )
            conn.commit()
            raise ApiProblem(409, *NOT_APPLICABLE["stale"]) from None
        file_store.save_blocks(key, result["blocks"])
        version_id = document_service.add_version(conn, document_id, key, user["id"])
        applied = conn.execute(
            update(ai_suggestions)
            .where(ai_suggestions.c.id == change_id, ai_suggestions.c.status == "approved")
            .values(status="applied", applied_version_id=version_id)
        )
        if not applied.rowcount:
            raise ApiProblem(409, *NOT_APPLICABLE["applied"])
        if operation["type"] == "replace_text":
            _rebase(conn, document_id, change, before[result["touched"][0]["index"]]["text"])
        audit_service.record(
            conn, "change.applied", actor_id=user["id"], document_id=document_id,
            change_id=change_id, version=base["number"] + 1,
        )
        conn.commit()
    except Exception:
        file_store.discard(key)
        raise
    return {
        "change": present(get_change(conn, document_id, change_id)),
        "version": document_service.present_version(document_service.current_version(conn, document_id)),
    }
