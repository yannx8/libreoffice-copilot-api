# Progress

Updated 2026-12-22.

## State

The MVP of section 5 of the brief is built: API, database, LibreOffice worker, both integrations and the website. Phases 7 (hardening) and 8 (report and evidence) of the [plan](specs/implementation-plan.md) remain.

## Decisions

- LM Studio is the AI provider. The lecturer accepted it in place of Ollama. LanguageTool does not depend on either.
- `ai_suggestions` records the version it produced (`applied_version_id`), and a document's current version is the one with the highest number. `documents` and `document_versions` hold no pointer for either.
- `tool_calls.edit_request_id` can be empty, because imports and exports call LibreOffice without an edit request.
- Only the owner applies changes, restores and exports. A reviewer decides and comments. A reader gets exported PDFs only. The administrator cannot open documents.

## What was tested on 2026-12-22

The five demos ran against real LibreOffice, LanguageTool 6.8 and LM Studio (`google/gemma-4-e4b`). All 22 checks passed.

| Demo | Result |
|---|---|
| D1 | The AI answered in 19 s. The file was unchanged, and applying without approval was refused |
| D2 | After a reviewer approved, only the chosen paragraph changed and version 2 was saved |
| D3 | Three grammar matches with correct offsets and suggestions; one accepted, the others left alone |
| D4 | The PDF contained the edits and the ODT stayed available. The reader got the PDF and was refused the ODT |
| D5 | A private file prompt and a macro prompt were refused and nothing changed |

The live run did not include an `rm -rf` prompt. An automated test covers it and checks that the prompt never reaches the model.

Automated tests: 59 backend and 3 frontend tests pass. The backend tests use real PostgreSQL and LibreOffice. In them, LM Studio and LanguageTool are simulated, including the "invalid credentials", "unavailable" and timeout cases.

In the browser, the editor, reviewer, reader and administrator screens were checked on desktop and phone sizes, along with template creation, PDF export and restore. The sharing form and the "provider is down" message were not tried there.

## Next

1. Study the two guides in `guides/` and practise the questions in them.
2. Rehearse the five demos in the website, including an `rm -rf` prompt for D5.
3. Phase 7: DOCX fidelity test, limits, a login rate limit.
4. Phase 8: architecture and sequence diagrams, ERD, provider captures, short report, timed rehearsal of 8 to 12 minutes.

## Known limits

- Nothing slows down repeated login attempts.
- "Restore" acts without asking for confirmation. It adds a version, so nothing is lost.
- AI answers take about 20 to 50 s on this PC.
- The Docker Compose plugin is missing and Docker's credential helper is broken here. [guides/setup.md](guides/setup.md) has the workaround.
- The Ollama path in `ai.py` has only run against simulated answers.
- The tests print one deprecation warning about `httpx` in Starlette's test client.

## Questions for the lecturer

1. Is a website enough as the "LibreOffice-compatible client"?
2. Are simulated 401 answers acceptable for the "invalid credentials" test, since the local providers have no login by default?
3. Is a settings file enough for the administrator's model and tool configuration?
4. What is the submission deadline?
5. Can the agreement on LM Studio be confirmed in writing, for the report?
