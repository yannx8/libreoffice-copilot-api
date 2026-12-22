"""Tie changes to their document and requests to a completion time

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(op.f("uq_edit_requests_document_id_id"), "edit_requests", ["document_id", "id"])
    op.create_check_constraint(
        op.f("ck_edit_requests_finished_has_time"),
        "edit_requests",
        "(status IN ('completed', 'failed', 'refused')) = (completed_at IS NOT NULL)",
    )

    # No default: nothing writes changes before phase 3, so the table is still empty.
    op.add_column("ai_suggestions", sa.Column("document_id", sa.BigInteger(), nullable=False))
    op.drop_constraint(op.f("fk_ai_suggestions_edit_request_id"), "ai_suggestions", type_="foreignkey")
    op.drop_constraint(op.f("fk_ai_suggestions_applied_version_id"), "ai_suggestions", type_="foreignkey")
    op.create_foreign_key(
        op.f("fk_ai_suggestions_document_id_edit_request_id"),
        "ai_suggestions", "edit_requests",
        ["document_id", "edit_request_id"], ["document_id", "id"],
    )
    op.create_foreign_key(
        op.f("fk_ai_suggestions_document_id_applied_version_id"),
        "ai_suggestions", "document_versions",
        ["document_id", "applied_version_id"], ["document_id", "id"],
    )


def downgrade() -> None:
    op.drop_constraint(op.f("fk_ai_suggestions_document_id_applied_version_id"), "ai_suggestions", type_="foreignkey")
    op.drop_constraint(op.f("fk_ai_suggestions_document_id_edit_request_id"), "ai_suggestions", type_="foreignkey")
    op.create_foreign_key(
        op.f("fk_ai_suggestions_applied_version_id"),
        "ai_suggestions", "document_versions", ["applied_version_id"], ["id"],
    )
    op.create_foreign_key(
        op.f("fk_ai_suggestions_edit_request_id"), "ai_suggestions", "edit_requests", ["edit_request_id"], ["id"]
    )
    op.drop_column("ai_suggestions", "document_id")
    op.drop_constraint(op.f("ck_edit_requests_finished_has_time"), "edit_requests", type_="check")
    op.drop_constraint(op.f("uq_edit_requests_document_id_id"), "edit_requests", type_="unique")
