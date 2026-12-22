"""The only code that touches office files. Runs as a short-lived process with the system Python, which has `uno`.

Reads one JSON job on stdin and prints one JSON result on stdout. It starts its own LibreOffice in a
throwaway profile, with macros and external links disabled, and always kills it before leaving.
A job names one action from ACTIONS. There is no action for a command, a macro or a free path.
"""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import uno
from com.sun.star.beans import PropertyValue
from com.sun.star.connection import NoConnectException

sys.path.insert(0, str(Path(__file__).parent))
from operations import OPERATIONS, OperationError, list_blocks, public  # noqa: E402

STORE_FILTERS = {
    "odt": "writer8",
    "docx": "MS Word 2007 XML",
    "ods": "calc8",
    "odp": "impress8",
}
PDF_FILTERS = {
    "odt": "writer_pdf_Export",
    "docx": "writer_pdf_Export",
    "ods": "calc_pdf_Export",
    "odp": "impress_pdf_Export",
}
# Locking is off because a job that is killed on timeout would leave a lock file, and LibreOffice
# would then refuse to open that document again. The API never gives one file to two jobs that write.
PROFILE_SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableActiveContent" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Misc"><prop oor:name="UseLocking" oor:op="fuse"><value>false</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Misc"><prop oor:name="UseDocumentOOoLockFile" oor:op="fuse"><value>false</value></prop></item>
</oor:items>
"""


def _prop(name, value):
    return PropertyValue(Name=name, Value=value)


class Office:
    """A private LibreOffice process. The caller of this worker enforces the overall time limit."""

    def __enter__(self):
        self._profile = tempfile.TemporaryDirectory(prefix="copilot-lo-", ignore_cleanup_errors=True)
        user = Path(self._profile.name) / "user"
        user.mkdir()
        (user / "registrymodifications.xcu").write_text(PROFILE_SETTINGS)
        pipe = f"copilot_{uuid.uuid4().hex}"
        self._process = subprocess.Popen(
            [
                "soffice", "--headless", "--norestore", "--nologo", "--nodefault",
                f"-env:UserInstallation=file://{self._profile.name}",
                f"--accept=pipe,name={pipe};urp;",
            ],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        local = uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
        deadline = time.monotonic() + 30
        while True:
            try:
                context = resolver.resolve(f"uno:pipe,name={pipe};urp;StarOffice.ComponentContext")
                break
            except NoConnectException:
                if time.monotonic() > deadline or self._process.poll() is not None:
                    self.__exit__()
                    raise RuntimeError("LibreOffice did not start") from None
                time.sleep(0.1)
        self._desktop = context.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", context)
        return self

    def __exit__(self, *_):
        # soffice is a launcher: killing only it would leave soffice.bin holding the files.
        # This worker leads its own process group, so stop every other member of the group.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        os.killpg(os.getpgid(0), signal.SIGTERM)
        try:
            self._process.wait(5)
        except subprocess.TimeoutExpired:
            self._process.kill()
        self._profile.cleanup()

    def open(self, path):
        document = self._desktop.loadComponentFromURL(
            uno.systemPathToFileUrl(path), "_blank", 0,
            (
                _prop("Hidden", True),
                _prop("MacroExecutionMode", 0),  # NEVER_EXECUTE
                _prop("UpdateDocMode", 0),  # NO_UPDATE: never fetch linked files or addresses
            ),
        )
        if document is None:
            raise OperationError("UNREADABLE_DOCUMENT", "LibreOffice cannot open this file")
        return document


def _save(document, path, format_name):
    document.storeToURL(uno.systemPathToFileUrl(path), (_prop("FilterName", STORE_FILTERS[format_name]),))


def read(office, job):
    document = office.open(job["source"])
    return {"blocks": public(list_blocks(document))}


def edit(office, job):
    """Apply operations to a copy. The source file is never written."""
    document = office.open(job["source"])
    touched = []
    for operation in job["operations"]:
        touched.append(OPERATIONS[operation["type"]](document, operation))
    _save(document, job["target"], job["format"])
    document.close(True)
    # Read back what was really saved, so the stored text is the text of the file.
    return {"touched": touched, **read(office, {"source": job["target"]})}


def export_pdf(office, job):
    document = office.open(job["source"])
    document.storeToURL(
        uno.systemPathToFileUrl(job["target"]), (_prop("FilterName", PDF_FILTERS[job["format"]]),)
    )
    return {}


ACTIONS = {"read": read, "edit": edit, "export_pdf": export_pdf}


def main():
    job = json.load(sys.stdin)
    if os.getpgid(0) != os.getpid():
        os.setpgid(0, 0)  # Office.__exit__ stops the whole group, which must contain only this job.
    try:
        with Office() as office:
            result = {"ok": True, **ACTIONS[job["action"]](office, job)}
    except OperationError as error:
        result = {"ok": False, "code": error.code, "message": error.message}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
