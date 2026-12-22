from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Query

from ..errors import error_docs
from ..schemas import (
    ApplyOut,
    ChangeOut,
    ChangePage,
    DecisionIn,
    EditRequestOut,
    ManualChange,
    ProofreadOut,
    ProofreadRequest,
    SuggestRequest,
)
from ..services import ai_service, change_service, permissions, proofread_service
from .documents import Conn, Id, User

router = APIRouter(prefix="/documents/{document_id}", tags=["Changes"])


@router.post(
    "/ai/suggest", status_code=202, response_model=EditRequestOut,
    responses=error_docs(401, 403, 404, 409, 422, 502, 503, 504),
)
def suggest(document_id: Id, body: SuggestRequest, user: User, conn: Conn, background: BackgroundTasks):
    """Ask the local AI for a proposal. It runs in the background: poll the edit request until it is finished.

    The document does not change. Each proposal still needs a decision, then a call to apply it.
    """
    document = permissions.get_document(conn, user, document_id, "edit")
    request = ai_service.request_suggestion(
        conn, user, document, body.version_number, body.task, body.block_indexes,
        body.instruction.strip(), body.target_language,
    )
    background.add_task(ai_service.run_suggestion, request["id"])
    return request


@router.get(
    "/edit-requests/{request_id}", response_model=EditRequestOut, responses=error_docs(401, 403, 404, 422)
)
def get_edit_request(document_id: Id, request_id: Id, user: User, conn: Conn):
    permissions.get_document(conn, user, document_id, "read")
    return change_service.get_edit_request(conn, document_id, request_id)


@router.post(
    "/proofread", response_model=ProofreadOut, responses=error_docs(401, 403, 404, 409, 422, 502, 503, 504)
)
def proofread(document_id: Id, body: ProofreadRequest, user: User, conn: Conn):
    """Check the selected text with LanguageTool. Each correction becomes a proposal of its own."""
    document = permissions.get_document(conn, user, document_id, "edit")
    return proofread_service.proofread(
        conn, user, document, body.version_number, body.block_indexes, body.language
    )


@router.get("/changes", response_model=ChangePage, responses=error_docs(401, 403, 404, 422))
def list_changes(
    document_id: Id,
    user: User,
    conn: Conn,
    status: Literal["proposed", "approved", "rejected", "applied", "stale"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    permissions.get_document(conn, user, document_id, "read")
    items, total = change_service.list_changes(conn, document_id, status, limit, offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post(
    "/changes", status_code=201, response_model=ChangeOut, responses=error_docs(401, 403, 404, 409, 422)
)
def propose_change(document_id: Id, body: ManualChange, user: User, conn: Conn):
    """Propose your own edit: text, table, style, headings or page numbers. Works without any provider."""
    document = permissions.get_document(conn, user, document_id, "edit")
    return change_service.propose_manual(
        conn, user, document, body.version_number, body.operation.model_dump(by_alias=True)
    )


@router.post(
    "/changes/{change_id}/decision", response_model=ChangeOut, responses=error_docs(401, 403, 404, 409, 422)
)
def decide(document_id: Id, change_id: Id, body: DecisionIn, user: User, conn: Conn):
    """Approve or reject one change. This is the human step: nothing is applied without it."""
    permissions.get_document(conn, user, document_id, "review")
    return change_service.decide(
        conn, user, document_id, change_id, body.decision, body.comment, body.replacement
    )


@router.post(
    "/changes/{change_id}/apply", response_model=ApplyOut,
    responses=error_docs(401, 403, 404, 409, 422, 502, 504),
)
def apply_change(document_id: Id, change_id: Id, user: User, conn: Conn):
    """Let LibreOffice make an approved change. The result is saved as a new version."""
    document = permissions.get_document(conn, user, document_id, "edit")
    return change_service.apply(conn, user, document, change_id)
