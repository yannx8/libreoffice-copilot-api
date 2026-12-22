# Starting the services

The API needs PostgreSQL, LanguageTool and LM Studio. `docker compose up -d --wait` starts the first two.

## Every day

After the first installation, start everything from the project root in this order:

```bash
docker start copilot-db copilot-languagetool    # with Compose: docker compose up -d --wait
lms server start --port 11498                   # same port as AI_URL in .env
```

Then the API and the website, each in its own terminal:

```bash
cd backend && .venv/bin/uvicorn app.main:app --reload --no-access-log
```

```bash
cd frontend && npm run dev
```

To stop, press `Ctrl+C` in both terminals, then:

```bash
docker stop copilot-db copilot-languagetool     # with Compose: docker compose stop
lms server stop
```

The documents and accounts are kept.

## Without Docker Compose

Use this only while `docker compose version` fails. The containers use the same images, ports and settings as `compose.yaml`.

From the project root, create them once:

```bash
set -a; . ./.env; set +a
docker run -d --name copilot-db -e POSTGRES_DB -e POSTGRES_USER -e POSTGRES_PASSWORD \
  -p 127.0.0.1:5433:5432 -v copilot_db_data:/var/lib/postgresql/data postgres:17-alpine
docker run -d --name copilot-languagetool -e Java_Xms=256m -e Java_Xmx=768m --memory 1500m \
  -p 127.0.0.1:8081:8010 erikvl87/languagetool:6.8
```

If `docker run` cannot download an image because of a credential helper error, download it with an empty Docker configuration first:

```bash
DOCKER_CONFIG=/tmp/docker-empty docker pull erikvl87/languagetool:6.8
```

### Moving to Compose

Install the plugin with `sudo apt install docker-compose-plugin`. Then stop the old containers, because they use the same ports:

```bash
docker stop copilot-db copilot-languagetool
docker compose up -d --wait
```

Compose creates a new, empty volume. Run the migrations and `python -m app.seed` again.

## LM Studio

1. Download `google/gemma-4-e4b` in LM Studio if it is not there yet.
2. Open the Developer tab and start the server, or run `lms server start --port 11498`.
3. Copy the port into `AI_URL` in `.env`, then restart the API.

The first request after a break is slower, because LM Studio unloads a model that has been idle for an hour.

## Checking that everything runs

```bash
curl http://127.0.0.1:8000/api/v1/health
```

`database`, `ai` and `languagetool` should all be `up`. When the AI or LanguageTool is down, documents stay readable and manual edits still work.

## Viewing the database in DBeaver

The database container must be running. Create a PostgreSQL connection with these values:

| Field | Value |
|---|---|
| Host | `127.0.0.1` |
| Port | `5433`. DBeaver suggests 5432, which is wrong for this project |
| Database | `copilot` |
| Username | `copilot` |
| Password | the value of `POSTGRES_PASSWORD` in `.env` |

The tables are under `copilot` > Schemas > `public` > Tables. Right-click one and choose View Data.

Use DBeaver to look, and make changes through the website. A row edited by hand skips the approval rules and the audit log.
