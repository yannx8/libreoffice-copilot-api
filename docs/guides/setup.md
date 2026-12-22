# Running the database without Docker Compose

Use this only while `docker compose version` fails. The container uses the same image, port and settings as `compose.yaml`.

From the project root, create it once:

```bash
set -a; . ./.env; set +a
docker run -d --name copilot-db -e POSTGRES_DB -e POSTGRES_USER -e POSTGRES_PASSWORD \
  -p 127.0.0.1:5433:5432 -v copilot_db_data:/var/lib/postgresql/data postgres:17-alpine
```

After a reboot:

```bash
docker start copilot-db
```

## Moving to Compose

Install the plugin with `sudo apt install docker-compose-plugin`. Then stop the old container, because both use port 5433:

```bash
docker stop copilot-db
docker compose up -d --wait
```

Compose creates a new, empty volume. Run the migrations and `python -m app.seed` again.
