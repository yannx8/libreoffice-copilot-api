import io
import zipfile

import pytest

from app.adapters import uno_client
from app.services import file_store
from app.settings import get_settings
from tests.conftest import SAMPLES


def upload(client, headers, name, data):
    return client.post("/api/v1/documents/import", headers=headers, files={"file": (name, data)})


def rebuilt(sample: str, add: dict[str, bytes] = {}, replace: tuple[str, bytes, bytes] | None = None) -> bytes:
    """A copy of a sample with extra or modified parts."""
    output = io.BytesIO()
    with zipfile.ZipFile(SAMPLES / sample) as source, zipfile.ZipFile(output, "w") as target:
        for entry in source.infolist():
            data = source.read(entry)
            if replace and entry.filename == replace[0]:
                assert replace[1] in data
                data = data.replace(replace[1], replace[2], 1)
            target.writestr(entry, data)
        for name, data in add.items():
            target.writestr(name, data)
    return output.getvalue()


@pytest.mark.parametrize("sample", ["proposal.odt", "proposal.docx", "budget.ods", "presentation.odp"])
def test_import_makes_version_1_and_keeps_the_original_bytes(bench, sample):
    work = bench(sample)
    assert work.document["format"] == sample.rsplit(".")[-1]
    assert [version["number"] for version in work.get("/versions")] == [1]
    assert any(work.texts())
    version = work.get("/versions")[0]["id"]
    assert work.get(f"/versions/{version}/file") == (SAMPLES / sample).read_bytes()


def test_unsafe_or_wrong_files_are_refused(client, make_user, login):
    headers = login(make_user("editor"))
    odt = (SAMPLES / "proposal.odt").read_bytes()
    image = b"</office:text>", b'<draw:image xlink:href="http://example.com/x.png"/></office:text>'
    cases = [
        ("notes.txt", b"hello", 415, "UNSUPPORTED_TYPE"),
        ("macro.docm", odt, 415, "UNSUPPORTED_TYPE"),
        ("fake.odt", b"not a zip", 415, "UNSUPPORTED_TYPE"),
        ("renamed.docx", odt, 415, "UNSUPPORTED_TYPE"),
        ("renamed.ods", odt, 415, "UNSUPPORTED_TYPE"),
        ("macro.odt", rebuilt("proposal.odt", {"Basic/Standard/Module1.xml": b"<x/>"}), 422, "MACROS_NOT_ALLOWED"),
        ("macro.docx", rebuilt("proposal.docx", {"word/vbaProject.bin": b"x"}), 422, "MACROS_NOT_ALLOWED"),
        ("linked.odt", rebuilt("proposal.odt", replace=("content.xml", *image)), 422, "EXTERNAL_LINKS"),
        ("bomb.odt", rebuilt("proposal.odt", {f"x{n}": b"" for n in range(2001)}), 413, "FILE_TOO_LARGE"),
    ]
    for name, data, status, code in cases:
        response = upload(client, headers, name, data)
        assert (response.status_code, response.json()["error"]["code"]) == (status, code), name
    assert client.get("/api/v1/documents", headers=headers).json()["total"] == 0


def test_a_large_upload_is_refused_before_it_is_read(client, make_user, login):
    headers = login(make_user("editor"))
    response = upload(client, headers, "big.odt", b"x" * (get_settings().max_upload_bytes + 100_000))
    assert response.status_code == 413
    chunked = client.post("/api/v1/documents/import", headers=headers, content=(part for part in [b"x"]))
    assert chunked.status_code == 411


def test_file_names_cannot_choose_a_path(client, make_user, login):
    headers = login(make_user("editor"))
    response = upload(client, headers, "../../etc/evil.odt", (SAMPLES / "proposal.odt").read_bytes())
    assert response.json()["title"] == "evil"
    with pytest.raises(ValueError):
        file_store.path_of("../outside.odt")


def test_document_from_template(client, make_user, login):
    from app.seed import seed_templates

    seed_templates()
    headers = login(make_user("editor"))
    template = next(t for t in client.get("/api/v1/templates", headers=headers).json() if t["name"] == "Meeting agenda")
    fields = {name: f"My {name}" for name in template["allowedFields"]}
    body = {"templateId": template["id"], "title": "Weekly", "fields": fields}
    created = client.post("/api/v1/documents/from-template", headers=headers, json=body)
    assert created.status_code == 201, created.text
    text = client.get(f"/api/v1/documents/{created.json()['id']}/content", headers=headers).text
    assert all(value in text for value in fields.values()) and "{{" not in text

    del body["fields"]["date"]
    assert client.post("/api/v1/documents/from-template", headers=headers, json=body).status_code == 422
    assert client.post("/api/v1/documents/from-template", headers=headers, json=body | {"templateId": 999}).status_code == 404


def test_who_can_do_what(client, bench, make_user, login):
    work = bench()
    reviewer, reader, admin = (login(make_user(role)) for role in ("reviewer", "reader", "admin"))
    stranger = login(make_user("editor", "other@example.com"))
    change = work.change(type="replace_text", blockIndex=3, text="New text")
    paths = ["", "/content", "/versions", "/changes", "/audit", "/members"]

    # Without access, a document looks like it does not exist. The administrator gets no exception.
    for headers in (reviewer, reader, admin, stranger):
        for path in paths:
            work.get(path, 404, headers=headers)
        work.decide_as = work.post(f"/changes/{change['id']}/decision", {"decision": "approved"}, 404, headers=headers)
        work.post(f"/changes/{change['id']}/apply", status=404, headers=headers)

    def share(email, access):
        return client.put(f"{work.url}/members", headers=work.headers, json={"email": email, "access": access})

    assert share("reader@example.com", "reviewer").status_code == 422  # The role is a ceiling.
    assert share("nobody@example.com", "reader").status_code == 422
    assert share("reviewer@example.com", "reviewer").status_code == 200
    assert share("reader@example.com", "reader").status_code == 200

    # A reviewer decides but does not edit.
    work.get("/content", headers=reviewer)
    work.post("/changes", {"versionNumber": 1, "operation": {"type": "insert_page_numbers"}}, 403, headers=reviewer)
    work.post(f"/changes/{change['id']}/decision", {"decision": "approved", "comment": "Good"}, headers=reviewer)
    work.post(f"/changes/{change['id']}/apply", status=403, headers=reviewer)
    work.post("/export", status=403, headers=reviewer)

    # A reader only gets versions that were exported.
    work.get("/content", 403, headers=reader)
    assert work.get("/versions", headers=reader) == []
    exported = work.post("/export", status=201)
    assert [version["number"] for version in work.get("/versions", headers=reader)] == [1]
    assert work.get(f"/versions/{exported['id']}/file?format=pdf", headers=reader).startswith(b"%PDF")
    work.get(f"/versions/{exported['id']}/file", 403, headers=reader)


def test_only_editors_create_documents(client, make_user, login):
    for role in ("admin", "reviewer", "reader"):
        response = upload(client, login(make_user(role)), "a.odt", b"x")
        assert response.status_code == 403
    assert client.get("/api/v1/documents").status_code == 401


def test_libreoffice_is_stopped_when_it_takes_too_long(bench, monkeypatch, tmp_path):
    work = bench()
    slow = tmp_path / "worker.py"
    slow.write_text("import time; time.sleep(60)")
    monkeypatch.setattr(uno_client, "WORKER", slow)
    monkeypatch.setattr(get_settings(), "office_timeout_seconds", 1)
    assert work.post("/export", status=504)["error"]["code"] == "OFFICE_TIMEOUT"
    assert work.get("/versions")[0]["hasPdf"] is False
