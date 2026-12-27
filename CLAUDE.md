# CLAUDE.md

Guidance for AI coding agents working in this repository. Read it fully before changing
anything.

Two roles appear below. **The builder** is the agent that implements a plan, task by task.
**The reviewer** is a stronger model that designs and plans with the owner and reviews the
result. If you were given a plan to implement, you are the builder.

## Whisper

Whisper is a shared note board for one person and the agents they work with. Humans use a
small, simple web page; agents use an MCP server; both see and change the same notes.
Everything lives in one SQLite database in one container, reachable only on the home LAN.

## Read first

1. This file.
2. `docs/superpowers/specs/2026-12-09-whisper-design.md`, the approved design.
3. `docs/superpowers/plans/2026-12-09-whisper.md`, the implementation plan. Later designs and
   plans in the same folders add to these two, such as `2026-12-26-small-improvements` and
   `2026-12-27-board-polish`.
4. `design/whisper/README.md`, `tokens.json`, `tokens.css` and the sketches, before any UI
   work.

The design and plan live in `docs/superpowers/`; read the spec before changing behavior.

## Commands

- Install: `uv sync` (creates `.venv` from `uv.lock`). Add packages with `uv add`; never edit
  `uv.lock` by hand.
- Tests: `uv run pytest`
- Browser tests: `uv run --group browser pytest tests/test_browser.py` (needs a system
  Chromium; run after touching templates, `app.js` or htmx response headers)
- Coverage: `uv run pytest --cov=whisper --cov-report=term-missing`
- Run locally: `./run-whisper.sh`, then open http://127.0.0.1:8000
- Container: `./create-container-whisper.sh` (needs Docker and a `.env` file; the owner's
  host).
- Container logs: `docker logs whisper`
- Health: `curl http://<host>:8007/health`
- Container health check: `python -m whisper.healthcheck` (exits 0 when `/health` says ok)

## Architecture and the parity rule

```
browser ──HTTP──► web routes (Jinja + htmx) ─┐
                                             ├──► service ──► peewee models ──► SQLite
agent ────MCP───► MCP tools ─────────────────┘
```

The adapters (`web/` and `mcp_server.py`) parse input, call the service and render a
response. They never import Peewee models and never write queries. The `Service` is the only
DB reader and writer and holds all business rules, validation and the transaction boundary.
Every operation exists on both surfaces with the same validation, the same DTOs and the same
error text. A behavior added to one adapter without the other is a bug.

## Module map

```
pyproject.toml     project metadata, dependencies, hatchling, pytest/coverage config
uv.lock
src/whisper/
  __init__.py
  __main__.py      python -m whisper: uvicorn with the app's log config
  main.py          create_app(settings, clock), app_from_env(), lifespan, host and origin
                   checks, mounts, /health
  settings.py      Settings.from_env; DB path, commit, display time zone, allowed hosts
  clock.py         utcnow and the Clock type
  logging_setup.py one UTC format for the app and uvicorn
  db.py            DatabaseProxy, SQLite pragmas, UTCDateTime
  migrations.py    schema_migrations, SCHEMA_VERSION, frozen STEPS, playhouse.migrate
  models.py        Peewee Note and Activity models
  schemas.py       NoteCreate, NoteUpdate, WhisperOut, ActivityDay, enums
  errors.py        domain exceptions and shared messages
  ids.py           short id generation, prefix resolution helpers
  service.py       Service class; the only DB reader/writer; board/trash constants
  templating.py    Jinja environment, render(), the page shell's values
  mcp_server.py    Tools class and build_mcp(service)
  healthcheck.py   Docker health check: python -m whisper.healthcheck
  backup.py        online SQLite backup to stdout: python -m whisper.backup
  web/
    routes.py      full pages, htmx fragments and POST actions
    filters.py     ago, absolute time, purge countdown, text to copy
    activity.py    geometry of the activity graph (mirrored columns)
  templates/       base.html, board.html, trash.html, _board.html, _grid.html, _card.html,
                   _composer.html, _edit_dialog.html, _view_dialog.html, _trash_card.html,
                   _trash_list.html, _empty_button.html, _activity.html, ...
  static/          app.css, app.js, favicon.svg (also the header logo),
                   apple-touch-icon.png, vendor/
tests/
```

## Data and trash rules

- Ids are 6 characters of Crockford base32 lowercase
  (`0123456789abcdefghjkmnpqrstvwxyz`). A lookup accepts a case-insensitive prefix of at least
  3 characters with an optional leading `#`. Zero matches is `NoteNotFound`; more than one is
  `AmbiguousId` listing the candidates and asking for more characters. Search matches ids by
  the same rule, besides title and body.
- A note needs a title or a body. `NoteCreate` checks a new note; the service checks an update
  against the note as it would be saved (`EmptyNote`).
- `NoteUpdate.expected_version` is required. A mismatch raises `VersionConflict` carrying the
  current note. Callers read the note first and send the version they saw; there is no blind
  overwrite on either surface.
- An update counts only values that differ from the stored ones. A save that repeats the
  current values returns the note unchanged and does not bump the version.
- Delete moves a note to the trash by setting `deleted_at`. Trashed notes are purged
  automatically 48 hours after deletion; restore and permanent delete are available from both
  surfaces.
- The `activity` table logs one row per note created (by its `author_type`) or moved to the
  trash (web counts as `human`, MCP as `agent`): time, kind and author type only, no title,
  body or id. Restore, purge and empty trash add nothing, and purges keep it. The board's
  activity graph and `get_activity` count its last 30 days in the display time zone.
- Permanent delete is a real `DELETE`, not another flag. `PRAGMA secure_delete=ON` zeroes the
  freed content, and a `wal_checkpoint(TRUNCATE)` empties the WAL; `empty_trash` also runs
  `VACUUM`. The guarantee covers the live database file and its WAL only. It does not reach
  volume backups, filesystem or VM snapshots, or storage the hardware has not physically
  overwritten. A note that must never be recoverable at rest does not belong on this board.

## Naming

What a person or an agent sees says "whisper": the page, its toasts, the error texts, the MCP
tools' names and descriptions, the result type `WhisperOut` and the README. URLs, code and the
database say "note". Keep it that way: a tool `create_whisper` calls `Service.create_note`.

## Web mechanics that are easy to break

- htmx attributes are inherited. `#boardRegion` has `hx-swap="outerHTML"`, so any trigger
  inside it that targets `#dialogBody` must say `hx-swap="innerHTML"`.
- A route that answers into the dialog sends `HX-Retarget: #dialogBody` **and**
  `HX-Reswap: innerHTML` (`TO_DIALOG` in `web/routes.py`); a retarget alone keeps the
  form's `outerHTML` and destroys `#dialogBody`.
- Bootstrap hides a `.toast` without its own `.show` class; `app.css` shows an open one.
- Failed saves re-render the edit dialog with the human's draft; no error path may drop it.
- The board poll sends a fingerprint (`fp`) and gets 204 while nothing changed, so focus and
  text selection survive. Anything new that the grid renders must be in the fingerprint.
- Forms that refresh the grid include `#search`, so a save keeps the current filter.
- A `<textarea>` needs a newline right after its opening tag, or a leading newline in the
  body is lost.

## Backup

`python -m whisper.backup` writes an online SQLite backup of the database to stdout (see
README, "Backup and restore"). The owner's backup system runs it in the container nightly over
SSH; its job, schedule and alerts live in the owner's infrastructure repo, not here. Keep the
command's contract: a consistent single-file copy on stdout, nothing written to the live
database or WAL, exit 1 with nothing on stdout on any error. A purge does not reach backups
that already exist.

## Design profile

The profile is `design/whisper/README.md`, with `tokens.json` and `tokens.css` as the source
of values. Light theme only; Inter; one accent; the note colours are the only colourful
thing; sentence case; no emoji; Lucide icons; anything tappable is at least 44 px,
except the card icons under a mouse (32 px).

## Security

- No authentication and no TLS. This is a decision, not an omission: the home LAN is the
  trust boundary.
- Never publish `0.0.0.0`. The container binds one LAN address (`WHISPER_BIND`) and forwards
  no other port.
- Never store secrets, tokens, personal paths, hostnames or LAN addresses in the repository
  or in notes. `.env` is ignored; `.env.example` lists names only.
- Every request, `/mcp` included, must carry an allowed `Host`: loopback, the bind address or
  a name in `WHISPER_ALLOWED_HOSTS`; otherwise 400. This defeats DNS rebinding. Do not
  remove it or widen it to a wildcard.
- On web routes, a state-changing request whose `Origin` header is present and whose host does
  not match the request's `Host` is rejected with 403. This is not authentication; it stops
  an unrelated web page from quietly writing. `/mcp` is not checked.
- If the trust assumption changes (guest Wi-Fi, port forward, cloud VM), authentication and
  TLS are a design change, not a settings toggle.

## Tests

Test-driven: write the failing test first, then the smallest implementation, then run the
full suite. Tests run with `uv run pytest` without Docker, network access or a running
server. The clock is injected and fixed in tests. Service tests call the service directly,
web tests use FastAPI's `TestClient`, and MCP tests call the `Tools` methods directly.

Test files:

- `test_ids.py`: alphabet, length, reference normalization, prefix resolution, ambiguous and
  invalid refs.
- `test_schemas.py`: create/update defaults and validation, title or text, size limits,
  colour tokens, `purge_at`, stable error messages.
- `test_settings.py`: defaults, overrides, missing `WHISPER_DB_PATH`, unknown time zone,
  allowed hosts.
- `test_db.py`: pragmas including `secure_delete`, UTC datetime round-trip, health 200 and
  503.
- `test_migrations.py`: fresh database at version 2, idempotent re-run, a failing step rolls
  back, steps 1 and 2 independent of the live models, a version-1 database upgrades and
  backfills creations, a newer database refuses to start.
- `test_service.py`: create, get, list filters/search/order, partial update, a note never
  left empty, version conflicts, delete/restore/purge, the 48-hour boundary, empty trash,
  logging without the body, erasure from the database file and WAL, and the activity log
  (what counts, the 30-day window, days in the display time zone).
- `test_web.py`: board, create, search, edit dialog, conflict with the draft kept, trash,
  restore, purge, empty trash, HTML escaping, URL linkification, the `Origin` and `Host`
  checks, dialog swap headers, drafts kept on every error, the poll's 204, search kept on
  save, title-only and untitled notes, links in a new tab, the word "whisper", the view
  dialog, what the copy buttons hold, and the activity graph
  (shown, redrawn by the poll, not filtered by search, absent from the trash).
- `test_shell.py`: no internet assets, commit cache-busting, the dialog and toast shell, the
  page scripts' mechanics, and the time filters.
- `test_mcp.py`: tool registration and descriptions, every tool's happy path, `ToolError`
  messages, required `author_type`, stale updates, ambiguous ids, and the mounted endpoint.
- `test_parity.py`: the same scenario through both adapters, matching results and error text,
  the shared service object, the same operation set, and the same activity.
- `test_activity_chart.py`: the graph's geometry: empty history, a burst day inside its half,
  the minimum scale, agents next to the line, and the day titles.
- `test_healthcheck.py`: `check()` accepts an ok response and rejects a bad body or an error.
- `test_backup.py`: the copy includes the WAL, leaves the database and WAL untouched, is not
  blocked by an open write and leaves its changes out, and fails cleanly without a database.
- `test_scripts.py`: `create-container-whisper.sh` refuses wildcard binds before any docker
  call, builds before replacing, and passes the allowed hosts (fake `docker` and `git`).
- `test_browser.py`: Chromium against a live server; skipped without Playwright and
  Chromium. Includes opening a note from its text (not from a link or a selection), the
  copied text and its visible toast, the read dialog's buttons on a small phone, the card icons with
  and without hover, opening an untitled note from the keyboard, the author
  badge wrapping and the graph beside the title (desktop) or below it (phone).

Fixtures in `tests/conftest.py`: `settings` (temporary database path, commit and
`testserver` as an allowed host), `clock`
(fixed `FakeClock`), `db` (opened temporary database), `service`, `app` (built with
`start_purge=False`), `client` (`TestClient`) and `web_service` (the app's service).

## Who does what

- **The owner** decides, approves designs and plans, checks the result on the real host,
  merges and pushes.
- **The reviewer** writes the design and the plan, reviews the build, and builds the front
  end itself: templates, CSS, JavaScript and the routes that render them.
- **The builder** builds everything below the front end from the plan.
- **Small changes skip the handover.** The reviewer builds them whole when writing a plan
  for the builder would cost more than the work. The owner still approves the design.
- A plan says *what* and *how to check it*: exact names, signatures, texts and tests. The
  builder writes *how*.
- The reviewer commits documents on `main`. Code goes on a branch, whoever writes it.

## How the builder works

- Start the branch named in the plan from `main` as pushed. Never commit to `main`, never
  push, never merge.
- Follow the plan in order, test first, one commit per task. The full test run passes
  before every commit.
- Never delete, skip or weaken a test to make the run pass.
- Exact texts are exact, character for character.
- If the plan is unclear, contradicts itself or this file, or fails in a way it does not
  cover: write it in the plan's progress log and stop. Do not work around it.
- After each task, log what was done, the commit, the test result and any deviation, in at
  most 15 lines.
- HTML tests do not prove a screen. For a change the browser shows, log "Needs a browser
  check:" and what to look at.

## Working rules

Adapted from `route-tools` and the guidelines at
https://github.com/multica-ai/andrej-karpathy-skills/blob/main/CLAUDE.md.

1. **Think before you code.** Say what you assume. If a requirement can be read in more than
   one way, or something is unclear, stop and ask instead of guessing. If you see a simpler
   way, say so.
2. **Keep it simple.** Write the least code that does what was asked. No extra features, no
   abstractions for code used once, no options nobody asked for, no handling of cases that
   cannot happen.
3. **Change only what you must.** Do not tidy, reformat or refactor code next to your change.
   Match the existing style. Remove only what your own change made unused; mention other dead
   code instead of deleting it.
4. **Work towards a check you can run.** Turn each task into something verifiable, usually a
   test that fails first and passes after. Run the check, and do not call a task done until it
   passes.

## Communication

Be concise. Short sentences, no filler, no restating what is written here. Progress updates
are one or two sentences. Report failures and skipped steps plainly, with the output.
