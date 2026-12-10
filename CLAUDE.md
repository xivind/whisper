# CLAUDE.md

Guidance for AI coding agents working in this repository. Read it fully before changing
anything.

## Whisper

Whisper is a shared note board for one person and the agents they work with. Humans use a
small, Keep-like web page; agents use an MCP server; both see and change the same notes.
Everything lives in one SQLite database in one container, reachable only on the home LAN.

## Read first

1. This file.
2. `docs/superpowers/specs/2026-12-09-whisper-design.md`, the approved design.
3. `docs/superpowers/plans/2026-12-09-whisper.md`, the implementation plan.
4. `design/whisper/README.md`, `tokens.json`, `tokens.css` and the sketches, before any UI
   work.

## Commands

- Install: `uv sync` (creates `.venv` from `uv.lock`). Add packages with `uv add`; never edit
  `uv.lock` by hand.
- Tests: `uv run pytest`
- Coverage: `uv run pytest --cov=whisper --cov-report=term-missing`
- Run locally: `./run-whisper.sh`, then open http://127.0.0.1:8000
- Container: `./create-container-whisper.sh` (needs Docker and a `.env` file; the owner's
  host).
- Container logs: `docker logs whisper`
- Health: `curl http://<host>:8007/health`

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
  main.py          create_app(settings, clock), app_from_env(), lifespan, mounts, /health
  settings.py      Settings.from_env; DB path, commit and display time zone
  clock.py         utcnow and the Clock type
  logging_setup.py one UTC format for the app and uvicorn
  db.py            DatabaseProxy, SQLite pragmas, UTCDateTime
  migrations.py    schema_migrations, STEPS, playhouse.migrate
  models.py        Peewee Note model
  schemas.py       NoteCreate, NoteUpdate, NoteOut, enums
  errors.py        domain exceptions and shared messages
  ids.py           short id generation, prefix resolution helpers
  formatting.py    display helpers: relative time, first line, id shortening
  service.py       Service class; the only DB reader/writer; board/trash constants
  web/
    pages.py       full pages and POST actions
    fragments.py   htmx fragments, dialogs, toasts
    templating.py  Jinja environment, render(), the page shell's values
    filters.py     ago, absolute time, body preview
  mcp_server.py    Tools class and build_mcp(service)
  healthcheck.py   Docker health check
  templates/       base.html, board.html, trash.html, dialogs/, partials/, _icons.html
  static/          css/tokens.css, css/app.css, js/app.js, vendor/
tests/
```

## Data and trash rules

- Ids are 6 characters of Crockford base32 lowercase
  (`0123456789abcdefghjkmnpqrstvwxyz`). A lookup accepts a case-insensitive prefix of at least
  3 characters with an optional leading `#`. Zero matches is `NoteNotFound`; more than one is
  `AmbiguousId` listing the candidates and asking for more characters.
- `NoteUpdate.expected_version` is required. A mismatch raises `VersionConflict` carrying the
  current note. Callers read the note first and send the version they saw; there is no blind
  overwrite on either surface.
- Delete moves a note to the trash by setting `deleted_at`. Trashed notes are purged
  automatically 48 hours after deletion; restore and permanent delete are available from both
  surfaces.
- Permanent delete is a real `DELETE`, not another flag. `PRAGMA secure_delete=ON` zeroes the
  freed content, and a `wal_checkpoint(TRUNCATE)` empties the WAL; `empty_trash` also runs
  `VACUUM`. The guarantee covers the live database file and its WAL only. It does not reach
  volume backups, filesystem or VM snapshots, or storage the hardware has not physically
  overwritten. A note that must never be recoverable at rest does not belong on this board.

## Design profile

The profile is `design/whisper/README.md`, with `tokens.json` and `tokens.css` as the source
of values. Light theme only; Inter; one accent; the note colours are the only colourful
thing; sentence case; no emoji; Lucide icons; anything tappable is at least 44 px.

## Security

- No authentication and no TLS. This is a decision, not an omission: the home LAN is the
  trust boundary.
- Never publish `0.0.0.0`. The container binds one LAN address (`WHISPER_BIND`) and forwards
  no other port.
- Never store secrets, tokens, personal paths, hostnames or LAN addresses in the repository
  or in notes. `.env` is ignored; `.env.example` lists names only.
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
