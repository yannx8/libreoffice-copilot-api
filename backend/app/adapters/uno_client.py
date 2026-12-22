"""Runs one LibreOffice job in a separate, limited process. The API process itself never loads a document."""

import json
import os
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

from ..settings import REPO_ROOT, get_settings
from .provider import ProviderError

WORKER = REPO_ROOT / "backend" / "uno_worker" / "worker.py"
# `uno` is installed with LibreOffice for the system Python, not in the virtual environment.
SYSTEM_PYTHON = "/usr/bin/python3"
# LibreOffice is heavy: two at a time is enough for a demo and keeps the computer usable.
_slots = threading.BoundedSemaphore(2)


class OfficeRefused(Exception):
    """The worker understood the job but cannot do it safely, for example because the text has changed."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def run(action: str, source: Path, **job: object) -> dict:
    timeout = get_settings().office_timeout_seconds
    payload = json.dumps({"action": action, "source": str(source), **job}, default=str)
    with _slots, tempfile.TemporaryDirectory(prefix="copilot-job-", ignore_cleanup_errors=True) as scratch:
        process = subprocess.Popen(
            ["prlimit", f"--cpu={timeout}", "--fsize=209715200", "--", SYSTEM_PYTHON, "-B", str(WORKER)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
            # No inherited environment: the worker gets no secret and writes only to its own scratch folder.
            env={"PATH": "/usr/bin:/bin", "HOME": scratch, "TMPDIR": scratch, "LANG": "C.UTF-8"},
        )
        try:
            output, _ = process.communicate(payload, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise ProviderError("timeout", "OFFICE_TIMEOUT", "LibreOffice took too long and was stopped") from None
        finally:
            # Stops soffice.bin too if the worker died or ran out of time.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()
    try:
        result = json.loads(output.splitlines()[-1])
    except (IndexError, ValueError):
        raise ProviderError("error", "OFFICE_FAILED", "LibreOffice could not process this document") from None
    if not result.pop("ok"):
        raise OfficeRefused(result["code"], result["message"])
    return result
