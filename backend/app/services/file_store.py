"""Document files: checks on what comes in, and storage under names chosen by the server."""

import hashlib
import io
import json
import posixpath
import uuid
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from ..adapters import uno_client
from ..errors import ApiProblem
from ..settings import get_settings

ODF_TYPES = {
    "odt": b"application/vnd.oasis.opendocument.text",
    "ods": b"application/vnd.oasis.opendocument.spreadsheet",
    "odp": b"application/vnd.oasis.opendocument.presentation",
}
DOCX_TYPE = b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
MAX_UNZIPPED_BYTES = 100 * 1024 * 1024
MAX_ENTRIES = 2000
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"


def _invalid(code: str, message: str) -> ApiProblem:
    return ApiProblem(422, code, message)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _check_odf(archive: zipfile.ZipFile, names: list[str]) -> None:
    if any(name.startswith(("Basic/", "Scripts/")) for name in names):
        raise _invalid("MACROS_NOT_ALLOWED", "Documents that contain macros are refused")
    if "META-INF/manifest.xml" in names and b"encryption-data" in archive.read("META-INF/manifest.xml"):
        raise _invalid("ENCRYPTED_DOCUMENT", "Remove the password from this document first")
    for part in ("content.xml", "styles.xml"):
        if part not in names:
            continue
        for element in ElementTree.fromstring(archive.read(part)).iter():
            tag = _local(element.tag)
            if tag.startswith("dde-"):
                raise _invalid("EXTERNAL_LINKS", "Documents that load outside content are refused")
            href = element.get(XLINK_HREF)
            # A hyperlink is only text until someone clicks it. Anything else would be loaded with the document.
            if href and tag != "a" and not href.startswith("#"):
                inside = posixpath.normpath(href)
                if not any(name == inside or name.startswith(f"{inside}/") for name in names):
                    raise _invalid("EXTERNAL_LINKS", "Documents that load outside content are refused")
            for name, value in element.attrib.items():
                if _local(name) == "formula" and any(
                    word in value.lower() for word in ("file:", "http:", "https:", "webservice(", "dde(")
                ):
                    raise _invalid("EXTERNAL_LINKS", "Formulas that load outside content are refused")


def _check_docx(archive: zipfile.ZipFile, names: list[str]) -> None:
    if any(name.lower().endswith(("vbaproject.bin", "vbadata.xml")) for name in names):
        raise _invalid("MACROS_NOT_ALLOWED", "Documents that contain macros are refused")
    for part in names:
        if not part.endswith(".rels"):
            continue
        for link in ElementTree.fromstring(archive.read(part)):
            if link.get("TargetMode") == "External" and not link.get("Type", "").endswith("/hyperlink"):
                raise _invalid("EXTERNAL_LINKS", "Documents that load outside content are refused")


def check_upload(filename: str, data: bytes) -> str:
    """Return the format, or refuse the file. The name only gives the extension: the content must agree."""
    extension = Path(filename).suffix.lower().lstrip(".")
    if extension not in (*ODF_TYPES, "docx"):
        raise ApiProblem(415, "UNSUPPORTED_TYPE", "Use an ODT, DOCX, ODS or ODP file")
    if len(data) > get_settings().max_upload_bytes:
        raise ApiProblem(413, "FILE_TOO_LARGE", "The file is too large")
    mismatch = ApiProblem(415, "UNSUPPORTED_TYPE", f"This file is not a valid {extension.upper()} document")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES or sum(entry.file_size for entry in entries) > MAX_UNZIPPED_BYTES:
                raise ApiProblem(413, "FILE_TOO_LARGE", "The file is too large once unzipped")
            names = [entry.filename for entry in entries]
            if extension == "docx":
                if DOCX_TYPE not in archive.read("[Content_Types].xml"):
                    raise mismatch
                _check_docx(archive, names)
            else:
                if archive.read("mimetype").strip() != ODF_TYPES[extension]:
                    raise mismatch
                _check_odf(archive, names)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, RuntimeError, NotImplementedError, EOFError, ValueError):
        raise mismatch from None
    return extension


def path_of(key: str) -> Path:
    """Keys come from the database, never from a request. The name check is a second barrier."""
    if Path(key).name != key:
        raise ValueError("Unsafe file key")
    return get_settings().workspace_dir / key


def new_key(extension: str) -> str:
    get_settings().workspace_dir.mkdir(mode=0o700, exist_ok=True)
    return f"{uuid.uuid4().hex}.{extension}"


def sha256(key: str) -> str:
    return hashlib.sha256(path_of(key).read_bytes()).hexdigest()


def save_blocks(key: str, blocks: list[dict]) -> None:
    """Keep the extracted text beside its file, so showing a document does not start LibreOffice."""
    path_of(f"{key}.json").write_text(json.dumps(blocks))


def load_blocks(key: str) -> list[dict]:
    try:
        return json.loads(path_of(f"{key}.json").read_text())
    except FileNotFoundError:
        blocks = uno_client.run("read", path_of(key))["blocks"]
        save_blocks(key, blocks)
        return blocks


def discard(key: str) -> None:
    """Remove a file whose version was never committed."""
    path_of(key).unlink(missing_ok=True)
    path_of(f"{key}.json").unlink(missing_ok=True)
