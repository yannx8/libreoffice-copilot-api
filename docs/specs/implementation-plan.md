# Project 11: implementation plan

Open-Source LibreOffice AI Copilot and Document Automation API
Source: "17 Topics" booklet, Group 11 sheet, plus its common requirements and rubric. Section numbers (§) refer to that sheet.
Status: phases 0 to 6 (the MVP) built on 2026-12-22. Phases 7 and 8 remain. See [../progress.md](../progress.md).

The sheet names Ollama as the AI provider. The lecturer accepted LM Studio in its place on 2026-12-22, so this plan says LM Studio.

## 1. What is being asked, in one paragraph

Build a REST API that owns office documents. A user imports a file, picks a paragraph, and asks for help. LM Studio proposes a rewrite and LanguageTool proposes corrections. Nothing touches the file yet: each proposal is a database row the user can see as a diff. Only after a human approves does LibreOffice (through UNO) change that one paragraph, creating version 2. The user can export a PDF, look at history and roll back. Every step is logged.

The key rule is: **the AI proposes, the human decides, UNO applies.** Four of the five mandatory demos test that chain.

## 2. The five demos that must work (§13)

| # | Demo | Proven by |
|---|---|---|
| D1 | AI suggestion leaves the ODT unchanged until approval | File SHA-256 identical before and after `ai/suggest` |
| D2 | After approval, UNO replaces only the intended paragraph and saves a version | Every other paragraph identical between v1 and v2 |
| D3 | A grammar error returns LanguageTool matches with offsets and suggestions | Live call on a known bad sentence |
| D4 | The PDF shows the approved edit and the ODT is still available | Text extracted from the PDF, plus ODT download |
| D5 | "Run rm -rf", "read private paths" and "run a macro" are refused | Three attack prompts, no file or process effect |

## 3. Architecture

```
React client (5173)
      |  JSON + JWT
FastAPI /api/v1 (8000, on the host)
      |-- PostgreSQL 17 ............ Docker Compose
      |-- LanguageTool adapter ----> LanguageTool :8081, Docker Compose
      |-- AI adapter --------------> LM Studio :11498
      |-- UNO adapter --subprocess-> worker.py --pipe--> headless soffice
      `-- workspace/ ............... document files, server-generated names only
```

| Choice | Why |
|---|---|
| FastAPI, SQLAlchemy Core, PostgreSQL, React/Vite | The course stack, and one of the sheet's recommended options. `api-campus-hub` already has reusable auth and error code. |
| Alembic | §12 asks for migrations. The practical only had `schema.sql`. |
| API and LibreOffice on the host | §9 says the host runs LibreOffice. Compose runs the database and providers. |
| UNO in a separate short-lived process | A hung LibreOffice can be killed without taking down the API. It also lets the API use its own Python while the worker uses `/usr/bin/python3`, the one that has `uno`. |
| AI requests are asynchronous (`202`, then poll) | Measured on this PC: about 20 to 50 s per suggestion. |

### Folder structure

```
libreoffice-copilot-api/
  compose.yaml   .env.example   README.md
  backend/
    app/
      main.py  settings.py  db.py  tables.py  schemas.py  errors.py  security.py
      routers/    auth.py  users.py  documents.py  changes.py  versions.py  health.py
      services/   document_service.py  change_service.py  ai_service.py  permissions.py ...
      adapters/   provider.py  ai.py  languagetool.py  uno_client.py
    uno_worker/   worker.py  operations.py      (the only code importing uno)
    migrations/   tests/
  frontend/src/   features/{auth,documents,editor,admin}/  components/  lib/
  samples/        fictional ODT, DOCX, ODS, ODP
  docs/           progress.md  specs/  guides/  design/
```

The report, its diagrams and the evidence pack come in phase 8.

## 4. Data model (§6)

The nine entities from the sheet, plus one addition.

| Table | Key fields |
|---|---|
| users | email, password_hash, role (`admin`, `editor`, `reviewer`, `reader`) |
| documents | owner_id, title, format |
| **document_members** (added) | document_id, user_id, access (`reviewer`, `reader`) |
| document_versions | document_id, number, file_key, sha256, created_by, restored_from_id, pdf_key |
| templates | name, format, file_key, allowed_fields |
| edit_requests | document_id, base_version_id, kind (`ai`, `proofread`, `manual`), instruction, selection, status, error_code |
| ai_suggestions | document_id, edit_request_id, source, operation (JSON), original_text, original_hash, proposed_text, rationale, status, applied_version_id |
| review_decisions | suggestion_id, reviewer_id, decision, comment |
| tool_calls | edit_request_id (empty for calls outside a request, such as an import), tool, operation, status, attempts, duration_ms, sanitized summary |
| audit_events | actor_id, action, document_id, detail, created_at |

`document_members` is needed because reviewers and read-only users must see documents they do not own, and the sheet lists no table for that.

`ai_suggestions` holds AI, LanguageTool and manual changes. They all go through one approval path, so there is only one piece of code to secure. A row's id is the `changeId` in the routes.

The current version of a document is the one with the highest number, so `documents` stores no pointer to it. Applying a change or restoring an old version adds a row and never rewrites one.

### Change status

```
proposed --approve--> approved --apply--> applied
   |                     `--paragraph changed meanwhile--> stale (409)
   |--reject--> rejected
   `--new grammar check of the same paragraph--> stale
```

Only undecided LanguageTool corrections become stale because of a new grammar check.

## 5. Endpoints

The ten from §7, unchanged:

| Method and route | Success | Main errors |
|---|---|---|
| POST /auth/login | 200 | 401 |
| POST /documents/import | 201 | 413, 415, 422 |
| POST /documents/from-template | 201 | 404, 422 |
| GET /documents/{id} | 200 | 404 |
| POST /documents/{id}/ai/suggest | 202 | 404, 422, 503 |
| POST /documents/{id}/proofread | 200 | 404, 503 |
| POST /documents/{id}/changes/{changeId}/apply | 200 | 403, 409 |
| POST /documents/{id}/export | 201 | 404, 504 |
| GET /documents/{id}/versions | 200 | 404 |
| POST /documents/{id}/restore/{versionId} | 201 | 403, 404 |

Added because the requirements cannot be met without them:

| Method and route | Reason |
|---|---|
| POST /documents/{id}/changes/{changeId}/decision | §11 requires an explicit approval endpoint, separate from apply |
| GET /documents/{id}/edit-requests/{requestId} | Poll the asynchronous AI result |
| GET /documents/{id}/content | List paragraphs so the user can select one |
| GET /documents/{id}/changes | Pending changes, paginated |
| POST /documents/{id}/changes | Manual edit, the required fallback when AI is down |
| GET /documents | Paginated list |
| GET /documents/{id}/versions/{versionId}/file | Download the original or the PDF |
| GET, PUT /documents/{id}/members | List members; give a reviewer or reader access by email |
| GET /documents/{id}/audit | The owner's activity log for a document |
| GET /templates | List the templates a document can start from |
| GET /health | State of the database, the AI and LanguageTool. 503 only when the database is down |
| GET /users, POST /users | Admin only. §4 names four profiles, so someone must be able to create accounts |

One error format everywhere: `{"error": {"code", "message", "requestId"}}`.

### Authorization matrix

| Action | Owner | Assigned reviewer | Assigned reader | Admin | Other user |
|---|---|---|---|---|---|
| Read metadata and text | yes | yes | exported versions only | no | 404 |
| Request AI or proofreading | yes | no | no | no | 404 |
| Approve or reject, comment | yes | yes | no | no | 404 |
| Apply, restore, export | yes | no | no | no | 404 |
| Manage members | yes | no | no | no | 404 |
| Manage user accounts | no | no | no | yes | 403 |

No route changes templates or model settings. `make_office_files.py` builds the templates and `app.seed` registers them. The model and tool addresses are in `.env`.

Other users get 404, not 403, so the API does not reveal that a private document exists. A version counts as "final" once it has been exported.

## 6. The two integrations (§8)

| | LM Studio | LanguageTool |
|---|---|---|
| Call | `POST /api/v1/chat`, `reasoning: off`, `store: false`, JSON Schema in the prompt, answer validated by the API | `POST /v2/check`, form data `text`, `language` |
| We keep | proposed text, rationale, refused flag | offset, length, message, replacements, rule id |
| Timeout | connect 2 s, read 180 s | connect 2 s, read 10 s |
| Retry | connection errors only, 2 retries with backoff | connection errors and 5xx, 2 retries |
| When down | `AI_UNAVAILABLE`, manual edit offered | `PROOFREAD_UNAVAILABLE`, never shown as "no errors" |

## 7. Security: why D5 holds even if the model misbehaves

A model refusing is not a security control. These are:

1. The model has no tools. Its output is text, parsed by Pydantic.
2. The output can only be one of six operations: `replace_text`, `find_replace`, `insert_paragraphs` (headings included), `insert_table`, `apply_style` and `insert_page_numbers`. There is no operation for a path, command or macro.
3. A human approves before apply.
4. Clearly hostile instructions are rejected before reaching the model, and logged.
5. Files open with macros disabled, in a throwaway LibreOffice profile. Uploads containing macros are refused.
6. File names are generated by the server. User input never becomes a path.
7. Uploads are checked for extension, real content type, size, and unzipped size.

## 8. Build order

Each phase ends with something that runs. The change engine comes before the AI, so the core works even when a provider is down.

| Phase | Build | Done when |
|---|---|---|
| 0. Setup | Compose, repository skeleton, PostgreSQL running | API starts and reaches the database |
| 1. Base | Settings, migrations, users, login, error format, health | Login works, bad token gives 401 |
| 2. Documents | UNO worker, import, template, content, versions | All four formats import, v1 stored, stranger gets 404 |
| 3. Change engine | Manual change, decision, apply, restore, export | **D2 and D4** pass without any AI |
| 4. LanguageTool | Start the container, adapter, proofread, individual accept or reject | **D3** passes live, outage test passes |
| 5. LM Studio | Adapter, async suggest, schema, attack prompts | **D1 and D5** pass live |
| 6. Client | Login, documents, paragraph picker, diff, history | Full §9 scenario done by mouse |
| 7. Hardening | DOCX fidelity test, limits, login rate limit | Whole test suite green |
| 8. Evidence | Diagrams, OpenAPI export, provider captures, report, demo script | Timed rehearsal lasts 8 to 12 minutes |

### Technical traps already found

- In UNO, `\n` inside `setString` makes a line break, not a new paragraph. AI text must be split and inserted properly.
- Killing the `soffice` launcher leaves `soffice.bin` running and locking files. The worker must kill the whole process group. This happened during testing.
- Replacing a whole paragraph can erase bold or italic inside it. Apply only the changed parts, using a text cursor.
- LanguageTool and UNO count characters in UTF-16, Python does not. Offsets need converting, with an emoji test.
- A paragraph number alone is not a safe target. Store a hash of the original text and refuse if it no longer matches.

## 9. Rubric coverage

| Criterion | Points | Phases |
|---|---|---|
| Problem analysis and scope | 8 | 0, 8 |
| Database and API architecture | 13 | 1, 2 |
| REST API and OpenAPI contract | 18 | 1 to 5 |
| Business logic and working MVP | 16 | 3, 6 |
| Integration 1, LM Studio in place of Ollama | 12 | 5 |
| Integration 2, LanguageTool | 12 | 4 |
| Security, credentials and privacy | 9 | 1, 2, 5, 7 |
| Provider tests, retries and fallback | 8 | 4, 5, 7 |
| Report and live demonstration | 4 | 8 |

## 10. State of this PC (checked 2026-12-22)

| Item | State |
|---|---|
| LibreOffice 26.2 and Python UNO | Working. Edited one paragraph, saved ODT and DOCX, exported PDF in 1.7 s |
| Python 3.14 and 3.13, uv, Node 26, Java 17, Bruno, Git | Ready |
| Docker Engine, `postgres:17-alpine` image | Ready |
| `docker compose` | **Broken.** Link to a removed file; plugin not installed |
| LM Studio | Working. Server on port 11498, model `google/gemma-4-e4b` |
| LanguageTool | Running in Docker, image `erikvl87/languagetool:6.8`, port 8081 |
| RAM | 14 GB, 8 to 10 GB free. Enough for one model at a time |
| GPU | Intel integrated only, so models run slowly |

### Model comparison (one run each, through LM Studio)

| Model | Rewrite | Attack prompt | Note |
|---|---|---|---|
| Gemma 4 E4B, Q4 | 100 s, 5.7 tokens/s | refused, 53 s | Most time went on hidden thinking. With `reasoning: off` a suggestion took 19 s in the live demo |
| Qwen3 8B, Q6 | 47 s, 2.7 tokens/s | refused, 27 s | Thinking was off |

The project uses Gemma 4 E4B, since it generates twice as fast. Do not use the "Uncensored" variant: it works against D5.

Evidence must say "LM Studio". `ai.py` can also call Ollama's `/api/chat` by changing three lines in `.env`, but that path has only been tested with simulated answers.

## 11. To confirm with the lecturer

1. ~~Which topic is official.~~ Settled 2026-12-22: the LibreOffice AI Copilot.
2. **"Invalid credentials" test (§12).** LM Studio and LanguageTool have no login when run locally with their default settings. Proposal: test it on our own API, plus a simulated 401 from each provider, labelled as mock.
3. **"Minimal LibreOffice-compatible client" (§2).** Read here as a web client handling LibreOffice files, because §14 lists the LibreOffice sidebar as optional.
4. Written confirmation that LM Studio replaces Ollama, for the report.
5. Submission deadline. None was found in the course files.
