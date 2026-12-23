# Teacher content CRUD + session snapshot — Ramadan (246813)

Branch `feature/phase4-context-crud`, based on `feature/phase4-integration` @ `a8437ec`.
Rubric: content CRUD (2) + context service (1). This PR covers persistence, the API and snapshot
behaviour. New sensor events (navigation, gaze, identity, expression) come in follow-up PRs.

## What changed

| File | Change |
|---|---|
| `phase2/backend/content_store.py` (new) | SQLite store, seeds the existing 15 questions once, strict field validation, parameterized SQL, every mutation in one transaction that is rolled back unless all packs still pass `validate_packs` |
| `phase2/backend/content_api.py` (new) | Loopback HTTP API on `127.0.0.1:8771` |
| `phase2/backend/engine.py` | Optional `content_provider`; each session plays an immutable snapshot taken at session start (`reset_session`). Default `Engine()` unchanged (built-in packs) |
| `phase2/backend/server.py` | `main()` attaches the store (`HCI_CONTENT_DB=off` disables); import has no side effects |
| `phase2/run.cmd`, `phase2/launchers/content.ps1` | `.\run content` (read-only) and `.\run content-edit` (editing) |
| `phase2/.gitignore` | `data/` (the local database is never committed) |
| `phase2/tests/test_content_store.py`, `test_content_api.py` (new) | 25 tests |

## Rules enforced by the server (not only the UI)

- Each pack keeps exactly **5 active** questions. Every active question offers apple/cup/book once. Each object is asked at least once, never twice in a row (by `order_index`), and no prompt is reused across packs. Active rows have unique `order_index`.
- Text is trimmed and non-empty, with no control characters. Prompts are at most 120 characters and hints at most 160. `enabled` must be a real boolean and `order_index` an integer from 0 to 999. Unknown fields are rejected, and a question cannot move between packs.
- An invalid change returns `409` and **nothing is written**. The revision counter goes up only on success.
- Active questions cannot be deleted or deactivated on their own (that would leave 4). To replace one, create an inactive question, then **swap**. The new question takes the old one's position.
- **Session snapshot:** edits never change the running session. The new content applies on the next session start: Restart, new learner (BLE), device lost, or mode change. If the database fails, the game keeps the last valid content (`content_source` shows the error).

## API (JSON)

| Method | Path | Notes |
|---|---|---|
| GET | `/api/health` | `{ok, revision, edits_enabled, token_required}` |
| GET | `/api/questions?pack=guest\|beginner\|advanced` | `{pack, revision, active_count, questions:[{id,pack,prompt,answer,hint,choices,enabled,order_index}]}` — matches `teacherApi.parseQuestions` |
| POST | `/api/questions` | body: all 7 fields, no `id` → `201 {question}` |
| PATCH | `/api/questions/{id}` | any subset of fields (the dashboard's full payload works) → `{question}` |
| DELETE | `/api/questions/{id}` | inactive only, otherwise `409` |
| POST | `/api/questions/swap` | `{deactivate_id, activate_id}`, atomic |

Errors are `{"error": "..."}` with 400/401/403/404/409/413/415. IDs look like `guest-1` (seeds) or `guest-<hex>` (new).

## Access control (classroom prototype — NOT production authentication)

- Bound to `127.0.0.1` only. The `Host` header must be `127.0.0.1:8771` or `localhost:8771`.
- A browser `Origin` must be `http://127.0.0.1:5173` or `http://localhost:5173`. CORS headers are sent only for those origins. Requests with no Origin (PowerShell/curl on the same PC) are allowed.
- **Edits are off by default.** An adult starts an editing session with `.\run content-edit` (`--allow-edits`). Otherwise POST/PATCH/DELETE return 403.
- Optional shared secret: set `HCI_TEACHER_TOKEN` before starting the API, and the client must then send `X-Teacher-Token`. The current dashboard does not send it, so leave it unset unless the integration lead adds the header.

## For the integration lead (frontend)

- `teacherApi.js` works unchanged. It was verified by running its `list/create/update/remove` against the real API in Node.
- The dashboard has no **swap** button yet, so replacing an active question needs `POST /api/questions/swap`. Suggested UI: "Replace with…" on an active row, listing inactive rows.
- State additions (additive): `content_revision` (int or null) and `content_source` (`database` / `built-in` / `… (content service error: X)`). These can be shown in the teacher/adult view as evidence.

## Run / verify (Windows, from `phase2`)

```powershell
.\run tests                      # expect 223 Python (198 + 25) + 77 React + build
.\run all                        # backend now plays phase2\data\content.db (created on first run)
.\run content-edit               # teacher editing session on 8771
Invoke-RestMethod "http://127.0.0.1:8771/api/questions?pack=guest" | ConvertTo-Json -Depth 5
```

Manual acceptance: edit a guest prompt in the dashboard → the current game is unchanged → press Restart → the new prompt appears → close every window, run `.\run all` again → the prompt is still edited.

## Verified so far (development sandbox, Linux, Python 3.11, Node 22 — not the Windows discussion PC)

- 223 Python tests OK (1 skipped: MediaPipe not installed), 77 React tests OK, Vite build OK.
- Real processes: `server.py` + `content_api.py --allow-edits` + a WebSocket client. The game showed "Can you find the apple?" (database, rev 1). A PATCH returned 200, a 6th active question was rejected with 409, and after a `game.restart` command the game showed the edited prompt (rev 2).

Still to do on Windows: the dashboard in the browser, the restart-persistence check, and the hand game regression.
