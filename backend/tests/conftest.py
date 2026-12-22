"""Tests run against a real PostgreSQL, in a separate "<name>_test" database that is emptied before each test."""

import os
import tempfile
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.settings import get_settings

# Must happen before app.db is imported, because it creates the engine at import time.
_dev_url = make_url(get_settings().database_url.get_secret_value())
_test_url = _dev_url.set(database=f"{_dev_url.database}_test")
os.environ["DATABASE_URL"] = _test_url.render_as_string(hide_password=False)
os.environ["WORKSPACE_DIR"] = tempfile.mkdtemp(prefix="copilot-tests-")
os.environ["AI_PROVIDER"] = "lmstudio"
os.environ["AI_URL"] = "http://127.0.0.1:11498"
os.environ["AI_API_KEY"] = ""
get_settings.cache_clear()

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.adapters import provider  # noqa: E402
from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services import user_service  # noqa: E402
from app.tables import metadata  # noqa: E402

PASSWORD = "correct-horse-battery"
SAMPLES = Path(__file__).parents[2] / "samples"


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    return Config(str(Path(__file__).parents[1] / "alembic.ini"))


@pytest.fixture(scope="session", autouse=True)
def migrated_database(alembic_config):
    assert engine.url.database.endswith("_test")
    admin = create_engine(_dev_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{_test_url.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{_test_url.database}"'))
    admin.dispose()
    command.upgrade(alembic_config, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def empty_tables(migrated_database):
    names = ", ".join(table.name for table in metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY"))


@pytest.fixture
def conn():
    with engine.connect() as connection:
        yield connection


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def make_user(conn):
    def make(role: str, email: str | None = None) -> dict:
        user = user_service.create_user(
            conn, email=email or f"{role}@example.com", password=PASSWORD, role=role, actor_id=None
        )
        return dict(user)

    return make


@pytest.fixture
def login(client):
    def do_login(user: dict) -> dict[str, str]:
        response = client.post("/api/v1/auth/login", json={"email": user["email"], "password": PASSWORD})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['accessToken']}"}

    return do_login


@pytest.fixture(autouse=True)
def providers(monkeypatch):
    """Simulated providers: a test sets the handler. Without one, every provider is down. No test uses the network."""
    state = {"handler": None, "calls": []}

    def handle(request: httpx.Request) -> httpx.Response:
        state["calls"].append(request)
        if state["handler"] is None:
            raise httpx.ConnectError("refused")
        return state["handler"](request)

    monkeypatch.setattr(provider, "transport", httpx.MockTransport(handle))
    monkeypatch.setattr(provider, "BACKOFF_SECONDS", 0)
    return state


class Workbench:
    """An editor with one imported document."""

    def __init__(self, client, headers, document):
        self.client, self.headers, self.document = client, headers, document
        self.url = f"/api/v1/documents/{document['id']}"

    def get(self, path, status=200, **options):
        return self._call("GET", path, status, **options)

    def post(self, path, body=None, status=200, **options):
        return self._call("POST", path, status, json=body, **options)

    def _call(self, method, path, status, headers=None, **options):
        response = self.client.request(method, self.url + path, headers=headers or self.headers, **options)
        assert response.status_code == status, response.text
        return response.json() if "json" in response.headers.get("content-type", "") else response.content

    def texts(self):
        return [block["text"] for block in self.get("/content")["blocks"]]

    def change(self, version=1, **operation):
        return self.post("/changes", {"versionNumber": version, "operation": operation}, 201)

    def decide(self, change_id, decision="approved", status=200, **extra):
        return self.post(f"/changes/{change_id}/decision", {"decision": decision, **extra}, status)

    def apply(self, change_id, status=200):
        return self.post(f"/changes/{change_id}/apply", status=status)


@pytest.fixture
def bench(client, make_user, login):
    def make(sample: str = "proposal.odt") -> Workbench:
        headers = login(make_user("editor"))
        response = client.post(
            "/api/v1/documents/import", headers=headers, files={"file": (sample, (SAMPLES / sample).read_bytes())}
        )
        assert response.status_code == 201, response.text
        return Workbench(client, headers, response.json())

    return make
