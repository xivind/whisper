# Activity graph Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A 30-day mirrored column chart of notes created and deleted, by agents and humans,
beside the board's title, backed by an activity log table and readable through MCP.

**Architecture:** Migration step 2 adds an `activity` table (no note content) and backfills
creations. The service writes a row in the same transaction as each create and each move to
the trash, and `Service.get_activity()` buckets the last 30 days in the display time zone.
The web renders the chart as server-side SVG from geometry computed in Python, swapped
out-of-band with the grid; MCP exposes `get_activity`.

**Tech Stack:** Python, FastAPI, Jinja, htmx, Peewee/SQLite, MCP server; pytest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-12-activity-graph-design.md`

## Global Constraints

- Adapters never import Peewee models; the service is the only DB reader and writer.
- Every operation exists on both surfaces with the same DTO and error text.
- The activity table holds no title, body or note id.
- Agents' columns use `accent` `#1d4ed8`; human columns use the new token `chart-human` `#8b5cf6`.
- Copy: "Activity, last 30 days", "Agents", "Human", "Created N", "Deleted N", "Today". Sentence case, no emoji.
- Anything tappable stays at least 44 px; the chart has no tappable parts.
- The board's staggered CSS columns (`.note-grid`) stay exactly as they are; this work does not touch card order or layout.
- Tests run with `uv run pytest`; browser tests with
  `WHISPER_CHROMIUM=$HOME/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome uv run --group browser pytest tests/test_browser.py`.

## Review Focus

1. The window's edges: an event exactly 30 local days ago is outside; one at 00:00 today local is inside. (Task 2)
2. Local midnight: an event at 23:30 UTC lands on the next day in `Europe/Oslo`. Bucketing converts each row's `at` to a local date, so DST needs no special case. (Task 2)
3. A burst day (40 creations in one day) keeps every column inside its half of the chart. (Task 4)
4. A search is active while the poll re-renders: the chart still counts the whole board. (Task 4)
5. Deleting a note that is already in the trash (two tabs) records nothing. (Task 2)

---

### Task 1: Migration step 2 and the Activity model

**Files:**
- Modify: `src/whisper/migrations.py`, `src/whisper/models.py`
- Test: `tests/test_migrations.py`

**Interfaces:**
- Produces: table `activity(id INTEGER PK, at TEXT, kind TEXT, author_type TEXT)` with index
  `activity_at`; `SCHEMA_VERSION = 2`; model `Activity` (`id` AutoField, `at = UTCDateTime(index=True)`,
  `kind = TextField()`, `author_type = TextField()`, table_name `"activity"`).

- [ ] **Step 1: Write the failing tests** in `tests/test_migrations.py`:
  - rename `test_fresh_database_is_at_version_1` to `test_fresh_database_is_at_version_2`: `SCHEMA_VERSION == 2`, version row is 2, `Activity.table_exists()`, `Activity.select().count() == 0`.
  - `test_migrate_is_idempotent`: version 2.
  - `test_a_failing_step_rolls_back`: patch `SCHEMA_VERSION` to 3 and `STEPS` to `(*migrations.STEPS[:2], step3)`; version stays 2.
  - `test_version_1_upgrades_and_backfills_creations(tmp_path)`: open a raw `SqliteDatabase`, run `migrations.NOTES_V1`, create `schema_migrations` with version 1, insert two notes (one `agent`, one `human`, one of them with `deleted_at` set); then `open_database(path)`; assert version 2 and `[(a.at, a.kind, a.author_type) for a in Activity.select().order_by(Activity.at)]` equals the two notes' `created_at`, `"created"`, `author_type`.
  - `test_step_two_does_not_depend_on_the_live_model`: like the step-1 test, patch `Activity.create_table` to raise.
- [ ] **Step 2: Run** `uv run pytest tests/test_migrations.py -q`. Expected: FAIL (`Activity` not importable).
- [ ] **Step 3: Implement** frozen `ACTIVITY_V2` SQL (spec, Data) and `_create_activity(migrator)`, which runs it and then
  `INSERT INTO "activity" ("at","kind","author_type") SELECT "created_at",'created',"author_type" FROM "notes"`;
  append to `STEPS`; set `SCHEMA_VERSION = 2`; add the `Activity` model.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: add the activity table, backfilled from existing notes`.

### Task 2: The service records activity and answers get_activity

**Files:**
- Modify: `src/whisper/service.py`, `src/whisper/schemas.py`, `src/whisper/main.py`,
  `src/whisper/web/routes.py`, `src/whisper/mcp_server.py` (delete call only)
- Test: `tests/test_service.py`; update `delete_note` callers in `tests/`

**Interfaces:**
- Consumes: `Activity` (Task 1).
- Produces:
  - `schemas.ActivityDay(BaseModel)`: `day: date`, `created_agent: int`, `created_human: int`, `deleted_agent: int`, `deleted_human: int`.
  - `Service(clock: Clock = utcnow, tz: str = "UTC")`; `create_app` passes `settings.tz`.
  - `Service.delete_note(ref, *, actor: str, by: AuthorType | str) -> NoteOut`. Web passes `by=AuthorType.human`, MCP `by=AuthorType.agent`.
  - `Service.get_activity() -> list[ActivityDay]`: exactly 30 entries, oldest first, last one is today in `tz`.
  - `ACTIVITY_DAYS = 30` in `service.py`.

- [ ] **Step 1: Update callers.** Every `delete_note(..., actor="web")` in `tests/` gains `by="human"`; run `uv run pytest -q` and expect failures only from the unknown `by` argument.
- [ ] **Step 2: Write the failing tests** in `tests/test_service.py` (use `FIXED_NOW` 2026-12-10 12:00 UTC):
  - `test_create_records_activity_by_author_type`: one agent and one human note; `get_activity()[-1]` has `created_agent == 1`, `created_human == 1`.
  - `test_delete_records_who_deleted`: delete with `by="agent"`; today's `deleted_agent == 1`, `deleted_human == 0`.
  - `test_deleting_a_trashed_note_records_nothing`: delete twice; `deleted_human == 1`.
  - `test_restore_and_purge_record_nothing_and_keep_history`: create, delete, restore, delete, `purge_note`, `empty_trash`, `purge_expired`; today's row is `created_human == 1`, `deleted_human == 2`.
  - `test_get_activity_covers_30_days_with_zeros`: `len == 30`, `days[0].day == date(2026, 11, 11)`, `days[-1].day == date(2026, 12, 10)`, all counts 0 on an empty database.
  - `test_get_activity_window_edges`: a creation at `FIXED_NOW - 30 days` is not counted; one at 2026-12-10 00:00 UTC counts on the last day.
  - `test_get_activity_cuts_days_in_the_display_time_zone(db, clock)`: `Service(clock, tz="Europe/Oslo")`, clock set to 2026-12-09 23:30 UTC, create a note, then advance the clock 12 hours; the note counts on `date(2026, 12, 10)`.
  - `test_activity_holds_no_note_content`: after create and delete, the `activity` table's columns are exactly `id, at, kind, author_type`.
- [ ] **Step 3: Run** `uv run pytest tests/test_service.py -q`. Expected: FAIL.
- [ ] **Step 4: Implement.** `create_note` inserts `Activity(at=now, kind="created", author_type=...)` inside its existing `atomic()`; `delete_note` wraps the update and the `Activity(kind="deleted", author_type=AuthorType(by).value)` insert in one `atomic()`, only when the note was not already trashed. `get_activity` selects rows with `at >= ` the UTC instant of local midnight 29 days before today, converts each `at` to a local date, and counts into the 30 days.
- [ ] **Step 5: Run** `uv run pytest -q`. Expected: all pass, the erasure tests included.
- [ ] **Step 6: Commit** `feat: record creations and deletions and count them per day`.

### Task 3: MCP tool get_activity

**Files:**
- Modify: `src/whisper/mcp_server.py`
- Test: `tests/test_mcp.py`, `tests/test_parity.py`

**Interfaces:**
- Consumes: `Service.get_activity()`, `ActivityDay` (Task 2).
- Produces: `Tools.get_activity() -> list[ActivityDay]`; `"get_activity"` in `TOOL_NAMES`; description exactly
  `"Notes created and deleted per day over the last 30 days, split into agents and humans."`

- [ ] **Step 1: Write the failing tests:** `test_mcp.py` `test_get_activity_returns_30_days` (create via `make`, delete via the tool; last day has `created_agent == 1`, `deleted_agent == 1`); the registration/description tests include the new tool; `test_parity.py` `test_activity_is_the_same_on_both_surfaces` (create through the web form and through MCP, `Tools(web_service).get_activity() == web_service.get_activity()`). The operation-set test already requires `TOOL_NAMES == service ops - {purge_expired, count_trash}`.
- [ ] **Step 2: Run** `uv run pytest tests/test_mcp.py tests/test_parity.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the tool, with the same `DomainError`/`ValidationError` wrapping as the others.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: get_activity over MCP`.

### Task 4: The chart on the board page

**Files:**
- Create: `src/whisper/web/activity.py`, `src/whisper/templates/_activity.html`
- Modify: `src/whisper/web/routes.py`, `src/whisper/templates/board.html`, `src/whisper/templates/_grid.html`, `src/whisper/static/app.css`, `src/whisper/templating.py` (only if a filter is needed)
- Test: `tests/test_web.py`, `tests/test_browser.py`, new `tests/test_activity_chart.py`

**Interfaces:**
- Consumes: `Service.get_activity()` (Task 2).
- Produces:
  - `activity.chart(days: list[ActivityDay]) -> Chart`, a dataclass with `width = 420`, `height = 112`, `mid`, `bars: list[Bar]`, `created: int`, `deleted: int`, `first_label: str` (`"%-d %b"` of `days[0].day`, e.g. `"11 Nov"`), `label: str` (the `aria-label`), `day_titles: list[str]`.
  - `Bar`: `x, y, w, h: float`, `who: Literal["agent", "human"]`, `day: int` (index for its `<title>`).
  - Geometry: slot = 420 / 30, column width = round(slot × 0.62); unit = (mid − 4) / max(peak, 4), where peak is the largest single-day created or deleted total; agents stacked next to the line; 1 px gap between segments.
  - Day title: `"12 Dec: 3 created (2 agents, 1 human), 1 deleted (1 human)"`; a zero part is left out of the brackets; a day with nothing is `"12 Dec: nothing"`.
  - `board_values` gains `activity: Chart`; the fingerprint adds the counts of all 30 days and `days[-1].day`.
  - Element `<figure id="activity">`; `_grid.html` emits it with `hx-swap-oob="true"` wherever it already emits `#trashCount`.
  - CSS: `--chart-human: #8b5cf6` in `:root`; `.bar-agent { fill: var(--accent) }`, `.bar-human { fill: var(--chart-human) }`; the title row is a wrapping flex row with `align-items: center` and `justify-content: space-between`; the figure is `width: 540px` max and full width when wrapped; the SVG has a `viewBox` and `width: 100%`.

- [ ] **Step 1: Write the failing tests.**
  - `test_activity_chart.py`: `test_empty_history_draws_no_bars` (zeros: `bars == []`, totals 0); `test_a_burst_day_stays_inside_its_half` (one day with 40 agent creations and 3 human deletions: every created bar has `y >= 0` and `y + h <= mid`, every deleted bar has `y >= mid` and `y + h <= height`); `test_one_note_does_not_fill_the_half` (one creation: its bar is about (mid − 4) / 4 tall); `test_agents_sit_next_to_the_line`; `test_day_titles` (the exact strings above).
  - `test_web.py`: `test_the_board_shows_the_activity_chart` (has `id="activity"`, "Activity, last 30 days", "Created 1" after one creation); `test_the_poll_redraws_the_chart_after_a_change` (204 with the current `fp`; after an MCP-side creation the response carries `id="activity"` with `hx-swap-oob`); `test_the_chart_ignores_the_search` (`/notes?q=zzz` still shows "Created 2"); `test_the_trash_page_has_no_chart`.
  - `test_browser.py`: `test_the_chart_sits_beside_the_title_on_desktop` (viewport 1300 wide: the figure's top is above the title's bottom and its left is right of the title's right; the title is vertically centred within 2 px of the figure's centre) and `test_the_chart_moves_below_the_title_on_a_phone` (viewport 390: figure top below the title's bottom; figure right ≤ viewport width).
- [ ] **Step 2: Run** `uv run pytest tests/test_activity_chart.py tests/test_web.py -q` and the browser tests. Expected: FAIL.
- [ ] **Step 3: Implement** `activity.py`, `_activity.html` (header line with title and key, the totals beside the SVG in a two-column grid, the dates row under the SVG: first label left, "Today" right; one `<g>` per day with its `<title>`), the routes and templates, and the CSS.
- [ ] **Step 4: Run** `uv run pytest -q` and the browser tests. Expected: all pass.
- [ ] **Step 5: Look at it.** Screenshot the board at 1300 and 390 wide with seeded activity and compare with canvas A2; fix what differs.
- [ ] **Step 6: Commit** `feat: activity graph beside the board's title`.

### Task 5: Design profile and documentation

**Files:**
- Modify: `design/whisper/tokens.json`, `design/whisper/tokens.css`, `design/whisper/README.md`, `design/whisper/sketches/board.html`, `design/whisper/sketches/app.css`, `CLAUDE.md`, `docs/superpowers/specs/2026-12-09-whisper-design.md`, `README.md`

- [ ] **Step 1:** Add `"chart-human": "#8b5cf6"` to `tokens.json` and `--chart-human` to `tokens.css`. README, Colour: a bullet saying `chart-human` is a data colour for the activity graph's human columns only, not an accent; agents' columns use `accent`; the contrast figures 4.05:1 on `surface-raised`, 4.23:1 on `surface`, 1.58:1 against `accent`. Layout: the title row holds the activity graph on the board page.
- [ ] **Step 2:** Add the graph to the board sketch (static SVG, same markup as the template's output).
- [ ] **Step 3:** `CLAUDE.md`: module map (`web/activity.py`, `_activity.html`), data rules (the activity table, what counts, no content), test list (`test_activity_chart.py` and the new cases). Main spec: data model, service API, MCP surface, web surface. `README.md`: `get_activity` in the tools table.
- [ ] **Step 4: Run** `uv run pytest -q` (the shell tests check `app.css` and tokens stay in step if they do). Expected: all pass.
- [ ] **Step 5: Commit** `docs: the activity graph in the design profile, spec and guides`.
