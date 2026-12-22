"""Database schema (SQLAlchemy Core). Alembic migrations are generated from this file."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

ROLES = ("admin", "editor", "reviewer", "reader")
MEMBER_ACCESS = ("reviewer", "reader")
DOCUMENT_FORMATS = ("odt", "docx", "ods", "odp")
EDIT_KINDS = ("ai", "proofread", "manual")
EDIT_REQUEST_STATUSES = ("pending", "running", "completed", "failed", "refused")
SUGGESTION_SOURCES = ("ai", "languagetool", "manual")
SUGGESTION_STATUSES = ("proposed", "approved", "rejected", "applied", "stale")
DECISIONS = ("approved", "rejected")
TOOL_CALL_STATUSES = ("success", "error", "timeout", "unavailable")

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_N_name)s",
        "pk": "pk_%(table_name)s",
    }
)


def _id() -> Column:
    return Column("id", BigInteger, Identity(always=True), primary_key=True)


def _created_at() -> Column:
    return Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now())


def _one_of(column: str, values: tuple[str, ...]) -> CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=column)


users = Table(
    "users",
    metadata,
    _id(),
    Column("email", Text, nullable=False, unique=True),
    Column("password_hash", Text, nullable=False),
    Column("role", Text, nullable=False),
    _created_at(),
    _one_of("role", ROLES),
    CheckConstraint("email = lower(email)", name="email_lowercase"),
)

documents = Table(
    "documents",
    metadata,
    _id(),
    Column("owner_id", ForeignKey("users.id"), nullable=False, index=True),
    Column("title", Text, nullable=False),
    Column("format", Text, nullable=False),
    _created_at(),
    _one_of("format", DOCUMENT_FORMATS),
)

document_members = Table(
    "document_members",
    metadata,
    Column("document_id", ForeignKey("documents.id"), primary_key=True),
    Column("user_id", ForeignKey("users.id"), primary_key=True, index=True),
    Column("access", Text, nullable=False),
    _created_at(),
    _one_of("access", MEMBER_ACCESS),
)

# The current version of a document is the one with the highest number:
# applying a change and restoring an old version both add a new row.
document_versions = Table(
    "document_versions",
    metadata,
    _id(),
    Column("document_id", ForeignKey("documents.id"), nullable=False),
    Column("number", Integer, nullable=False),
    Column("file_key", Text, nullable=False, unique=True),
    Column("sha256", Text, nullable=False),
    Column("pdf_key", Text, unique=True),
    Column("restored_from_id", BigInteger),
    Column("created_by", ForeignKey("users.id"), nullable=False),
    _created_at(),
    # Also stops two simultaneous edits from both becoming version N+1.
    UniqueConstraint("document_id", "number"),
    # Target of the composite keys that keep a version inside its own document.
    UniqueConstraint("document_id", "id"),
    ForeignKeyConstraint(
        ["document_id", "restored_from_id"], ["document_versions.document_id", "document_versions.id"]
    ),
    CheckConstraint("number >= 1", name="number_positive"),
)

templates = Table(
    "templates",
    metadata,
    _id(),
    Column("name", Text, nullable=False, unique=True),
    Column("format", Text, nullable=False),
    Column("file_key", Text, nullable=False, unique=True),
    Column("allowed_fields", JSONB, nullable=False),
    _created_at(),
    _one_of("format", DOCUMENT_FORMATS),
)

edit_requests = Table(
    "edit_requests",
    metadata,
    _id(),
    Column("document_id", ForeignKey("documents.id"), nullable=False),
    Column("base_version_id", BigInteger, nullable=False),
    Column("requested_by", ForeignKey("users.id"), nullable=False),
    Column("kind", Text, nullable=False),
    Column("instruction", Text),
    Column("selection", JSONB, nullable=False),
    Column("status", Text, nullable=False),
    Column("error_code", Text),
    _created_at(),
    Column("completed_at", DateTime(timezone=True)),
    ForeignKeyConstraint(
        ["document_id", "base_version_id"], ["document_versions.document_id", "document_versions.id"]
    ),
    _one_of("kind", EDIT_KINDS),
    _one_of("status", EDIT_REQUEST_STATUSES),
    CheckConstraint(
        "(status IN ('completed', 'failed', 'refused')) = (completed_at IS NOT NULL)", name="finished_has_time"
    ),
    # Target of the composite key that keeps a change inside its request's document.
    UniqueConstraint("document_id", "id"),
    Index(None, "document_id", "created_at"),
)

# Every proposed change, whoever made it: AI, LanguageTool or the user.
# Its id is the {changeId} of the API routes.
ai_suggestions = Table(
    "ai_suggestions",
    metadata,
    _id(),
    # Repeats the request's document so the keys below can compare it with the version's.
    Column("document_id", BigInteger, nullable=False),
    Column("edit_request_id", BigInteger, nullable=False, index=True),
    Column("source", Text, nullable=False),
    Column("operation", JSONB, nullable=False),
    Column("original_text", Text),
    Column("original_hash", Text),
    Column("proposed_text", Text),
    Column("rationale", Text),
    Column("status", Text, nullable=False, server_default="proposed"),
    Column("applied_version_id", BigInteger, index=True),
    _created_at(),
    ForeignKeyConstraint(["document_id", "edit_request_id"], ["edit_requests.document_id", "edit_requests.id"]),
    ForeignKeyConstraint(
        ["document_id", "applied_version_id"], ["document_versions.document_id", "document_versions.id"]
    ),
    _one_of("source", SUGGESTION_SOURCES),
    _one_of("status", SUGGESTION_STATUSES),
    CheckConstraint("(status = 'applied') = (applied_version_id IS NOT NULL)", name="applied_has_version"),
)

review_decisions = Table(
    "review_decisions",
    metadata,
    _id(),
    Column("suggestion_id", ForeignKey("ai_suggestions.id"), nullable=False, unique=True),
    Column("reviewer_id", ForeignKey("users.id"), nullable=False),
    Column("decision", Text, nullable=False),
    Column("comment", Text),
    _created_at(),
    _one_of("decision", DECISIONS),
)

tool_calls = Table(
    "tool_calls",
    metadata,
    _id(),
    Column("edit_request_id", ForeignKey("edit_requests.id"), index=True),
    Column("tool", Text, nullable=False),
    Column("operation", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("attempts", Integer, nullable=False),
    Column("duration_ms", Integer, nullable=False),
    # Sanitized: sizes, codes and model name. Never document text or secrets.
    Column("summary", JSONB, nullable=False),
    _created_at(),
    _one_of("status", TOOL_CALL_STATUSES),
)

audit_events = Table(
    "audit_events",
    metadata,
    _id(),
    # Null when nobody is authenticated, for example a login with an unknown email.
    Column("actor_id", ForeignKey("users.id")),
    Column("action", Text, nullable=False),
    Column("document_id", ForeignKey("documents.id")),
    Column("detail", JSONB, nullable=False),
    _created_at(),
    Index(None, "document_id", "created_at"),
)
