import re
import shutil
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import func, insert, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.engine import Connection, RowMapping

from ..adapters import uno_client
from ..errors import ApiProblem
from ..settings import REPO_ROOT
from ..tables import ai_suggestions, document_members, document_versions, documents, templates, users
from . import audit_service, file_store, permissions
from .tool_log import tool_call

TEMPLATE_DIR = REPO_ROOT / "backend" / "office_templates"


# --- Versions ---


def _versions(document_id: int):
    source = document_versions.alias("source")
    return (
        select(
            document_versions,
            users.c.email.label("created_by_email"),
            source.c.number.label("restored_from"),
            ai_suggestions.c.id.label("change_id"),
            ai_suggestions.c.source.label("change_source"),
            ai_suggestions.c.operation["type"].astext.label("change_type"),
        )
        .join(users, users.c.id == document_versions.c.created_by)
        .outerjoin(source, source.c.id == document_versions.c.restored_from_id)
        .outerjoin(ai_suggestions, ai_suggestions.c.applied_version_id == document_versions.c.id)
        .where(document_versions.c.document_id == document_id)
        .order_by(document_versions.c.number.desc())
    )


def present_version(row: RowMapping) -> dict:
    change = None
    if row["change_id"] is not None:
        change = {"id": row["change_id"], "source": row["change_source"], "operation_type": row["change_type"]}
    return {
        "id": row["id"],
        "number": row["number"],
        "has_pdf": row["pdf_key"] is not None,
        "created_by": row["created_by_email"],
        "created_at": row["created_at"],
        "restored_from": row["restored_from"],
        "applied_change": change,
    }


def current_version(conn: Connection, document_id: int) -> RowMapping:
    return conn.execute(_versions(document_id).limit(1)).mappings().one()


def require_current(conn: Connection, document_id: int, number: int) -> RowMapping:
    """Paragraph positions only mean something for the version the user is looking at."""
    version = current_version(conn, document_id)
    if version["number"] != number:
        raise ApiProblem(409, "VERSION_CHANGED", "The document has a newer version. Reload it and try again")
    return version


def get_version(conn: Connection, document: RowMapping, version_id: int) -> RowMapping:
    version = (
        conn.execute(_versions(document["id"]).where(document_versions.c.id == version_id)).mappings().one_or_none()
    )
    # A reader is told nothing about versions that were never exported.
    if version is None or (document["access"] == "reader" and version["pdf_key"] is None):
        raise ApiProblem(404, "VERSION_NOT_FOUND", "Version not found")
    return version


def list_versions(conn: Connection, document: RowMapping) -> list[dict]:
    query = _versions(document["id"])
    if document["access"] == "reader":
        query = query.where(document_versions.c.pdf_key.is_not(None))
    return [present_version(row) for row in conn.execute(query).mappings()]


def lock(conn: Connection, document_id: int) -> None:
    """Until commit, nobody else can add a version to this document."""
    conn.execute(select(documents.c.id).where(documents.c.id == document_id).with_for_update())


def add_version(
    conn: Connection, document_id: int, key: str, user_id: int, restored_from_id: int | None = None
) -> int:
    """The caller holds the lock, or has just created the document."""
    highest = select(func.coalesce(func.max(document_versions.c.number), 0)).where(
        document_versions.c.document_id == document_id
    )
    return conn.execute(
        insert(document_versions)
        .values(
            document_id=document_id,
            number=conn.execute(highest).scalar_one() + 1,
            file_key=key,
            sha256=file_store.sha256(key),
            restored_from_id=restored_from_id,
            created_by=user_id,
        )
        .returning(document_versions.c.id)
    ).scalar_one()


def restore(conn: Connection, user: RowMapping, document: RowMapping, version_id: int) -> dict:
    """Restoring adds a new version, so the history is never rewritten."""
    old = get_version(conn, document, version_id)
    lock(conn, document["id"])
    key = file_store.new_key(document["format"])
    try:
        shutil.copyfile(file_store.path_of(old["file_key"]), file_store.path_of(key))
        file_store.save_blocks(key, file_store.load_blocks(old["file_key"]))
        add_version(conn, document["id"], key, user["id"], restored_from_id=old["id"])
        audit_service.record(
            conn, "version.restored", actor_id=user["id"], document_id=document["id"], from_version=old["number"]
        )
        conn.commit()
    except Exception:
        file_store.discard(key)
        raise
    return present_version(current_version(conn, document["id"]))


def export_pdf(conn: Connection, user: RowMapping, document: RowMapping, number: int | None) -> dict:
    query = _versions(document["id"])
    if number is not None:
        query = query.where(document_versions.c.number == number)
    version = conn.execute(query.limit(1)).mappings().one_or_none()
    if version is None:
        raise ApiProblem(404, "VERSION_NOT_FOUND", "Version not found")
    if version["pdf_key"] is None:
        key = file_store.new_key("pdf")
        try:
            with tool_call(conn, "libreoffice", "export_pdf"):
                uno_client.run(
                    "export_pdf", file_store.path_of(version["file_key"]),
                    target=file_store.path_of(key), format=document["format"],
                )
            saved = conn.execute(
                document_versions.update()
                .where(document_versions.c.id == version["id"], document_versions.c.pdf_key.is_(None))
                .values(pdf_key=key)
            )
            audit_service.record(
                conn, "version.exported", actor_id=user["id"], document_id=document["id"], version=version["number"]
            )
            conn.commit()
        except Exception:
            file_store.discard(key)
            raise
        if not saved.rowcount:  # Someone else exported the same version meanwhile.
            file_store.discard(key)
    return present_version(get_version(conn, document, version["id"]))


# --- Documents ---


def _create(conn: Connection, user: RowMapping, title: str, extension: str, key: str, blocks: list[dict], origin: str):
    file_store.save_blocks(key, blocks)
    document_id = conn.execute(
        insert(documents).values(owner_id=user["id"], title=title, format=extension).returning(documents.c.id)
    ).scalar_one()
    add_version(conn, document_id, key, user["id"])
    audit_service.record(conn, "document.created", actor_id=user["id"], document_id=document_id, origin=origin)
    conn.commit()
    return permissions.get_document(conn, user, document_id, "see")


def import_document(conn: Connection, user: RowMapping, filename: str, data: bytes) -> RowMapping:
    extension = file_store.check_upload(filename, data)
    title = re.sub(r"[\x00-\x1f]", "", Path(filename).stem).strip()[:120] or "Untitled"
    key = file_store.new_key(extension)
    try:
        file_store.path_of(key).write_bytes(data)
        with tool_call(conn, "libreoffice", "read", bytes=len(data)):
            blocks = uno_client.run("read", file_store.path_of(key))["blocks"]
        return _create(conn, user, title, extension, key, blocks, "upload")
    except Exception:
        file_store.discard(key)
        raise


def list_templates(conn: Connection) -> Sequence[RowMapping]:
    return conn.execute(select(templates).order_by(templates.c.name)).mappings().all()


def create_from_template(
    conn: Connection, user: RowMapping, template_id: int, title: str, fields: dict[str, str]
) -> RowMapping:
    template = conn.execute(select(templates).where(templates.c.id == template_id)).mappings().one_or_none()
    if template is None:
        raise ApiProblem(404, "TEMPLATE_NOT_FOUND", "Template not found")
    if set(fields) != set(template["allowed_fields"]):
        raise ApiProblem(422, "INVALID_FIELDS", f"Fill exactly these fields: {', '.join(template['allowed_fields'])}")
    if any("{{" in value or re.search(r"[\x00-\x08\x0b-\x1f]", value) for value in fields.values()):
        raise ApiProblem(422, "INVALID_FIELDS", "A field contains characters that are not allowed")
    key = file_store.new_key(template["format"])
    operations = [{"type": "find_replace", "find": f"{{{{{name}}}}}", "replace": value} for name, value in fields.items()]
    try:
        with tool_call(conn, "libreoffice", "fill_template"):
            result = uno_client.run(
                "edit", TEMPLATE_DIR / Path(template["file_key"]).name,
                target=file_store.path_of(key), format=template["format"], operations=operations,
            )
        return _create(conn, user, title, template["format"], key, result["blocks"], "template")
    except Exception:
        file_store.discard(key)
        raise


def list_documents(conn: Connection, user: RowMapping, limit: int, offset: int) -> tuple[Sequence[RowMapping], int]:
    query = permissions.visible_documents(user["id"])
    total = conn.execute(select(func.count()).select_from(query.subquery())).scalar_one()
    return conn.execute(query.order_by(documents.c.id.desc()).limit(limit).offset(offset)).mappings().all(), total


def content(conn: Connection, document: RowMapping, number: int | None) -> dict:
    query = _versions(document["id"])
    if number is not None:
        query = query.where(document_versions.c.number == number)
    version = conn.execute(query.limit(1)).mappings().one_or_none()
    if version is None:
        raise ApiProblem(404, "VERSION_NOT_FOUND", "Version not found")
    return {"version_number": version["number"], "blocks": file_store.load_blocks(version["file_key"])}


# --- Members ---


def list_members(conn: Connection, document_id: int) -> Sequence[RowMapping]:
    return (
        conn.execute(
            select(document_members.c.user_id, users.c.email, document_members.c.access)
            .join(users, users.c.id == document_members.c.user_id)
            .where(document_members.c.document_id == document_id)
            .order_by(users.c.email)
        )
        .mappings()
        .all()
    )


# TODO: P3 let the owner remove a person. Done when a DELETE members route exists, is audited and has a test.
def set_member(conn: Connection, user: RowMapping, document: RowMapping, email: str, access: str) -> dict:
    member = conn.execute(select(users.c.id, users.c.role).where(users.c.email == email)).mappings().one_or_none()
    # The account's role is a ceiling: a read-only user cannot be made a reviewer.
    allowed = ("editor", "reviewer") if access == "reviewer" else ("editor", "reviewer", "reader")
    if member is None or member["role"] not in allowed or member["id"] == document["owner_id"]:
        raise ApiProblem(422, "INVALID_MEMBER", f"This person cannot be added as a {access}")
    conn.execute(
        upsert(document_members)
        .values(document_id=document["id"], user_id=member["id"], access=access)
        .on_conflict_do_update(index_elements=["document_id", "user_id"], set_={"access": access})
    )
    audit_service.record(
        conn, "member.set", actor_id=user["id"], document_id=document["id"], user_id=member["id"], access=access
    )
    conn.commit()
    return {"user_id": member["id"], "email": email, "access": access}
