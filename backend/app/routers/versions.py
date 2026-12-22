from typing import Annotated, Literal

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from ..errors import ApiProblem, error_docs
from ..schemas import VersionOut
from ..services import document_service, file_store, permissions
from .documents import Conn, Id, User

router = APIRouter(prefix="/documents/{document_id}", tags=["Versions"])


@router.get("/versions", response_model=list[VersionOut], responses=error_docs(401, 404, 422))
def list_versions(document_id: Id, user: User, conn: Conn):
    """Revision history, newest first. A read-only user sees exported versions only."""
    return document_service.list_versions(conn, permissions.get_document(conn, user, document_id, "see"))


@router.post(
    "/export", status_code=201, response_model=VersionOut, responses=error_docs(401, 403, 404, 422, 502, 504)
)
def export_pdf(
    document_id: Id, user: User, conn: Conn, version: Annotated[int | None, Query(ge=1, le=2**31 - 1)] = None
):
    """Export a version to PDF, by default the latest. The editable file is kept."""
    document = permissions.get_document(conn, user, document_id, "edit")
    return document_service.export_pdf(conn, user, document, version)


@router.post(
    "/restore/{version_id}", status_code=201, response_model=VersionOut,
    responses=error_docs(401, 403, 404, 422, 502, 504),
)
def restore(document_id: Id, version_id: Id, user: User, conn: Conn):
    """Bring back an earlier version as a new one. Nothing is deleted from the history."""
    document = permissions.get_document(conn, user, document_id, "edit")
    return document_service.restore(conn, user, document, version_id)


@router.get("/versions/{version_id}/file", response_class=FileResponse, responses=error_docs(401, 403, 404, 422))
def download(
    document_id: Id, version_id: Id, user: User, conn: Conn,
    format: Annotated[Literal["original", "pdf"], Query()] = "original",
):
    """Download the editable file, or the PDF of an exported version."""
    document = permissions.get_document(conn, user, document_id, "see" if format == "pdf" else "read")
    version = document_service.get_version(conn, document, version_id)
    key = version["pdf_key"] if format == "pdf" else version["file_key"]
    if key is None:
        raise ApiProblem(404, "NOT_EXPORTED", "Export this version to PDF first")
    extension = "pdf" if format == "pdf" else document["format"]
    return FileResponse(
        file_store.path_of(key),
        filename=f"{document['title']} v{version['number']}.{extension}",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )
