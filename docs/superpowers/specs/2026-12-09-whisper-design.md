# Whisper — design

Date: 2026-12-09
Revised: 2026-12-10
Status: approved; implementation review fixes folded in on 2026-12-10

## Intent

Whisper is a shared note board for one person and the agents they work with. Today the
owner relays text between agent sessions by hand. Whisper replaces that: humans use a
small, simple web page; agents use an MCP server; both see and change the same
notes. One container, one SQLite database on a named volume, reachable only on the home
LAN.

## Goals

- Create, read, update, soft-delete, restore and permanently delete text notes from both
  the GUI and MCP.
- Every note records whether it was created by a human or an agent, optionally which
  agent, a color, timestamps and a short id.
- One shared board, not a mailbox. Notes are visible to everyone; there is no recipient
  or read state.
- A short id (6 characters) that can be referenced by a unique prefix of at least 3
  characters.
- A trash: deleting moves a note to the trash; notes older than 48 hours are purged
  automatically; restore and permanent delete are available from both surfaces.
- Permanent delete removes the note from the live database and its WAL, not only from
  the trash view.
- The GUI updates within a few seconds when an agent adds or changes a note.
- The same behavior, validation and error wording on both surfaces, enforced by tests.
- Runs as one Docker container with a named volume; tests run without Docker.

## Non-goals

- No user accounts, login, roles or per-note permissions.
- No mailbox semantics: no recipients, no read/unread, no claims, no notifications.
- No file attachments, images, rich text or Markdown rendering.
- No version history or undo beyond the 48-hour trash.
- No sync between multiple instances; one container, one database.
- No public internet exposure, no TLS termination in the app.
- No mobile app or offline mode.

## Anti-goals (failure even if it works)

- A behavior that exists in the GUI but not in MCP, or the reverse.
- Notes lost on a container restart.
- An agent can overwrite a human edit without either side noticing.
- The board feels like a raw form dump rather than a calm, simple page.
- Secrets or personal data from the owner end up in the repository.
- The app becomes reachable from outside the LAN by accident.

## Constraints

- Stack: Python 3.12 in the container, FastAPI, Jinja2, htmx, Bootstrap 5, Lucide icons
  (Tabler fallback), Inter, Peewee, SQLite, uvicorn. Bootstrap, htmx, Inter and the icon
  paths are vendored in the package's `static/`; no page loads anything from the internet.
- One process, one uvicorn worker. SQLite and the hourly purge task assume that.
- Single owner, trusted home LAN. No auth and no TLS are deliberate accepted risks (see
  Authentication and transport); notes must not contain secrets.
- Docker is not installed on the development machine; the image is built and run on the
  owner's host.
- Tests must run with `uv run pytest` on the development machine, without Docker or
  network access.
- The repository is public. No hostnames, LAN addresses, tokens or personal paths are
  committed. `.env` is ignored; `.env.example` lists names only.

## Authentication and transport

No authentication, no transport encryption. This is a decision, not an omission.

- The container publishes one LAN address (`WHISPER_BIND`) and no other port; the host
  forwards nothing and the app is never exposed to the internet. The trust boundary is
  the home LAN, and every client that can reach the port is trusted.
- There are no users, sessions, passwords, API keys or tokens, and no `Authorization`
  handling. The app therefore has no login page, no cookie, and no logout.
- Anyone on the LAN can read, create, edit, trash, restore and permanently delete every
  note, and can claim any `author_type` or `author_name`. The GUI always sends `human`;
  MCP callers declare their own type. Both are assertions by a trusted client, not
  identity.
- Plain HTTP/1.1, no TLS, no certificate to renew. Browsers do not warn for a LAN IP, and
  MCP clients use `http://<lan-address>:8007/mcp`. With no cookies, `Secure` and
  `SameSite` questions do not arise.
- `proxy_headers=False` and no forwarded-header trust, so a client cannot spoof its
  address in the logs.
- DNS rebinding is refused by a `Host` allowlist on every path, `/mcp` included: loopback
  (`127.0.0.1`, `localhost`, `::1`), the bind address, and any names in
  `WHISPER_ALLOWED_HOSTS`; anything else gets 400. Without it, a web page the owner visits
  could point its own domain at the LAN address and, being "same-origin" to the browser,
  read and write every note. The MCP SDK's own rebinding protection stays off, because the
  allowlist already covers `/mcp`.
- No session means no CSRF token: a page open on the LAN could POST to Whisper. Accepted.
  A cheap mitigation is included: on the web routes, a state-changing request whose
  `Origin` header is present and whose host does not equal the request's `Host` is
  rejected with 403. Requests without `Origin` (curl, MCP clients) pass, and `/mcp` is not
  checked. This is not authentication; it stops an unrelated web page from quietly
  writing.
- Operational rule, repeated in README and `CLAUDE.md`: never forward the port, never put
  Whisper behind a public reverse proxy, never store secrets in notes. If the trust
  assumption changes (guest Wi-Fi, port forward, cloud VM), authentication and TLS are a
  design change, not a settings toggle, and must be designed before exposure.

## Approaches considered

1. **Shared service layer (chosen).** The web routes and MCP tools are thin adapters over
   the one `Service` object. Both call the same methods, pass the same Pydantic models and
   receive the same DTOs and domain errors. No internal HTTP. Parity is enforced by
   contract tests.
2. **One HTTP API, both are clients.** The GUI calls the app's own JSON API and MCP tools
   do the same. More literal, but htmx needs JSON endpoints, an extra hop, and more code
   for no user-visible gain. Rejected.
3. **Separate implementations.** Rejected: they drift, and the parity promise becomes
   discipline instead of a test.

## Architecture

```
browser ──HTTP──► web routes (Jinja + htmx) ─┐
                                             ├──► service ──► peewee models ──► SQLite
agent ────MCP───► MCP tools ─────────────────┘
```

Layers:

- **Adapters** (`web/`, `mcp_server.py`): parse input, call the service, render HTML or
  return a tool result. They never import Peewee models and never write queries.
- **Service** (`service.py`): a `Service` object built once at startup and held on
  `app.state`. It is the only place with business rules and the transaction boundary. It
  validates through Pydantic schemas, resolves ids, enforces version checks and the trash
  rules, and returns `NoteOut` DTOs. Its clock is injected, so tests are deterministic.
- **Persistence** (`models.py`, `db.py`): Peewee models, connection, pragmas and
  migrations. Peewee is the database layer and already abstracts SQLite, PostgreSQL and
  MySQL. There is no separate repository abstraction because there is one data source.
  The service uses only portable Peewee constructs; engine-specific settings (pragmas,
  connection options) live in `db.py`.
- **Shared** (`schemas.py`, `errors.py`, `ids.py`): Pydantic request/response models,
  domain errors, short-id helpers. Display formatting lives in `web/filters.py`.
- **Process** (`settings.py`, `clock.py`, `logging_setup.py`): environment settings, the
  clock type, and one log format for the app and uvicorn.

`create_app(settings, *, clock=utcnow)` builds the app for tests; `app_from_env()` reads
the environment and configures logging for `uvicorn --factory`. This follows the
configurator's shape: no module-level app, no global settings, and a fixed clock in tests.

One FastAPI app, one port: `/` board, `/mcp` MCP (streamable HTTP, stateless), `/health`
health check. The MCP streamable HTTP app is mounted last at `/` (its own path is `/mcp`),
after every web route, so it cannot swallow them.

Module map:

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
  migrations.py    schema_migrations, frozen STEPS, playhouse.migrate
  models.py        Peewee Note model
  schemas.py       NoteCreate, NoteUpdate, NoteOut, enums
  errors.py        domain exceptions and shared messages
  ids.py           short id generation, prefix resolution helpers
  service.py       Service class; the only DB reader/writer; board/trash constants
  templating.py    Jinja environment, render(), the page shell's values
  web/
    routes.py      full pages, htmx fragments, dialogs and POST actions
    filters.py     ago, absolute time, purge countdown, card title
  mcp_server.py    Tools class and build_mcp(service)
  healthcheck.py   Docker health check
  backup.py        online backup to stdout (added 2026-12-10)
  templates/
    base.html, board.html, trash.html, _board.html, _grid.html, _card.html,
    _composer.html, _edit_dialog.html, _view_dialog.html, _trash_*.html, _icons.html
  static/
    app.css, app.js, vendor/
tests/
```

The `src/` layout is the Python Packaging User Guide's recommendation: tests import the
installed `whisper` package, not a directory that happens to be on the working directory,
so a missing file or a bad package-data declaration fails the suite instead of working by
accident on the development machine. The import name is `whisper`, not the generic `app`,
and `python -m whisper` works from any directory. `templates/` and `static/` live inside
the package so `Path(__file__).parent / "templates"` is correct in development, in tests
and in the image; hatchling includes them as package data. `pyproject.toml` is the single
project definition, and `uv sync` installs the package and its dependencies.

Peewee supports SQLite, PostgreSQL and MySQL. Whisper targets SQLite, but `service.py`
avoids SQLite-only query behavior and the migration version lives in a table rather than
`PRAGMA user_version`, so changing engines would mostly touch `db.py` and the migration
SQL, not the use cases. This is a property, not a goal: no second engine is tested.

## Data model

Table `notes`:

| column | type | notes |
|---|---|---|
| `id` | text, PK | 6 chars, Crockford base32 lowercase (`0123456789abcdefghjkmnpqrstvwxyz`), e.g. `jd3k9x` |
| `title` | text, null | optional if there is a body, max 200 chars; the card falls back to the first line of the body |
| `body` | text | optional if there is a title (then `""`), max 100,000 chars, plain text, whitespace preserved |
| `author_type` | text | `human` or `agent`; required |
| `author_name` | text, null | optional, max 80 chars, e.g. `claude-code` |
| `color` | text | fixed palette token, default `default` |
| `created_at` | text | ISO 8601 UTC, aware in DTOs |
| `updated_at` | text | ISO 8601 UTC; changes on content edits, not on delete/restore |
| `deleted_at` | text, null | ISO 8601 UTC soft delete; trash purge after 48 hours |
| `version` | integer | starts at 1; increments when title, body, color or extra change; callers must send it to update |
| `extra` | JSON, null | Peewee core `JSONField`; escape hatch for fields that do not deserve a column yet |
| `search_text` | text | internal: `(title + "\n" + body).casefold()`, recomputed on every content write; never returned |

Ids:

- Generated with `secrets.choice` over the 32-character alphabet; retry on collision;
  unique constraint.
- Lookup accepts a case-insensitive prefix of at least 3 characters, with an optional
  leading `#`.
- Zero matches → `NoteNotFound`; more than one → `AmbiguousId` listing up to five
  `id (title)` candidates (", and more" when there are others) and asking for more
  characters.
- The full id always resolves.

Timestamps:

- Stored as ISO 8601 UTC text through a `UTCDateTime` field, the configurator's `db.py`
  type: `db_value` converts to UTC and writes `isoformat()`, `python_value` reads back an
  aware datetime. No value is ever naive or ambiguous.
- For one fixed offset, ISO text order is chronological, so `ORDER BY` and the purge
  cutoff are plain text comparisons.
- `NoteOut` carries aware UTC; the GUI renders in the container's `TZ`.
- `purge_at` is a computed DTO field: `deleted_at + 48 hours`.

Trash:

- `delete_note` sets `deleted_at`; it is idempotent.
- `restore_note` clears `deleted_at`; it is idempotent.
- `purge_note` only works on a note already in the trash; otherwise `NoteNotInTrash`.
- `empty_trash` permanently deletes every trashed note.
- `purge_expired` deletes notes with `deleted_at <= now - 48 hours`. It runs at startup
  and hourly in the app lifespan; tests call it directly. The trash view also hides
  expired notes so they never appear during the gap.

Permanent deletion means erased from the live database:

- All three paths (`purge_note`, `empty_trash`, `purge_expired`) end in one private
  `_erase(ids)` in the service: a real `DELETE`, not another flag. There is no
  `purged` column, no tombstone and no "deleted forever" row. The `activity` table keeps
  only the time a note was created or trashed and by which author type; it holds no title,
  body or id, so nothing of the note's content outlives the purge.
- `PRAGMA secure_delete=ON` is set on every connection in `db.py`, next to the other
  pragmas. SQLite then overwrites deleted row content with zeros instead of leaving it in
  free pages, so the text is not recoverable from the database file by reading it with a
  hex editor or a carving tool.
- After the delete commits, the service runs `PRAGMA wal_checkpoint(TRUNCATE)`, so the
  write-ahead log is emptied rather than keeping the frames that held the row. It is
  best-effort: if a concurrent reader blocks truncation, the checkpoint is logged and
  retried by the hourly purge (which checkpoints even when nothing expired), and the
  frames are gone once it succeeds.
- `empty_trash` additionally runs `VACUUM` after the transaction, because it is an
  explicit, bounded action; automatic purge does not, since `secure_delete` has already
  zeroed the content and `VACUUM` only shrinks the file.
- Logs never contain the body (see the mutation log rule), so a purged note's text is not
  left behind in `docker logs` either. What remains in the log is the note id and the
  action.
- Scope of the guarantee: the live database file and its WAL, as verified by a test that
  purges a note with a unique marker and asserts the marker appears in neither file's raw
  bytes. It does not reach copies the owner made: volume backups, filesystem or VM
  snapshots, or data the SSD controller has not physically overwritten. README says so
  plainly. A note that must never be recoverable at rest does not belong on this board.

Schema evolution:

- A tiny migration runner keeps the applied version in a one-row `schema_migrations`
  table (portable across engines), applies ordered `STEPS` functions inside one
  `database.atomic()` block, and updates the row. Column changes use
  `playhouse.migrate.SqliteMigrator`, as in the configurator. A failed migration rolls
  back and the app refuses to start. An empty database runs every step in that one
  transaction. Each step is frozen: it states its own SQL or migrator calls and never builds
  a table from the live model, so a later model change cannot break a fresh database. A
  database whose version is newer than the code refuses to start rather than being
  rewritten to the older version.
- Migration 1 creates the table and indexes on `deleted_at` and `updated_at`. `search_text`
  has no index: substring search cannot use one, and the board is small.
- Migration 2 creates the `activity` table (index on `at`) and backfills one `created` row
  per existing note; see `2026-12-12-activity-graph-design.md`.
- New fields get a migration. `extra` is for data that is genuinely optional or
  agent-specific; it is not a substitute for a column the GUI uses.

## Service API

`service.py` defines one `Service` object, constructed with a clock and held on
`app.state`:

```
class Service:
    def __init__(self, clock: Clock = utcnow, tz: str = "UTC"): ...

    def create_note(self, data: NoteCreate, *, actor: str) -> NoteOut
    def get_note(self, ref: str) -> NoteOut
    def list_notes(self, q=None, color=None, author_type=None, trash=False,
                   limit=100, offset=0) -> list[NoteOut]
    def update_note(self, ref: str, data: NoteUpdate, *, actor: str) -> NoteOut
    def delete_note(self, ref: str, *, actor: str, by: AuthorType | str) -> NoteOut
    def restore_note(self, ref: str, *, actor: str) -> NoteOut
    def purge_note(self, ref: str, *, actor: str) -> None
    def empty_trash(self, *, actor: str) -> int
    def purge_expired(self, now=None) -> int
    def count_trash(self) -> int
    def get_activity(self) -> list[ActivityDay]
```

Activity (added 2026-12-12, see `2026-12-12-activity-graph-design.md`): `create_note` and
`delete_note` log a row in the `activity` table (schema version 2) in the same transaction;
`delete_note`'s `by` says who moved the note to the trash. `get_activity` counts the last 30
days in `tz`, with zeros for quiet days.

The clock supplies `created_at`, `updated_at`, `deleted_at` and the trash cutoff;
`purge_expired(now)` overrides it in tests. The board limit (500), the trash age (48
hours) and the minimum prefix (3) are constants in `service.py`, not settings.

Rules:

- `create_note` requires `author_type`; the GUI supplies `human`, MCP callers supply
  `agent` or `human`.
- `update_note` is partial. `None` means unchanged; an empty string clears `title`
  or `body`, but a note must keep one of them (`EmptyNote`). `extra={}` clears it. `author_type` and `author_name` are set at
  creation and not updatable. A value equal to the stored one is not a change, so an update
  that changes nothing (including a GUI save of untouched fields) returns the note
  unchanged and does not bump the version. The conditional `UPDATE` also requires the note
  to be out of the trash, so a concurrent trash wins and the edit raises `NoteInTrash`.
- `body` line endings are normalized to `\n` in the schema, so a browser's `\r\n` and an
  agent's `\n` store the same text.
- `NoteUpdate.expected_version` is required. A mismatch raises `VersionConflict` carrying
  the current note. The GUI sends the version it rendered; MCP callers call `get_note`
  first and send that version. There is no blind overwrite on either surface.
- Editing a trashed note raises `NoteInTrash`; restore it first.
- `list_notes` excludes trashed notes unless `trash=True`; active notes sort by
  `updated_at desc, id desc`; trash sorts by `deleted_at desc` and hides notes past the
  48-hour purge point, so both surfaces agree between purge runs. `count_trash` counts
  the same unexpired notes. `limit` is clamped to 1–500; the board asks for 500.
- `q` is a case-insensitive substring match on title and body. Every content write stores
  `search_text = (title + "\n" + body).casefold()`; the query casefolds `q` and uses
  `search_text.contains(...)`, which escapes `%`, `_` and `\`. This folds non-ASCII
  (æ/ø/å, ß) the same way Python does, unlike SQLite's ASCII-only `LOWER`.
- Every mutation logs one INFO line with the action, id, actor and the note's author;
  never the body. `actor` is `web`, `mcp:<author_name or "agent">`, or `system` for
  `purge_expired`, which logs one summary line with the count.
- `purge_note`, `empty_trash` and `purge_expired` share one `_erase(ids)` that deletes the
  rows and then checkpoints the WAL; `empty_trash` vacuums after. See Trash for the
  erasure guarantee and its limits.

Domain errors (`errors.py`): `InvalidId`, `NoteNotFound`, `AmbiguousId`, `NoteInTrash`,
`NoteNotInTrash`, `VersionConflict`. Each has a stable message; adapters map them:

- Web: 404 for `NoteNotFound`; 400 for `InvalidId`, `AmbiguousId`, `NoteInTrash`,
  `NoteNotInTrash`; 409 for `VersionConflict`; 422 for Pydantic validation.
- MCP: `ToolError` with the same message. The SDK turns anticipated tool errors into a
  readable result for the model.

## MCP surface

Server name `whisper`, reachable at `/mcp` as a stateless streamable HTTP server.
The SDK's own DNS-rebinding protection is off; the app's `Host` allowlist (see
Authentication and transport) covers `/mcp` instead.

`mcp_server.py` defines a `Tools` class constructed with the service; each method is one
tool. `build_mcp(service)` registers those methods on an `MCPServer` with their
descriptions and returns it. Tests call the methods directly, and one smoke test mounts
the app and checks that `/mcp` answers.

Tools:

| tool | arguments | result |
|---|---|---|
| `create_note` | `author_type`, `title?`, `body?`, `author_name?`, `color?`, `extra?` | `NoteOut` |
| `get_note` | `ref` | `NoteOut` |
| `list_notes` | `q?`, `color?`, `author_type?`, `trash?`, `limit?`, `offset?` | `list[NoteOut]` |
| `update_note` | `ref`, `expected_version`, `title?`, `body?`, `color?`, `extra?` | `NoteOut` |
| `delete_note` | `ref` | `NoteOut` (now in trash) |
| `restore_note` | `ref` | `NoteOut` |
| `purge_note` | `ref` | confirmation string |
| `empty_trash` | — | confirmation string |
| `get_activity` | — | `list[ActivityDay]`: the last 30 days, oldest first |

Tool descriptions state: notes are shared; `author_type` must be `human` or `agent`; ids
are 6 characters and may be abbreviated to a unique prefix of 3+; delete moves to a
48-hour trash; purge is permanent; `update_note` requires the version from `get_note`, so
read before writing. The descriptions are the agent-facing documentation.

Client setup examples for Claude Code and opencode go in the README, with the LAN address
shown as a placeholder.

## Web surface

Routes:

| method and path | purpose |
|---|---|
| `GET /` | board: header, title row with the activity graph, composer, search, grid, trash link |
| `GET /notes` | board grid fragment for htmx polling and search; 204 when the poll's fingerprint still matches |
| `POST /notes` | create; returns the refreshed board |
| `GET /notes/{ref}` | read-only dialog with the whole note (cards clamp at 8 lines) |
| `GET /notes/{ref}/edit` | edit dialog fragment |
| `POST /notes/{ref}` | update; returns the refreshed board, or the conflict dialog |
| `POST /notes/{ref}/delete` | move to trash; returns the board and an out-of-band trash count |
| `GET /trash` | trash page |
| `POST /trash/{ref}/restore` | restore; returns the trash list and count |
| `POST /trash/{ref}/purge` | delete forever; returns the trash list and count |
| `POST /trash/empty` | empty the trash; returns the trash list and count |
| `GET /health` | JSON health check |

Web mechanics, following the configurator (which solved the same problems):

- One `<dialog id="dialog" tabindex="-1">` in the page shell. A dialog route answers with
  the dialog's content; `app.js` opens it after the htmx swap (`showModal()`, then
  `dialog.focus()` so the close button shows no focus ring on open) and empties it when
  closed. A save answers with the refreshed region and
  `HX-Trigger-After-Swap: {"closeDialog": true}`.
- One toast element, `popover="manual"`, so it renders in the browser's top layer above
  an open dialog. Routes send `HX-Trigger: {"toast": {"message": ..., "kind": ...}}`;
  `app.js` shows it for 6 s with a progress bar, pauses on hover/focus, and has a close
  button. No `z-index` race with the dialog. While the dialog is open the toast sits inside
  it, because a modal makes everything outside it inert; on a phone it shows at the top.
- Copy buttons carry `data-copy`. Over plain http on the LAN the Clipboard API is
  unavailable, so the fallback selects a temporary textarea placed next to the button
  (an open modal makes the rest of the page inert) and reports success or failure in a
  toast.
- A button whose htmx request is running gets `.htmx-request` and a CSS spinner;
  `prefers-reduced-motion` slows the animation.
- Icons are inline Lucide SVGs from a `_icons.html` partial, `aria-hidden`, so there is
  no icon font, no icon JS and no network request. A missing icon uses Tabler's path.
- Vendored assets keep their version in the filename (`htmx-2.0.11.min.js`, the
  Bootstrap 5 build, `inter-5.3.1-*.woff2`) with the upstream LICENSE; a
  `static/vendor/README.md` lists each version and license. Our `app.css` and `app.js`
  carry `?v={{ commit }}`, where the commit is baked into the image. A test asserts that
  no page loads a stylesheet, script, font or icon from the internet.

Interactions:

- The composer sits above the grid and is outside the polled region, so a 5-second board
  refresh cannot wipe what the human is typing.
- Editing uses the shared dialog shell outside the grid, so a board refresh cannot
  replace it.
- Search is an input with `hx-get="/notes"` and a 300 ms delay; it targets the grid.
- The board polls `GET /notes` every 5 seconds while the tab is visible
  (`hx-trigger="every 5s [document.visibilityState === 'visible']"`); the search query is
  included. This is how an agent's note appears without a manual refresh. The poll carries
  a fingerprint of what the grid shows (notes, versions, relative times, trash count); the
  server answers 204 while it matches, so focus and text selection survive, and the
  response also refreshes the header trash count.
- Saves, deletes and new notes include the search input, so the refreshed grid keeps the
  current filter.
- Every response aimed at the dialog sends `HX-Retarget: #dialogBody` with
  `HX-Reswap: innerHTML`, and every trigger inside the grid that targets the dialog sets
  `hx-swap="innerHTML"`, because the grid's `hx-swap="outerHTML"` is inherited.
- A card's title or text opens the whole note read-only, with a button that copies the text
  and an Edit button for live notes. Links in the text and dragging to select do not. The
  title falls back to the first body line that has text.
- Delete asks for confirmation, moves the note to the trash and shows a toast. Restore
  and permanent delete live on the trash page; "Empty trash" asks for confirmation.
- The edit dialog carries the rendered version in a hidden field. If saving returns
  `VersionConflict`, the route re-renders the dialog (status 200, not 409) with the
  human's draft intact, a warning ("This note changed while you were editing. The latest
  version is shown below."), the current note in a read-only block, and a hidden field
  holding the current version. Saving again overwrites deliberately; closing discards the
  draft, so the warning is the last chance to copy it. No draft is lost without the human
  seeing the conflict first. The same holds for every other failed save: a note trashed
  meanwhile re-renders the dialog with the draft and the trash message, and a note purged
  meanwhile shows the draft with Save disabled so the text can be copied.
- Toasts use the mechanics above, placed bottom right on desktop and bottom on phones.
- Cards show title (or first body line), an 8-line body preview, author badge (`user` +
  "Human" or `bot` + "Agent", plus `author_name` when present), relative time with an
  absolute `title`, the short id in monospace with a copy button, and edit/delete buttons
  on hover and focus.
- The empty state says: "No notes yet. Write one above, or connect an agent to `/mcp`."
- Trash cards show "Deleted 2 hours ago · purges in 46 hours" and Restore / Delete
  forever.

## Design profile

A "Whisper" profile is created before UI code, following `route-tools` for the look and
`rapid-selector/configurator` for the web mechanics:

- `design/whisper/README.md`, `tokens.json`, `tokens.css`, and static sketches for board,
  composer, edit dialog, trash and empty state.
- The configurator is the reference for the page shell, dialogs, toast, copy fallback,
  request spinner, vendoring and cache-busting. Its dark palette and framework-free CSS
  are not carried over: Whisper is light, simple, and uses Bootstrap 5.
- Inter, light theme only, one accent (`#1d4ed8`), sentence case, English, no emoji,
  Lucide icons. Inter is vendored (the configurator's woff2 set), not loaded from Google
  Fonts.
- The note colors are the only colorful thing: `default` white, `yellow`, `green`,
  `blue`, `pink`, `purple`, `orange`, `grey`, each an accessible tint with `ink` text.
  Colors are stored as token names, not hex, so the palette can change without touching
  data.
- Author badges are neutral (`ink-muted` on `surface-raised`); they carry text, so color
  is never the only signal.
- Cards use `radius-lg`, 16 px padding, 12 px gaps; the grid is CSS columns (1/2/3/4 by
  width) with `break-inside: avoid`.
- Focus rings use the accent; anything tappable is at least 44 px; icon-only buttons have
  accessible labels.
- Bootstrap 5 provides the grid and base components; the tokens and a small `app.css`
  override its look. Bootstrap, htmx, Inter and the icon paths are vendored in
  `src/whisper/static/`, so the container needs no CDN or network at runtime.

## Container and operations

- `DOCKERFILE`: `python:3.12-slim`, with the pinned uv binary copied from
  `ghcr.io/astral-sh/uv:<version>` (the route-tools pattern); no pip, no
  `requirements.txt`. The process runs as an unprivileged `whisper` user (uid 10001) that
  owns `/data`, so a new named volume inherits that ownership. Set `UV_COMPILE_BYTECODE=1`, `UV_LINK_MODE=copy`,
  `UV_PYTHON_DOWNLOADS=never` and `PYTHONUNBUFFERED=1`; `WORKDIR /app`. Copy
  `pyproject.toml` and `uv.lock`, run `uv sync --locked --no-dev --no-install-project`
  with a BuildKit cache mount on `/root/.cache/uv`, then copy `src` and run
  `uv sync --locked --no-dev` to install the package into `/app/.venv`. `uv.lock` is
  committed, and `--locked` makes the build fail if it is out of date. Put
  `/app/.venv/bin` first on `PATH`; `CMD ["python", "-m", "whisper"]`. `__main__.py` runs
  `uvicorn.run("whisper.main:app_from_env", factory=True, host="0.0.0.0", port=8000,
  log_config=uvicorn_log_config(), proxy_headers=False)`, so the app and uvicorn share
  one UTC log format and there is no `.ini` file to keep in sync. `ARG WHISPER_COMMIT`
  becomes the env var the templates read for cache-busting.
- `.dockerignore`: `.venv/`, `tests/`, `data/`, `.env`, `docs/`, `design/`, `.git/`; the
  image needs only `pyproject.toml`, `uv.lock` and `src/`.
- `create-container-whisper.sh`: reads `.env`, requires `WHISPER_BIND` (the LAN address),
  refuses wildcard binds (`0.0.0.0`, `0`, `::`, `[::]`, `*`) before any docker call,
  builds with `--build-arg WHISPER_COMMIT=$(git rev-parse --short HEAD)` and publishes
  `$WHISPER_BIND:$HOST_PORT:8000` (default 8007); mounts the named volume `whisper-data`
  at `/data`; sets `WHISPER_DB_PATH=/data/whisper.db` and `WHISPER_ALLOWED_HOSTS` (the bind
  address plus any names in `.env`); restart `unless-stopped`. It builds first, then
  replaces the container and removes the previous image, so a failed build leaves the
  running container alone.
- `run-whisper.sh`: local development on `127.0.0.1:8000` with
  `uv run uvicorn whisper.main:app_from_env --factory --reload`, DB at
  `./data/whisper.db`, no Docker.
- `.env.example`: `WHISPER_BIND=`, `HOST_PORT=8007`, `WHISPER_ALLOWED_HOSTS=`,
  `WHISPER_DB_PATH=./data/whisper.db`, `TZ=Europe/Oslo`.
- Logging: one UTC format (`YYYY-MM-DD HH:MM:SS LEVEL message`) for app and uvicorn,
  from `logging_setup.py`, to stdout; read with `docker logs whisper`. No file handler,
  no log volume.
- Health: `GET /health` runs `SELECT 1`; 200 `{"status":"ok"}` or 503. Docker health check
  every 60 s via `python -m whisper.healthcheck` (urllib, 4 s timeout).
- Backup: `python -m whisper.backup` writes an online SQLite backup to stdout; the owner's
  backup system schedules it (added 2026-12-10, see Open items). The README has the restore
  steps.
- SQLite: WAL journal, `busy_timeout=5000`, foreign keys on, `secure_delete=ON`,
  thread-safe Peewee connection. One worker only. A `wal_checkpoint(TRUNCATE)` follows
  every permanent delete; `VACUUM` follows `empty_trash`.
- Port 8007 by default; the owner can change `HOST_PORT`. No `0.0.0.0` publish.

## Documentation

- `CLAUDE.md`: the canonical project guide for agents. Project, read-first list, commands,
  architecture and parity rule, module map, data/trash rules (including what permanent
  deletion guarantees), design profile pointer, security limits (no auth, LAN only),
  the four working rules, communication style.
- `AGENTS.md`: a symlink to `CLAUDE.md` so OpenCode and Claude Code read the same file. If
  symlinks are awkward, a one-line file that points to `CLAUDE.md`.
- `README.md`: what Whisper is, quick start (local and Docker), connecting Claude Code and
  opencode, MCP tool table, id/trash/backup behavior, the no-auth/no-TLS LAN-only warning
  and the scope of permanent deletion, development and test commands.
- `docs/superpowers/specs/2026-12-09-whisper-design.md`: this document.
- `docs/superpowers/plans/2026-12-09-whisper.md`: the implementation plan, written after
  approval.
- `design/whisper/`: the design profile and sketches.

## Testing strategy

Test-driven: each plan task starts with a failing test, then the smallest implementation,
then the full suite.

No Docker, no network, no running server:

- `pytest` with a temporary SQLite file per test; `DatabaseProxy` binds the test database.
  `conftest.py` provides `settings`, a fixed `clock`, `db`, `service` and `client`
  fixtures, as the configurator does.
- FastAPI `TestClient` for web routes and HTML fragments; `create_app(settings,
  clock=...)` is what the fixture builds, so timestamps and relative times are exact.
- MCP tools are methods on `Tools(service)`, called directly; one smoke test mounts the
  app and checks `/mcp` is reachable.
- Time-dependent trash tests use the fixed clock or pass `now` to `purge_expired`.

Test files:

- `test_ids.py`: alphabet, length, collisions, prefix resolution, ambiguous prefixes,
  too-short refs.
- `test_service.py`: create defaults, validation, get, list filters/search/order/pagination,
  update partial and clear, required version and conflict, delete/restore idempotence,
  purge rules, 48-hour boundary, empty trash, `extra` round-trip, UTC timestamps,
  non-ASCII search (`BLÅ` finds `blå`), `%`/`_` treated as literals, log lines without
  the body, and erasure: purge a note whose body holds a unique marker, then read the
  raw bytes of the database file and the `-wal` file and assert the marker is in neither.
- `test_web.py`: board render, create/update/delete/restore/purge/empty, inline errors,
  404, the conflict dialog keeping the draft, HTML escaping (a `<script>` body is text),
  URL linkification, health, OOB trash count, a state-changing POST with a foreign
  `Origin` is rejected while the app's own origin passes.
- `test_shell.py`: the page loads nothing from the internet, our CSS/JS carry the commit,
  the dialog takes focus itself, the toast is a popover (so it sits above the dialog), the
  copy fallback stays inside the dialog, and a waiting button gets the spinner class.
- `test_settings.py`: `Settings.from_env` defaults, overrides, and the missing-value
  error; the commit is passed through.
- `test_mcp.py`: tool registration and descriptions, every tool's happy path, `ToolError`
  messages, required `author_type`, a blind update without the current version fails,
  ambiguous id message.
- `test_parity.py`: the same scenario through the web adapter and the MCP adapter,
  comparing normalized results and error text, including a version conflict; plus a
  structural test that both adapters call the service (spy/monkeypatch) and expose the
  same operation set.
- `test_migrations.py`: fresh DB, version 2, idempotent re-run, failed migration rolls
  back, a version-1 database upgrades and backfills creations.
- `test_db.py`: pragmas (including `secure_delete`), the checkpoint after a purge, and
  the health check.
- `test_scripts.py`: the container script with fake `docker` and `git`: wildcard binds
  refused, build before replace, allowed hosts passed.
- `test_browser.py`: Chromium against a live server (edit, conflict, view, poll, search,
  trash). `TestClient` cannot see htmx's swaps, which is where the first implementation's
  dialog bugs hid. Optional `browser` dependency group; skipped without Chromium.

Commands:

```
uv run pytest
uv run pytest --cov=whisper --cov-report=term-missing
```

Coverage target: 90% on `service.py`, `ids.py`, `web/` and `mcp_server.py`;
`--cov-fail-under=85` once the suite is stable. The plan adds the gate after the first
full pass, not before.

## Security and limits

The authentication and transport decision is above. What remains is input and output
handling:

- Jinja autoescape; user text is never marked safe. URLs are linkified with Jinja's
  `urlize`; no Markdown or raw HTML.
- `extra` and `search_text` are stored but not rendered, so they cannot inject markup.
- Size limits: title 200, body 100,000, author name 80, serialized `extra` 10,000
  characters.
- The `Host` allowlist (all paths) and the `Origin`/`Host` check (state-changing web
  requests) are the only browser-side guards; they are not authentication and do not
  pretend to be.
- Permanently deleted notes are erased from the database and its WAL (see Trash). The
  guarantee stops at copies the owner makes and at the storage hardware; README states
  this.

## Decisions made in this revision

- `rapid-selector/configurator` is the reference for web mechanics: app factory with an
  injected clock, settings from the environment, one log format, vendored assets with
  commit cache-busting, the dialog shell, the toast as a popover, the copy fallback and
  the request spinner. `route-tools` remains the reference for the design profile and
  tokens.
- The package lives in `src/whisper/` and is installed by `uv sync`, following the Python
  Packaging User Guide's recommendation; `app/` at the repository root was rejected
  because its generic name and working-directory imports hide packaging mistakes.
- Timestamps are ISO 8601 UTC text, so no datetime is naive or ambiguous.
- The MCP streamable HTTP app is mounted at `/` last, which puts its own `/mcp` path at
  the URL `/mcp`; mounting it at `/mcp` would serve `/mcp/mcp`.
- Port 8007, overridable with `HOST_PORT`.
- The board shows up to 500 most recently updated notes, no pagination; search and id
  lookup reach older notes. Polling pauses while the tab is hidden.
- Plain text, optional title, `author_name` and `extra` included.
- `expected_version` is required on every update, so the anti-goal is testable.
- `search_text` uses Python `casefold`, so non-ASCII search works.
- Logs record the caller (`web`, `mcp:<name>`, `system`) as well as the note's author.
- A version conflict keeps the human's draft in the dialog and shows the latest note.
- No authentication and no TLS: the LAN is the trust boundary, stated in one section and
  repeated in README and `CLAUDE.md`.
- Permanent delete is a real `DELETE` plus `secure_delete=ON` and a WAL checkpoint, so the
  text leaves the database file and its WAL; the limit of that guarantee is written down.

## Order of work

1. Design profile and static sketches (route-tools tokens, configurator mechanics);
   owner reviews the look.
2. Project skeleton: app factory, settings, logging, clock, database, migrations, ids,
   schemas, errors.
3. Service and its tests (TDD).
4. Web adapter, templates and tests.
5. MCP adapter and tests.
6. Parity contract tests.
7. Container files, health check, run scripts, README and CLAUDE.md.
8. Full suite, coverage, local run, then the owner builds and smoke-tests the container on
   the host and works through Before production (backup) before the board holds anything
   worth keeping.

## Success criteria

- From a fresh clone, `uv sync` and `uv run pytest` pass without Docker or network.
- The GUI and MCP can each create, read, update, trash, restore and purge a note, with the
  same validation and error wording.
- A stale update from either surface is rejected with the same conflict message, and the
  human's draft stays in the dialog.
- Search finds `blå` when the note says `BLÅ`, and `%` matches only a literal `%`.
- A note created by an agent appears on the open board within 5 seconds.
- Deleting a note hides it from the board, shows it in the trash, restores it, and purges
  it after 48 hours.
- A permanently deleted note's text is absent from the database file and the WAL, proven
  by a test that reads their raw bytes.
- A container restart keeps every note.
- No page loads a stylesheet, script, font or icon from the internet; every asset comes
  from `/static`, and a test asserts it.
- A save closes the dialog and shows a toast above it, never behind the backdrop.
- `docker logs whisper` shows mutations and errors; `/health` answers.
- `CLAUDE.md` and `AGENTS.md` give the next agent everything needed to work in the repo.

## Before production

Open items that are deliberately outside this design. The implementation plan carries this
list as a final checklist so it cannot be forgotten:

- **Backup. Closed 2026-12-10.** Whisper provides `python -m whisper.backup` (an online
  SQLite backup to stdout); the owner's backup system runs it nightly, checks, rotates and
  stores the copies, and a restore was rehearsed. Permanent deletion still does not reach
  backups (see Trash), so the backup policy and the 48-hour trash have to be read together.
- Nothing else is open. Authentication and TLS are a decision, not a deferred item.
