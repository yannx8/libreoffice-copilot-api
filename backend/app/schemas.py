from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel

Role = Literal["admin", "editor", "reviewer", "reader"]
LowercaseEmail = Annotated[EmailStr, AfterValidator(str.lower)]


def _valid_unicode(value: SecretStr) -> SecretStr:
    """JSON can carry half of a surrogate pair, which cannot be encoded and would crash the hasher."""
    try:
        value.get_secret_value().encode()
    except UnicodeEncodeError:
        raise ValueError("Contains invalid characters") from None
    return value


Password = Annotated[SecretStr, AfterValidator(_valid_unicode)]


class ApiModel(BaseModel):
    """camelCase in JSON, snake_case in Python."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class RequestModel(ApiModel):
    """Request bodies reject unknown fields instead of ignoring them."""

    model_config = ConfigDict(extra="forbid")


class ErrorBody(ApiModel):
    code: str = Field(examples=["UNAUTHENTICATED"])
    message: str = Field(examples=["Authentication required"])
    request_id: str = Field(examples=["5f0c8a52e0b34d0f9a3c1d2e4b5a6978"])


class ErrorResponse(ApiModel):
    error: ErrorBody


class LoginRequest(RequestModel):
    email: LowercaseEmail = Field(examples=["editor@example.com"])
    password: Password = Field(min_length=1, max_length=128)


class UserCreate(RequestModel):
    email: LowercaseEmail = Field(examples=["new.reviewer@example.com"])
    password: Password = Field(min_length=10, max_length=128)
    role: Role


class UserOut(ApiModel):
    id: int
    email: str
    role: Role
    created_at: datetime


class LoginResponse(ApiModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Seconds until the token expires", examples=[3600])
    user: UserOut


class UserPage(ApiModel):
    items: list[UserOut]
    total: int
    limit: int
    offset: int


class HealthResponse(ApiModel):
    status: Literal["ok", "degraded"]
    checks: dict[str, Literal["up", "down"]]
    ai_provider: str = Field(description="Local AI in use", examples=["lmstudio"])
    ai_model: str


Style = Literal["body", "title", "heading1", "heading2", "heading3", "quotation"]
BlockIndex = Annotated[int, Field(ge=0, le=5000)]
# One paragraph: a line break here would silently become several paragraphs in the document.
ParagraphText = Annotated[str, Field(max_length=5000, pattern=r"^[^\r\n\x00-\x08\x0b\x0c\x0e-\x1f]*$")]
Cell = Annotated[str, Field(max_length=500, pattern=r"^[^\r\n\x00-\x08\x0b\x0c\x0e-\x1f]*$")]


class StyledParagraph(RequestModel):
    style: Style = "body"
    text: ParagraphText = Field(min_length=1)


class ReplaceText(RequestModel):
    """Replace the text of one paragraph or text cell."""

    type: Literal["replace_text"]
    block_index: BlockIndex
    text: ParagraphText


class FindReplace(RequestModel):
    """Replace every exact occurrence in the document."""

    type: Literal["find_replace"]
    find: ParagraphText = Field(min_length=1, max_length=200)
    replace: ParagraphText = Field(max_length=500)


class InsertParagraphs(RequestModel):
    """Add paragraphs or headings after a paragraph. Writer documents only."""

    type: Literal["insert_paragraphs"]
    block_index: BlockIndex
    paragraphs: list[StyledParagraph] = Field(min_length=1, max_length=40)


class InsertTable(RequestModel):
    """Add a table after a paragraph. The first row is the header. Writer documents only."""

    type: Literal["insert_table"]
    block_index: BlockIndex
    rows: list[Annotated[list[Cell], Field(min_length=1, max_length=8)]] = Field(min_length=1, max_length=50)

    @field_validator("rows")
    @classmethod
    def same_width(cls, rows: list[list[str]]) -> list[list[str]]:
        if len({len(row) for row in rows}) != 1:
            raise ValueError("Every row must have the same number of cells")
        return rows


class ApplyStyle(RequestModel):
    """Change the style of a paragraph. Writer documents only."""

    type: Literal["apply_style"]
    block_index: BlockIndex
    style: Style


class InsertPageNumbers(RequestModel):
    """Number the pages in the footer. Writer documents only."""

    type: Literal["insert_page_numbers"]


# The complete list of what can be done to a document. There is no command, macro or file path.
Operation = Annotated[
    ReplaceText | FindReplace | InsertParagraphs | InsertTable | ApplyStyle | InsertPageNumbers,
    Field(discriminator="type"),
]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00-\x1f]*$")]
DocumentFormat = Literal["odt", "docx", "ods", "odp"]


class AppliedChange(ApiModel):
    id: int
    source: str
    operation_type: str


class VersionOut(ApiModel):
    id: int
    number: int
    has_pdf: bool
    created_by: str
    created_at: datetime
    restored_from: int | None = Field(description="Number of the version this one was restored from")
    applied_change: AppliedChange | None


class DocumentOut(ApiModel):
    id: int
    title: str
    format: DocumentFormat
    access: Literal["owner", "reviewer", "reader"] = Field(description="What the current user is on this document")
    owner: str
    latest_version: int
    created_at: datetime


class DocumentPage(ApiModel):
    items: list[DocumentOut]
    total: int
    limit: int
    offset: int


class Block(ApiModel):
    index: int
    location: str = Field(examples=["Paragraph 4"])
    kind: Literal["paragraph", "cell", "value"] = Field(description="A value is a number or formula: read-only")
    style: str | None
    text: str


class ContentOut(ApiModel):
    version_number: int
    blocks: list[Block]


class TemplateOut(ApiModel):
    id: int
    name: str
    format: DocumentFormat
    allowed_fields: list[str]


class FromTemplate(RequestModel):
    template_id: int = Field(ge=1, le=2**62)
    title: Title
    fields: dict[str, Annotated[str, Field(min_length=1, max_length=2000)]] = Field(
        examples=[{"meeting_title": "Weekly meeting", "date": "5 January 2027"}]
    )


class MemberIn(RequestModel):
    email: LowercaseEmail = Field(examples=["reviewer@example.com"])
    access: Literal["reviewer", "reader"]


class MemberOut(ApiModel):
    user_id: int
    email: str
    access: Literal["reviewer", "reader"]


Task = Literal["improve", "summarize", "translate", "agenda", "letter", "sections"]
BlockIndexes = Annotated[list[BlockIndex], Field(min_length=1, max_length=20)]
VersionNumber = Annotated[int, Field(ge=1, le=2**31 - 1, description="Version the user is looking at")]


# TODO: P2 add request examples to SuggestRequest, ManualChange and DecisionIn. Done when /docs shows a body that works.
class SuggestRequest(RequestModel):
    version_number: VersionNumber
    task: Task
    block_indexes: BlockIndexes = Field(description="Selected paragraphs. New text goes after the last one.")
    instruction: str = Field(default="", max_length=1000)
    target_language: Literal["English", "French", "Spanish", "German"] | None = None

    @model_validator(mode="after")
    def complete(self) -> "SuggestRequest":
        if self.task == "translate" and self.target_language is None:
            raise ValueError("targetLanguage is required to translate")
        if self.task in ("agenda", "letter") and not self.instruction.strip():
            raise ValueError("instruction is required to write an agenda or a letter")
        return self


class ProofreadRequest(RequestModel):
    version_number: VersionNumber
    block_indexes: BlockIndexes
    language: Literal["en-US", "en-GB", "fr"] = "en-US"


class ManualChange(RequestModel):
    version_number: VersionNumber
    operation: Operation


class DecisionIn(RequestModel):
    decision: Literal["approved", "rejected"]
    comment: str | None = Field(default=None, max_length=1000)
    replacement: str | None = Field(default=None, max_length=5000, description="Another of the listed suggestions")


class DecisionOut(ApiModel):
    decision: Literal["approved", "rejected"]
    reviewer: str
    comment: str | None
    created_at: datetime


class ChangeOut(ApiModel):
    id: int
    edit_request_id: int
    source: Literal["ai", "languagetool", "manual"]
    status: Literal["proposed", "approved", "rejected", "applied", "stale"]
    operation: dict = Field(description="What LibreOffice will do, from the fixed list of operations")
    original_text: str | None
    proposed_text: str | None
    rationale: str | None
    decision: DecisionOut | None
    created_at: datetime


class ChangePage(ApiModel):
    items: list[ChangeOut]
    total: int
    limit: int
    offset: int


class EditRequestOut(ApiModel):
    id: int
    kind: Literal["ai", "proofread", "manual"]
    status: Literal["pending", "running", "completed", "failed", "refused"]
    error_code: str | None
    created_at: datetime
    completed_at: datetime | None
    changes: list[ChangeOut]


class ProofreadMatch(ApiModel):
    block_index: int
    offset: int = Field(description="Position of the faulty text in its paragraph, in characters")
    length: int
    text: str
    message: str
    rule_id: str
    suggestions: list[str]
    change_id: int | None = Field(description="Null when LanguageTool offers no replacement")


class ProofreadOut(ApiModel):
    edit_request_id: int
    matches: list[ProofreadMatch]


class ApplyOut(ApiModel):
    change: ChangeOut
    version: VersionOut


class AuditEventOut(ApiModel):
    id: int
    action: str = Field(examples=["change.applied"])
    actor: str | None
    detail: dict
    created_at: datetime
