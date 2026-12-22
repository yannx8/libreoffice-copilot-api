from sqlalchemy import update
from sqlalchemy.engine import Connection, RowMapping

from ..adapters import languagetool
from ..adapters.provider import ProviderError
from ..tables import ai_suggestions
from . import audit_service, change_service, document_service, file_store
from .tool_log import tool_call


def proofread(
    conn: Connection, user: RowMapping, document: RowMapping, version_number: int, indexes: list[int], language: str
) -> dict:
    """Each correction becomes its own proposal, accepted or rejected on its own."""
    document_id = document["id"]
    version = document_service.require_current(conn, document_id, version_number)
    blocks = change_service.selected_blocks(file_store.load_blocks(version["file_key"]), indexes)
    request_id = change_service.open_request(
        conn, user, document_id, version["id"], "proofread",
        {"blockIndexes": [block["index"] for block in blocks], "language": language},
    )
    conn.commit()
    found = []
    try:
        with tool_call(conn, "languagetool", "check", request_id, language=language) as call:
            for block in blocks:
                if block["text"].strip():
                    matches, attempts = languagetool.check(block["text"], language)
                    call["attempts"] = max(call["attempts"], attempts)
                    found += [(block, match) for match in matches]
            call["summary"]["matches"] = len(found)
    except ProviderError as error:
        # An outage must never look like "no errors found".
        change_service.close_request(conn, request_id, "failed", error.code)
        conn.commit()
        raise

    # A new check of the same paragraphs replaces the corrections nobody has decided on.
    conn.execute(
        update(ai_suggestions)
        .where(
            ai_suggestions.c.document_id == document_id,
            ai_suggestions.c.source == "languagetool",
            ai_suggestions.c.status == "proposed",
            ai_suggestions.c.original_hash.in_([change_service.text_hash(block["text"]) for block in blocks]),
        )
        .values(status="stale")
    )
    results = []
    for block, match in found:
        wrong, change_id = block["text"][match.start : match.end], None
        if match.suggestions:
            operation = change_service.replace_operation(block, match.suggestions[0], match.start, match.end)
            operation["alternatives"] = match.suggestions
            change_id = change_service.add_change(
                conn, document_id, request_id, "languagetool", operation, wrong, match.suggestions[0], match.message
            )
        results.append(
            {
                "block_index": block["index"], "offset": match.start, "length": match.end - match.start,
                "text": wrong, "message": match.message, "rule_id": match.rule_id,
                "suggestions": match.suggestions, "change_id": change_id,
            }
        )
    change_service.close_request(conn, request_id, "completed")
    audit_service.record(
        conn, "proofread.completed", actor_id=user["id"], document_id=document_id, matches=len(results)
    )
    conn.commit()
    return {"edit_request_id": request_id, "matches": results}
