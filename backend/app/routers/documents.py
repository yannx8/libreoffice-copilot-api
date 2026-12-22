from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.engine import Connection, RowMapping

from ..db import get_connection
from ..errors import error_docs
from ..schemas import (
    AuditEventOut,
    ContentOut,
    DocumentOut,
    DocumentPage,
    FromTemplate,
    MemberIn,
    MemberOut,
    TemplateOut,
)
from ..security import current_user, require_role
from ..services import document_service, permissions
from ..settings import get_settings
from ..tables import audit_events, users

router = APIRouter(tags=["Documents"])

Conn = Annotated[Connection, Depends(get_connection)]
User = Annotated[RowMapping, Depends(current_user)]
Editor = Annotated[RowMapping, Depends(require_role("editor"))]
Id = Annotated[int, Path(ge=1, le=2**62)]


@router.get("/templates", response_model=list[TemplateOut], responses=error_docs(401, 403))
def list_templates(_: Editor, conn: Conn):
    """Safe templates and the fields to fill in."""
    return document_service.list_templates(conn)


@router.post(
    "/documents/import", status_code=201, response_model=DocumentOut,
    responses=error_docs(401, 403, 411, 413, 415, 422, 502, 504),
)
def import_document(file: UploadFile, user: Editor, conn: Conn):
    """Upload an ODT, DOCX, ODS or ODP file. It becomes version 1 and is never modified afterwards."""
    data = file.file.read(get_settings().max_upload_bytes + 1)
    return document_service.import_document(conn, user, file.filename or "", data)


@router.post(
    "/documents/from-template", status_code=201, response_model=DocumentOut,
    responses=error_docs(401, 403, 404, 422, 502, 504),
)
def create_from_template(body: FromTemplate, user: Editor, conn: Conn):
    """Create a text document from a template."""
    return document_service.create_from_template(conn, user, body.template_id, body.title, body.fields)


@router.get("/documents", response_model=DocumentPage, responses=error_docs(401, 422))
def list_documents(
    user: User,
    conn: Conn,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    """Documents you own or were given access to, newest first."""
    items, total = document_service.list_documents(conn, user, limit, offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/documents/{document_id}", response_model=DocumentOut, responses=error_docs(401, 404, 422))
def get_document(document_id: Id, user: User, conn: Conn):
    return permissions.get_document(conn, user, document_id, "see")


@router.get(
    "/documents/{document_id}/content", response_model=ContentOut, responses=error_docs(401, 403, 404, 422, 502, 504)
)
def get_content(
    document_id: Id, user: User, conn: Conn, version: Annotated[int | None, Query(ge=1, le=2**31 - 1)] = None
):
    """Paragraphs and cells of a version, by default the latest."""
    document = permissions.get_document(conn, user, document_id, "read")
    return document_service.content(conn, document, version)


@router.get(
    "/documents/{document_id}/members", response_model=list[MemberOut], responses=error_docs(401, 403, 404, 422)
)
def list_members(document_id: Id, user: User, conn: Conn):
    permissions.get_document(conn, user, document_id, "edit")
    return document_service.list_members(conn, document_id)


@router.put("/documents/{document_id}/members", response_model=MemberOut, responses=error_docs(401, 403, 404, 422))
def set_member(document_id: Id, body: MemberIn, user: User, conn: Conn):
    """Give someone access, or change it. A reviewer reads and decides; a reader sees exported versions only."""
    document = permissions.get_document(conn, user, document_id, "edit")
    return document_service.set_member(conn, user, document, body.email, body.access)


@router.get(
    "/documents/{document_id}/audit", response_model=list[AuditEventOut], responses=error_docs(401, 403, 404, 422)
)
def list_audit(
    document_id: Id, user: User, conn: Conn, limit: Annotated[int, Query(ge=1, le=100)] = 50
):
    """Who did what on this document, newest first."""
    permissions.get_document(conn, user, document_id, "edit")
    return (
        conn.execute(
            select(audit_events, users.c.email.label("actor"))
            .outerjoin(users, users.c.id == audit_events.c.actor_id)
            .where(audit_events.c.document_id == document_id)
            .order_by(audit_events.c.id.desc())
            .limit(limit)
        )
        .mappings()
        .all()
    )
