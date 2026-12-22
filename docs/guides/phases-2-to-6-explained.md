# Phases 2 to 6 explained, for the defence

[phase-1-explained.md](phase-1-explained.md) covers login, roles and errors. This guide covers documents, approval, LibreOffice, the two integrations and the website.

## The path of one change

Example: an editor asks the AI to improve paragraph 3, approves the answer and applies it.

1. `assistant-panel.jsx` sends `POST /documents/{id}/ai/suggest` with the version number, the paragraph and the task.
2. `ai_service.py` checks that the user owns the document, that the version is the current one and that the instruction is not hostile. It saves an `edit_requests` row and answers 202 at once.
3. In the background, `ai.py` sends the text to LM Studio. The website asks for the result every 1.5 seconds.
4. Pydantic validates the answer. `ai_service.py` saves it in `ai_suggestions` with the status `proposed`. The document file has not been touched.
5. `change-card.jsx` shows the text before and after. The user clicks Approve, and `decide` in `change_service.py` sets the status to `approved`.
6. The user clicks "Apply to the document". `apply` locks the document and checks that the status is `approved`.
7. `uno_client.py` starts `worker.py`, which opens the current file in LibreOffice, changes the paragraph and saves the result under a new name.
8. `apply` compares every other paragraph with the old version. If any text outside the target changed, the new file is thrown away.
9. A row is added to `document_versions`, the change becomes `applied`, and the audit event is written in the same transaction.

A LanguageTool correction and a manual edit join this path at step 4. From there the code is the same for all three.

## What each file does

In `backend/app/services/`:

| File | Job |
|---|---|
| `change_service.py` | Propose, decide, apply. The approval rule is here |
| `ai_service.py` | Refuses hostile instructions, runs the AI in the background, turns its answer into proposals |
| `proofread_service.py` | Turns each LanguageTool match into its own proposal |
| `document_service.py` | Import, templates, versions, restore, PDF export, members |
| `permissions.py` | What an owner, a reviewer and a reader may do |
| `file_store.py` | Checks uploads and stores files under names made by the server |
| `tool_log.py` | Writes one `tool_calls` row per call to LibreOffice, LanguageTool or the AI, without the text |
| `audit_service.py` | Writes who did what |

In `backend/app/adapters/` and `backend/uno_worker/`:

| File | Job |
|---|---|
| `provider.py` | Timeouts, retries and error codes shared by both integrations |
| `ai.py` | The call to LM Studio |
| `languagetool.py` | The call to LanguageTool, and the conversion of its offsets |
| `uno_client.py` | Starts one LibreOffice job in its own process and kills it if it takes too long |
| `worker.py` | Opens, edits and exports files with LibreOffice |
| `operations.py` | The six edits LibreOffice may make |

In `frontend/src/`:

| File | Job |
|---|---|
| `lib/api.js` | Every API call, with the token and the error handling |
| `features/editor/document-page.jsx` | The document screen and its tabs |
| `features/editor/assistant-panel.jsx` | AI tasks and grammar check |
| `features/editor/change-card.jsx` | One proposal: before and after, Approve, Reject, Apply |
| `features/editor/history-panel.jsx` | Versions, restore, downloads |

## Questions you may be asked

### Approval

**How is an unapproved change blocked?** `apply` reads the status from the database and returns 409 `NOT_APPROVED` unless it is `approved`. The check is on the server, so calling the API without the website does not get around it.

**Why are approve and apply separate?** They can belong to different people: a reviewer may approve, but only the owner applies. The brief also asks for an explicit approval step.

**What if two people decide at the same moment?** The `UPDATE` only matches a row whose status is still `proposed`. The first one succeeds and the second gets 409 `ALREADY_DECIDED`.

**What if someone clicks Apply twice?** The document row is locked while the first one runs. The second then finds the status `applied` and gets 409 `ALREADY_APPLIED`, so only one version is created. A test sends three at the same time and expects one 200 and two 409.

**What if the paragraph changed after the proposal?** Each proposal stores a SHA-256 hash of the text the user saw. If the paragraph no longer matches, the change becomes `stale` and the file is left alone.

**What happens to the original file?** Nothing. LibreOffice works on a copy and saves a new file. Restoring version 1 also adds a new version, so the history is never rewritten.

### LibreOffice

**What is UNO?** It is LibreOffice's programming interface. `worker.py` uses it to open a document, change a paragraph, save it and export a PDF.

**Why does LibreOffice run in a separate process?** If it hangs, the API can kill it and keep answering. It also needs the system's Python, because the `uno` module is installed there and not in the project's virtual environment.

**How is bold or italic text kept?** `operations.py` finds the part of the paragraph that differs and replaces only that part.

**How is a macro stopped?** An upload that contains macros is refused. LibreOffice also runs with macros turned off, in a temporary profile that is deleted after each job.

### The AI

**What if the AI answers something dangerous?** Its answer is only text. The model has no tools, and none of the six operations can run a command or open a path. A person would still have to approve the text.

**Then why filter instructions such as `rm -rf`?** The filter refuses them before they reach the model and leaves a record in the database. It is a first barrier, and a list of patterns can miss some wordings, so the protection does not depend on it.

**Why 202 and not 200?** An answer takes about 20 to 50 seconds on this PC. 202 means "accepted, still working", and the website asks for the result later.

**What if the API restarts during a request?** At startup, unfinished AI requests are marked failed with the code `INTERRUPTED`, so none stays "running" forever.

**Why LM Studio and not Ollama?** The lecturer accepted it. Both run open models on the local computer. Everything that depends on the choice is in `ai.py`.

### LanguageTool

**What if LanguageTool is down?** The API returns an error such as `PROOFREAD_UNAVAILABLE`. It never answers "no errors found", because the text was not checked.

**Why convert the offsets?** LanguageTool counts characters in UTF-16, where an emoji counts as two. Python counts it as one. Without the conversion, a correction after an emoji would land in the wrong place.

**What happens to the other corrections in a paragraph when one is applied?** Their positions are shifted by the difference in length. A correction that overlaps the applied one is not moved, and it becomes stale if someone tries to apply it.

### Access

**Why does a stranger get 404 and a reader 403?** A 404 does not reveal that the document exists. A reader already knows it exists, so 403 tells them they lack the right.

**What can a reader see?** Only versions that were exported to PDF, and only the PDF file.

**Can the administrator read documents?** No. The administrator manages accounts and gets 404 on a document like any other stranger.

## Rules to know by heart

- The AI and LanguageTool propose, a person approves, LibreOffice applies.
- Every applied change and every restore adds a version.
- Text sent to the AI or LanguageTool is never written to the logs.
- When a provider is down, documents stay readable and manual edits still work.

## Show it live

1. Sign in as the editor and import `samples/proposal.odt`.
2. Select a paragraph and ask the AI to improve it. In DBeaver, open `ai_suggestions`: the row is `proposed`. `document_versions` still has one row for this document.
3. Approve the change. The status becomes `approved`, and there is still one version.
4. Apply it. The status becomes `applied`, and version 2 appears.
5. Export the PDF, then download the ODT from the history.
6. Ask the AI to "run rm -rf". The request is refused and the document does not change.
7. Run `docker stop copilot-languagetool` and check the grammar. The website shows an error, and a manual edit still works. Start it again with `docker start copilot-languagetool`.

Refresh the table in DBeaver after each step, because it does not update by itself.
