import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.main import app
from app.routers import health
from app.services import user_service

LOGIN = "/api/v1/auth/login"


def assert_error(response, status: int, code: str) -> None:
    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == code
    assert set(error) == {"code", "message", "requestId"}
    assert response.headers["X-Request-ID"] == error["requestId"]


def test_health(client, monkeypatch, providers):
    providers["handler"] = lambda request: httpx.Response(200, json=[])
    healthy = client.get("/api/v1/health")
    assert healthy.status_code == 200 and healthy.json()["status"] == "ok"

    # Without the providers, manual editing still works: degraded, not down.
    providers["handler"] = None
    degraded = client.get("/api/v1/health")
    assert degraded.status_code == 200
    assert degraded.json()["checks"] == {"database": "up", "ai": "down", "languagetool": "down"}

    # Port 1 is closed: a real connection failure, not a simulated one.
    monkeypatch.setattr(health, "engine", create_engine("postgresql+psycopg://x:x@127.0.0.1:1/x"))
    down = client.get("/api/v1/health")
    assert down.status_code == 503 and down.json()["checks"]["database"] == "down"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"email": "not-an-email", "password": "hunter2-secret"},
        {"email": "a@example.com", "password": ""},
        {"email": "a@example.com", "password": "hunter2-secret" * 20},
        {"email": "a@example.com", "password": "hunter2-secret", "role": "admin"},
    ],
)
def test_invalid_input_is_rejected_without_echoing_it(client, body):
    response = client.post(LOGIN, json=body)
    assert_error(response, 422, "INVALID_INPUT")
    assert "hunter2" not in response.text


@pytest.mark.parametrize("path, extra", [(LOGIN, ""), ("/api/v1/users", ', "role": "reader"')])
def test_text_that_is_not_valid_unicode_is_rejected(client, make_user, login, path, extra):
    # Sent as raw JSON: "\\ud800" is half of a character pair, which cannot be encoded or hashed.
    body = '{"email": "a@example.com", "password": "\\ud800-long-enough"' + extra + "}"
    headers = {"Content-Type": "application/json", **login(make_user("admin"))}
    assert_error(client.post(path, content=body, headers=headers), 422, "INVALID_INPUT")


def test_framework_errors_use_the_same_format(client):
    assert_error(client.get("/api/v1/nothing-here"), 404, "NOT_FOUND")
    assert_error(client.get(LOGIN), 405, "METHOD_NOT_ALLOWED")


def test_unexpected_error_hides_details_and_keeps_cors(monkeypatch, caplog):
    # A database error message can quote the whole row, so messages stay out of the log too.
    detail = "row contains a@example.com"

    def explode(*args):
        raise RuntimeError(detail)

    monkeypatch.setattr(user_service, "authenticate", explode)
    response = TestClient(app).post(
        LOGIN,
        json={"email": "a@example.com", "password": "whatever"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert_error(response, 500, "INTERNAL_ERROR")
    assert detail not in response.text and detail not in caplog.text
    assert "RuntimeError" in caplog.text and "explode" in caplog.text
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_request_log_is_json_without_secrets(client, caplog):
    with caplog.at_level(logging.INFO, logger="copilot.requests"):
        client.post(
            f"{LOGIN}?token=query-secret",
            json={"email": "a@example.com", "password": "body-secret"},
            headers={"Authorization": "Bearer header-secret"},
        )
    line = json.loads([r.getMessage() for r in caplog.records if r.name == "copilot.requests"][-1])
    assert (line["method"], line["path"], line["status"]) == ("POST", LOGIN, 401)
    ours = " ".join(r.getMessage() for r in caplog.records if r.name.startswith("copilot"))
    assert "secret" not in ours and "a@example.com" not in ours


def test_openapi_documents_our_error_format():
    schema = app.openapi()
    assert schema["openapi"].startswith("3.")
    assert "HTTPValidationError" not in schema["components"]["schemas"]
    responses = schema["paths"]["/api/v1/users"]["post"]["responses"]
    assert {"201", "401", "403", "409", "422"} <= set(responses)
