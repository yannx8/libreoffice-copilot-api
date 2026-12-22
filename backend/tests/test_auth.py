from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import select, update

from app import security
from app.settings import get_settings
from app.tables import audit_events, users

from .conftest import PASSWORD

LOGIN = "/api/v1/auth/login"
USERS = "/api/v1/users"


def bearer(claims: dict, key: str | None = None, algorithm: str = "HS256") -> dict[str, str]:
    key = get_settings().jwt_secret.get_secret_value() if key is None else key
    return {"Authorization": f"Bearer {jwt.encode(claims, key, algorithm=algorithm)}"}


def in_minutes(minutes: int) -> datetime:
    return datetime.now(timezone.utc) + timedelta(minutes=minutes)


def test_login_returns_a_working_token_and_never_the_hash(client, make_user, login, conn):
    admin = make_user("admin")
    response = client.post(LOGIN, json={"email": "ADMIN@Example.com", "password": PASSWORD})
    assert response.status_code == 200
    body = response.json()
    assert body["tokenType"] == "bearer"
    assert body["expiresIn"] == get_settings().jwt_ttl_minutes * 60
    claims = jwt.decode(body["accessToken"], options={"verify_signature": False})
    assert claims["exp"] - claims["iat"] == body["expiresIn"]
    assert body["user"]["id"] == admin["id"] and body["user"]["role"] == "admin"
    assert "hash" not in response.text.lower() and "argon2" not in response.text
    logins = select(audit_events.c.actor_id).where(audit_events.c.action == "auth.login_succeeded")
    assert conn.execute(logins).scalars().all() == [admin["id"]]
    listing = client.get(USERS, headers=login(admin))
    assert listing.status_code == 200
    assert set(listing.json()["items"][0]) == {"id", "email", "role", "createdAt"}


def test_wrong_password_and_unknown_email_look_the_same(client, make_user, conn):
    user = make_user("editor")
    wrong = client.post(LOGIN, json={"email": user["email"], "password": "not-the-password"})
    unknown = client.post(LOGIN, json={"email": "nobody@example.com", "password": PASSWORD})
    for response in (wrong, unknown):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]

    failures = conn.execute(
        select(audit_events.c.actor_id).where(audit_events.c.action == "auth.login_failed").order_by(audit_events.c.id)
    ).scalars().all()
    assert failures == [user["id"], None]


def test_unknown_email_still_costs_a_password_check(client, monkeypatch):
    """Otherwise a faster answer would reveal which emails exist."""
    checked = []

    class SpyHasher:
        def verify(self, stored_hash, password):
            checked.append(stored_hash)
            return True

    monkeypatch.setattr(security, "hasher", SpyHasher())
    response = client.post(LOGIN, json={"email": "nobody@example.com", "password": PASSWORD})
    assert response.status_code == 401
    assert len(checked) == 1


def test_bad_tokens_are_rejected(client, make_user):
    admin_id = str(make_user("admin")["id"])
    bad = {
        "missing": {},
        "not a token": {"Authorization": "Bearer nonsense"},
        "wrong scheme": {"Authorization": "Basic abc"},
        "expired": bearer({"sub": admin_id, "exp": in_minutes(-1)}),
        "no expiry": bearer({"sub": admin_id}),
        "wrong key": bearer({"sub": admin_id, "exp": in_minutes(5)}, key="x" * 40),
        "unsigned": bearer({"sub": admin_id, "exp": in_minutes(5)}, key="", algorithm="none"),
        "unknown user": bearer({"sub": "999999", "exp": in_minutes(5)}),
        "subject is not an id": bearer({"sub": "admin", "exp": in_minutes(5)}),
    }
    for name, headers in bad.items():
        response = client.get(USERS, headers=headers)
        assert response.status_code == 401, name
        assert response.json()["error"]["code"] == "UNAUTHENTICATED", name
        assert response.headers["WWW-Authenticate"] == "Bearer", name


@pytest.mark.parametrize("role", ["editor", "reviewer", "reader"])
def test_only_admins_manage_users(client, make_user, login, role):
    headers = login(make_user(role))
    new_user = {"email": "x@example.com", "password": PASSWORD, "role": "admin"}
    for response in (client.get(USERS, headers=headers), client.post(USERS, headers=headers, json=new_user)):
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"


def test_role_change_applies_to_tokens_already_issued(client, make_user, login, conn):
    admin = make_user("admin")
    headers = login(admin)
    conn.execute(update(users).where(users.c.id == admin["id"]).values(role="reader"))
    conn.commit()
    assert client.get(USERS, headers=headers).status_code == 403


def test_admin_creates_a_user_who_can_log_in(client, make_user, login, conn):
    admin = make_user("admin")
    headers = login(admin)
    new_user = {"email": "New.Reviewer@example.com", "password": PASSWORD, "role": "reviewer"}
    created = client.post(USERS, headers=headers, json=new_user)
    assert created.status_code == 201
    assert created.json()["email"] == "new.reviewer@example.com"
    login(created.json())

    duplicate = client.post(USERS, headers=headers, json=new_user)
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "EMAIL_TAKEN"

    event = conn.execute(select(audit_events).where(audit_events.c.actor_id == admin["id"],
                                                    audit_events.c.action == "user.created")).mappings().one()
    assert event["detail"] == {"user_id": created.json()["id"], "role": "reviewer"}


def test_users_are_paginated(client, make_user, login):
    headers = login(make_user("admin"))
    make_user("editor")
    make_user("reader")
    page = client.get(USERS, headers=headers, params={"limit": 2, "offset": 1}).json()
    assert [user["role"] for user in page["items"]] == ["editor", "reader"]
    assert (page["total"], page["limit"], page["offset"]) == (3, 2, 1)
    assert client.get(USERS, headers=headers, params={"limit": 101}).status_code == 422
