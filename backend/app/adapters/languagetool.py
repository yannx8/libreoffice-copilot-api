"""LanguageTool, self-hosted. The public endpoint is never used: document text stays on this computer."""

from typing import Annotated

from pydantic import BaseModel, Field, ValidationError

from ..settings import get_settings
from .provider import ProviderError, send


class _Replacement(BaseModel):
    value: str


class _Rule(BaseModel):
    id: str


class _Match(BaseModel):
    message: str
    offset: Annotated[int, Field(ge=0)]
    length: Annotated[int, Field(ge=0)]
    replacements: list[_Replacement]
    rule: _Rule


class _CheckResponse(BaseModel):
    matches: list[_Match]


class Match(BaseModel):
    """Offsets count characters the way Python does, so text[start:end] is the faulty part."""

    start: int
    end: int
    message: str
    rule_id: str
    suggestions: list[str]


def _index_from_utf16(text: str, units: int) -> int:
    """LanguageTool counts UTF-16 units: an emoji is 2 there and 1 in Python."""
    return len(text.encode("utf-16-le")[: units * 2].decode("utf-16-le", errors="ignore"))


def check(text: str, language: str) -> tuple[list[Match], int]:
    response, attempts = send(
        "POST",
        f"{get_settings().languagetool_url}/v2/check",
        name="LanguageTool",
        code_prefix="PROOFREAD",
        read_timeout=10,
        retry_server_errors=True,  # Checking changes nothing, so repeating it is safe.
        data={"text": text, "language": language},
    )
    try:
        parsed = _CheckResponse.model_validate_json(response.content)
    except ValidationError:
        raise ProviderError("error", "PROOFREAD_FAILED", "LanguageTool returned an unreadable answer", attempts) from None
    matches = [
        Match(
            start=_index_from_utf16(text, match.offset),
            end=_index_from_utf16(text, match.offset + match.length),
            message=match.message,
            rule_id=match.rule.id,
            suggestions=[replacement.value for replacement in match.replacements[:5]],
        )
        for match in parsed.matches
    ]
    return matches, attempts


def is_up() -> bool:
    try:
        send(
            "GET", f"{get_settings().languagetool_url}/v2/languages",
            name="LanguageTool", code_prefix="PROOFREAD", read_timeout=2, retries=0,
        )
    except ProviderError:
        return False
    return True
