import subprocess
import threading

import pytest
from sqlalchemy import select

from app.adapters import uno_client
from app.services import file_store
from app.tables import document_versions, tool_calls


# TODO: P1 add the ODT and DOCX fidelity test the brief requires. Done when styles, tables and images survive an edit.

def test_nothing_changes_before_approval_and_only_the_target_changes_after(bench, conn):
    work = bench()
    before = work.texts()
    version = work.get("/versions")[0]["id"]
    original = work.get(f"/versions/{version}/file")

    change = work.change(type="replace_text", blockIndex=3, text="Our library needs an online catalogue. 📚 Déjà vu.")
    assert change["status"] == "proposed" and change["originalText"] == before[3]
    assert work.apply(change["id"], 409)["error"]["code"] == "NOT_APPROVED"
    assert work.texts() == before and len(work.get("/versions")) == 1

    work.decide(change["id"], comment="Clearer")
    assert work.texts() == before
    result = work.apply(change["id"])
    assert result["version"]["number"] == 2 and result["change"]["status"] == "applied"
    assert work.texts() == before[:3] + [change["proposedText"]] + before[4:]
    # The original file is untouched.
    assert work.get(f"/versions/{version}/file") == original
    assert work.apply(change["id"], 409)["error"]["code"] == "ALREADY_APPLIED"
    assert [event["action"] for event in work.get("/audit")] == [
        "change.applied", "change.approved", "change.proposed", "document.created",
    ]
    assert conn.execute(select(tool_calls.c.status)).scalars().all() == ["success", "success"]


def test_rejected_and_stale_changes_are_never_applied(bench):
    work = bench()
    rejected, first, second = (
        work.change(type="replace_text", blockIndex=3, text=text)["id"] for text in ("A", "B", "C")
    )
    work.decide(rejected, "rejected")
    assert work.apply(rejected, 409)["error"]["code"] == "CHANGE_REJECTED"
    assert work.decide(rejected, status=409)["error"]["code"] == "ALREADY_DECIDED"
    work.decide(first)
    work.decide(second)
    work.apply(first)
    assert work.apply(second, 409)["error"]["code"] == "CHANGE_STALE"
    assert work.texts()[3] == "B" and len(work.get("/versions")) == 2
    outdated = {"versionNumber": 1, "operation": {"type": "insert_page_numbers"}}
    assert work.post("/changes", outdated, 409)["error"]["code"] == "VERSION_CHANGED"


def test_applying_twice_at_once_makes_one_version(bench):
    work = bench()
    change = work.change(type="replace_text", blockIndex=3, text="Once")["id"]
    work.decide(change)
    statuses = []

    def go():
        statuses.append(work.client.post(f"{work.url}/changes/{change}/apply", headers=work.headers).status_code)

    threads = [threading.Thread(target=go) for _ in range(3)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert sorted(statuses) == [200, 409, 409]
    assert len(work.get("/versions")) == 2


@pytest.mark.parametrize("sample", ["proposal.odt", "proposal.docx"])
def test_structure_operations_then_restore_and_pdf(bench, conn, sample, tmp_path):
    work = bench(sample)
    original = work.texts()
    operations = [
        {"type": "insert_paragraphs", "blockIndex": 3, "paragraphs": [
            {"style": "heading2", "text": "Added heading"}, {"text": "Added paragraph"}]},
        {"type": "insert_table", "blockIndex": 3, "rows": [["Item", "Cost"], ["Scanner", "120"]]},
        {"type": "apply_style", "blockIndex": 2, "style": "quotation"},
        {"type": "find_replace", "find": "library", "replace": "media centre"},
        {"type": "insert_page_numbers"},
    ]
    for number, operation in enumerate(operations, start=1):
        change = work.change(version=number, **operation)
        work.decide(change["id"])
        assert work.apply(change["id"])["version"]["number"] == number + 1
    texts = work.texts()
    assert {"Added heading", "Added paragraph", "Scanner"} <= set(texts)
    assert not any("library" in text for text in texts)

    exported = work.post("/export", status=201)
    pdf = tmp_path / "out.pdf"
    pdf.write_bytes(work.get(f"/versions/{exported['id']}/file?format=pdf"))
    text = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    assert "Added heading" in text and "Scanner" in text

    first = work.get("/versions")[-1]
    restored = work.post(f"/restore/{first['id']}", status=201)
    assert (restored["number"], restored["restoredFrom"]) == (7, 1)
    assert work.texts() == original and len(work.get("/versions")) == 7


@pytest.mark.parametrize("sample", ["budget.ods", "presentation.odp"])
def test_spreadsheets_and_presentations_take_text_changes_only(bench, sample):
    work = bench(sample)
    blocks = work.get("/content")["blocks"]
    index = next(block["index"] for block in blocks if block["kind"] != "value")
    change = work.change(type="replace_text", blockIndex=index, text="Edited text")
    work.decide(change["id"])
    work.apply(change["id"])
    assert work.texts()[index] == "Edited text"
    for number, text in ((2, "📚 a 👨‍👩‍👧 b"), (3, "📚 a 👨‍👩‍👧 bee")):  # Emoji before the edited part.
        change = work.change(version=number, type="replace_text", blockIndex=index, text=text)
        work.decide(change["id"])
        work.apply(change["id"])
        assert work.texts()[index] == text
    structure = {"versionNumber": 4, "operation": {"type": "insert_page_numbers"}}
    assert work.post("/changes", structure, 422)["error"]["code"] == "NOT_SUPPORTED"
    number = next((block["index"] for block in blocks if block["kind"] == "value"), None)
    if number is not None:
        body = {"versionNumber": 4, "operation": {"type": "replace_text", "blockIndex": number, "text": "0"}}
        assert work.post("/changes", body, 422)["error"]["code"] == "INVALID_SELECTION"


def test_an_edit_that_touches_other_text_is_discarded(bench, conn, monkeypatch):
    work = bench()
    change = work.change(type="replace_text", blockIndex=3, text="Fine")["id"]
    work.decide(change)
    real = uno_client.run

    def careless(action, source, **job):
        result = real(action, source, **job)
        result["blocks"][5]["text"] += " and more"
        return result

    monkeypatch.setattr(uno_client, "run", careless)
    files = len(list(file_store.path_of("x").parent.iterdir()))
    assert work.apply(change, 502)["error"]["code"] == "UNEXPECTED_EDIT"
    assert len(work.get("/versions")) == 1
    assert len(list(file_store.path_of("x").parent.iterdir())) == files
    assert conn.execute(select(document_versions.c.number)).scalars().all() == [1]


def test_unknown_operations_are_rejected(bench):
    work = bench()
    for operation in (
        {"type": "run_macro", "name": "x"},
        {"type": "replace_text", "blockIndex": 3, "text": "x", "path": "/etc/passwd"},
        {"type": "replace_text", "blockIndex": 999, "text": "x"},
        {"type": "insert_table", "blockIndex": 3, "rows": [["a"], ["b", "c"]]},
    ):
        work.post("/changes", {"versionNumber": 1, "operation": operation}, 422)
