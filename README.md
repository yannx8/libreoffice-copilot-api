# LibreOffice AI Copilot API

A REST API that edits office documents with AI help. The AI proposes a change, a person approves it, and LibreOffice applies it. Course project 11, API Design and Integration, IUC BTECH CSE3.

Phases 0 and 1 are built: database, login, roles, errors and health. Document features come next. See [docs/progress.md](docs/progress.md).

## Requirements

- Linux, Python 3.13 or newer
- Docker with the Compose plugin

## Quickstart

```bash
cp .env.example .env        # then fill in JWT_SECRET and DEMO_PASSWORD
docker compose up -d --wait
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/alembic upgrade head
.venv/bin/python -m app.seed
.venv/bin/uvicorn app.main:app --reload --no-access-log
```

Open <http://127.0.0.1:8000/docs>. The demo users are `admin@example.com`, `editor@example.com`, `reviewer@example.com` and `reader@example.com`. They share the `DEMO_PASSWORD` from your `.env`.

Keep `--no-access-log`. Uvicorn's own log prints query strings; the API writes a safer JSON line for each request.

If `docker compose` is not available, see [docs/guides/setup.md](docs/guides/setup.md).

## Commands (from `backend/`)

| Task | Command |
|---|---|
| Run the tests | `.venv/bin/python -m pytest` |
| Apply migrations | `.venv/bin/alembic upgrade head` |
| Create a migration after editing `tables.py` | `.venv/bin/alembic revision --autogenerate -m "describe it"` |
| Create the demo users | `.venv/bin/python -m app.seed` |

The tests need PostgreSQL running. They drop and recreate their own `copilot_test` database and never touch `copilot`.

More documentation: [docs/README.md](docs/README.md).
