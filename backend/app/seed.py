"""Create one fictional demo user per role and the document templates: python -m app.seed.

Running it again resets the demo passwords to DEMO_PASSWORD and changes nothing else.
"""

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert

from .db import engine
from .errors import ApiProblem
from .security import hash_password
from .services import audit_service, user_service
from .settings import get_settings
from .tables import ROLES, templates, users

TEMPLATES = {
    "Formal letter": (
        "letter.odt", ["sender_name", "sender_address", "recipient_name", "date", "subject", "message"]
    ),
    "Meeting agenda": ("agenda.odt", ["meeting_title", "date", "place", "participants", "topics"]),
    "Report": ("report.odt", ["title", "author", "date", "summary"]),
}


def seed_templates() -> None:
    rows = [
        {"name": name, "format": "odt", "file_key": file_key, "allowed_fields": fields}
        for name, (file_key, fields) in TEMPLATES.items()
    ]
    with engine.begin() as conn:
        conn.execute(insert(templates).values(rows).on_conflict_do_nothing(index_elements=["name"]))


def main() -> None:
    password = get_settings().demo_password.get_secret_value()
    if len(password) < 10:
        raise SystemExit("Set DEMO_PASSWORD in .env (at least 10 characters)")
    for role in ROLES:
        email = f"{role}@example.com"
        with engine.connect() as conn:
            try:
                user_service.create_user(conn, email=email, password=password, role=role, actor_id=None)
                print(f"created         {email}")
            except ApiProblem as problem:
                if problem.code != "EMAIL_TAKEN":
                    raise
                user_id = conn.execute(
                    update(users)
                    .where(users.c.email == email)
                    .values(password_hash=hash_password(password))
                    .returning(users.c.id)
                ).scalar_one()
                audit_service.record(conn, "user.password_reset", actor_id=None, user_id=user_id)
                conn.commit()
                print(f"password reset  {email}")
    seed_templates()
    print(f"templates: {', '.join(TEMPLATES)}")


if __name__ == "__main__":
    main()
