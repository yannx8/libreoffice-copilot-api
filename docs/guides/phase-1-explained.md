# Phase 1 explained, for the defence

## The path of one request

Example: an editor calls `GET /api/v1/users`, which only an admin may do.

1. `request_log.py` gives the request an id and starts a timer.
2. `routers/users.py` declares that the route needs `require_role("admin")`.
3. `security.py` reads the `Authorization: Bearer ...` header and checks the token's signature and expiry.
4. It loads the user from PostgreSQL. The role comes from the database, never from the token.
5. The role is `editor`, so it raises `ApiProblem(403, "FORBIDDEN", ...)`.
6. `errors.py` turns that into JSON, and `request_log.py` writes one log line.

## What each file does

| File in `backend/app/` | Job |
|---|---|
| `main.py` | Assembles the app: middleware, error handlers, routes |
| `settings.py` | Reads `.env` and refuses to start if a value is missing or the JWT secret is too short |
| `db.py` | Opens database connections |
| `tables.py` | Defines the 10 tables |
| `schemas.py` | Defines and validates the JSON that comes in and goes out |
| `security.py` | Password hashing, tokens, role checks |
| `errors.py` | One error format for every failure |
| `request_log.py` | Request id and JSON log line |
| `routers/` | HTTP only: route, status code, who may call it |
| `services/` | The work itself: login, create user, write the audit event |
| `seed.py` | Creates the four demo users and registers the three templates. Running it again resets the demo passwords to `DEMO_PASSWORD` |

## Questions you may be asked

**Why Argon2 for passwords?** It is slow and uses a lot of memory on purpose, so guessing millions of passwords from a stolen database is expensive. Each hash has its own random salt.

**What is inside the token?** The user id, the issue time and the expiry time. It is signed, not encrypted, so anyone can read it but nobody can change it without the secret.

**Why read the role from the database each time?** If an admin becomes a reader, tokens already issued lose their admin rights at once. A test proves it.

**Why the same message for a wrong password and an unknown email?** Different messages would let an attacker find out which emails have accounts. The API also checks a dummy hash for unknown emails, so both cases take about the same time.

**What is the difference between 401 and 403?** 401 means "I don't know who you are". 403 means "I know who you are, and you may not do this".

**Why Alembic?** The database structure is versioned like code. Anyone can rebuild the same database with one command, and a test checks that the migration matches `tables.py`.

**Why are failed logins saved when the request fails?** The audit event is committed before the error is raised. Otherwise the rollback would erase the trace.

**Why test on a real PostgreSQL?** Many rules live in the database, such as unique emails and foreign keys. A fake database would not enforce them the same way.

## Rules the database enforces

- A version number is used once per document.
- A restore, an edit request or an applied change can only point to a version of the same document.
- A change marked `applied` must name the version it created.
- A change receives at most one decision.
- A request has a completion time exactly when it is finished.

The rule "never applied without approval" is not in the database. `change_service.py` enforces it: applying a change that is not approved returns `NOT_APPROVED`.

## Show it live

1. Open `/docs` and log in as `editor@example.com`. Copy `accessToken`, click Authorize and paste it.
2. Call `GET /api/v1/users`: 403.
3. Do the same as `admin@example.com`: 200 with the list.
4. Remove the token and call again: 401.
