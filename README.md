# LibreOffice AI Copilot API

A REST API that edits office documents with AI help. The AI proposes a change, a person approves it, and LibreOffice applies it. Course project 11, API Design and Integration, IUC BTECH CSE3.

The MVP works from end to end:

- import ODT, DOCX, ODS and ODP files, or start a document from a template
- ask a local AI (LM Studio) to improve, summarize or translate text, or to draft agendas, letters and sections
- check grammar with a self-hosted LanguageTool and accept or reject each correction
- approve a proposal, then apply it; every change saves a new version
- export to PDF, restore an old version, share with a reviewer or a reader

[docs/progress.md](docs/progress.md) lists what is tested and what is left.

## How a change is made

1. The AI, LanguageTool or the user proposes a change. It is saved in the database and the document stays as it was.
2. The owner or a reviewer approves or rejects it.
3. The owner applies an approved change. LibreOffice edits a copy, the API checks that no other text moved, and the copy becomes the new version.

The server enforces these steps, so calling the API without the website does not skip them.

## Requirements

- Linux, Python 3.13 or newer, Node 22.12 or newer
- LibreOffice with its Python bridge (`python3-uno` on Debian and Ubuntu)
- Docker with the Compose plugin
- [LM Studio](https://lmstudio.ai) with the model `google/gemma-4-e4b`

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

In LM Studio, open the Developer tab, start the server and check that its port matches `AI_URL` in `.env`.

In a second terminal, start the website:

```bash
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. The API documentation is at <http://127.0.0.1:8000/docs>. The `samples/` folder has fictional files to import.

The demo users are `admin@example.com`, `editor@example.com`, `reviewer@example.com` and `reader@example.com`. They share the `DEMO_PASSWORD` from your `.env`. If you change it, run `.venv/bin/python -m app.seed` again from `backend/` to apply it.

Keep `--no-access-log`. Uvicorn's own log prints query strings; the API writes a safer JSON line for each request.

[docs/guides/setup.md](docs/guides/setup.md) covers the daily start and stop commands, running without Docker Compose, and viewing the database in DBeaver.

## Commands

From `backend/`:

| Task | Command |
|---|---|
| Run the tests | `.venv/bin/python -m pytest` |
| Apply migrations | `.venv/bin/alembic upgrade head` |
| Create a migration after editing `tables.py` | `.venv/bin/alembic revision --autogenerate -m "describe it"` |
| Create the demo users and templates, or reset the demo passwords | `.venv/bin/python -m app.seed` |

From `frontend/`: `node --test src/` runs the tests and `npm run build` builds the site.

The backend tests need PostgreSQL and LibreOffice. LM Studio and LanguageTool are simulated, so they can be off. They drop and recreate their own `copilot_test` database and never touch `copilot`.

## Project structure

| Folder | Contents |
|---|---|
| `backend/app/routers/` | The HTTP endpoints |
| `backend/app/services/` | The rules: approval, versions, permissions |
| `backend/app/adapters/` | Calls to LM Studio, LanguageTool and LibreOffice |
| `backend/uno_worker/` | The script that drives LibreOffice, in its own process |
| `backend/migrations/` | Database migrations |
| `backend/tests/` | Backend tests |
| `frontend/src/` | The React website |
| `samples/` | Fictional files to import |

## Documentation

To understand the code, read [phase 1](docs/guides/phase-1-explained.md) (login, roles, database), then [phases 2 to 6](docs/guides/phases-2-to-6-explained.md) (approval, LibreOffice, AI, LanguageTool, website). Everything else is listed in [docs/README.md](docs/README.md).
