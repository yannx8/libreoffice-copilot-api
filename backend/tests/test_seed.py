from types import SimpleNamespace

from pydantic import SecretStr
from sqlalchemy import func, select

from app import seed
from app.tables import audit_events, users

LOGIN = "/api/v1/auth/login"


def test_running_the_seed_again_resets_the_demo_passwords_only(client, conn, monkeypatch, make_user, login):
    other = make_user("editor", "someone@example.org")

    def run_seed(password):
        monkeypatch.setattr(seed, "get_settings", lambda: SimpleNamespace(demo_password=SecretStr(password)))
        seed.main()

    def status(password):
        return client.post(LOGIN, json={"email": "editor@example.com", "password": password}).status_code

    run_seed("first-password")
    assert status("first-password") == 200
    run_seed("second-password")
    assert status("second-password") == 200
    assert status("first-password") == 401
    login(other)  # an account the seed did not create keeps its password
    assert conn.execute(select(func.count()).select_from(users)).scalar_one() == 5
    resets = select(func.count()).where(audit_events.c.action == "user.password_reset")
    assert conn.execute(resets).scalar_one() == 4
