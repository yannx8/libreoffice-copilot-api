"""Rules the database enforces by itself, whatever the application code does."""

from datetime import datetime, timezone

import pytest
from alembic import command
from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError

from app.db import engine
from app.tables import ai_suggestions, document_versions, documents, edit_requests


@pytest.fixture
def two_documents(conn, make_user):
    """Two documents with one version each: [(document_id, version_id), ...]."""
    owner = make_user("editor")["id"]
    result = []
    for name in ("a", "b"):
        document_id = conn.execute(
            insert(documents).values(owner_id=owner, title=name, format="odt").returning(documents.c.id)
        ).scalar_one()
        version_id = conn.execute(
            insert(document_versions)
            .values(document_id=document_id, number=1, file_key=name, sha256="0", created_by=owner)
            .returning(document_versions.c.id)
        ).scalar_one()
        result.append((document_id, version_id))
    return owner, result


def add_version(conn, owner, document_id, number, **extra):
    conn.execute(
        insert(document_versions).values(
            document_id=document_id, number=number, file_key=f"new{number}", sha256="0", created_by=owner, **extra
        )
    )


def test_a_version_number_is_used_once_per_document(conn, two_documents):
    owner, [(document_id, _), _] = two_documents
    with pytest.raises(IntegrityError, match="uq_document_versions_document_id_number"):
        add_version(conn, owner, document_id, 1)


def test_a_version_of_another_document_cannot_be_restored_or_edited(conn, two_documents):
    owner, [(document_id, own_version), (_, foreign_version)] = two_documents
    add_version(conn, owner, document_id, 2, restored_from_id=own_version)
    # The savepoint keeps the transaction usable after the first rejected insert.
    with pytest.raises(IntegrityError, match="restored_from_id"), conn.begin_nested():
        add_version(conn, owner, document_id, 3, restored_from_id=foreign_version)
    with pytest.raises(IntegrityError, match="base_version_id"):
        conn.execute(
            insert(edit_requests).values(
                document_id=document_id, base_version_id=foreign_version, requested_by=owner,
                kind="ai", selection={}, status="pending",
            )
        )


def add_request(conn, owner, document_id, version_id, **extra) -> int:
    values = {"kind": "manual", "selection": {}, "status": "pending", **extra}
    return conn.execute(
        insert(edit_requests)
        .values(document_id=document_id, base_version_id=version_id, requested_by=owner, **values)
        .returning(edit_requests.c.id)
    ).scalar_one()


def test_a_change_is_applied_only_with_a_version_of_its_own_document(conn, two_documents):
    owner, [(document_id, own_version), (other_document, foreign_version)] = two_documents
    request_id = add_request(conn, owner, document_id, own_version)

    def add_change(**values):
        conn.execute(insert(ai_suggestions).values(
            **{"document_id": document_id, "edit_request_id": request_id, "source": "manual", "operation": {}, **values}
        ))

    with pytest.raises(IntegrityError, match="applied_has_version"), conn.begin_nested():
        add_change(status="applied")
    with pytest.raises(IntegrityError, match="document_id_applied_version_id"), conn.begin_nested():
        add_change(status="applied", applied_version_id=foreign_version)
    with pytest.raises(IntegrityError, match="document_id_edit_request_id"), conn.begin_nested():
        add_change(document_id=other_document)
    add_change(status="applied", applied_version_id=own_version)


def test_a_request_has_a_completion_time_exactly_when_it_is_finished(conn, two_documents):
    owner, [(document_id, version_id), _] = two_documents
    now = datetime.now(timezone.utc)
    for status, completed_at in (("completed", None), ("refused", None), ("running", now)):
        with pytest.raises(IntegrityError, match="finished_has_time"), conn.begin_nested():
            add_request(conn, owner, document_id, version_id, status=status, completed_at=completed_at)
    add_request(conn, owner, document_id, version_id, status="failed", completed_at=now)


def test_migration_matches_the_tables_and_can_be_undone(alembic_config):
    command.check(alembic_config)
    engine.dispose()
    command.downgrade(alembic_config, "base")
    with engine.connect() as conn:
        left = conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars().all()
    command.upgrade(alembic_config, "head")
    assert left == ["alembic_version"]
