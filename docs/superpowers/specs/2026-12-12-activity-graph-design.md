# Activity graph — design

Status: approved in conversation on 2026-12-12 (mockup choice A2); this document awaits
the owner's review.
Mockups: the "Whisper activity graph" design canvas, artboards A2 (desktop) and "A1 on a
phone" (layout; the colour is A2's).

## Intent

A small graph on the board page, in the empty space to the right of "Notes / One shared
board for you and your agents.", that shows at a glance who is using the board and whether
it is being kept tidy: notes created and notes deleted per day over the last 30 days, split
into agents and human.

## Goals

- One mirrored column chart: one column per day for the last 30 days, ending today. Notes
  created rise above a centre line; notes deleted hang below it.
- Each column is stacked by author: agents next to the centre line, human outside them.
- Totals for the 30 days beside the chart: "Created N" level with the upper half,
  "Deleted N" level with the lower half.
- The history survives purges: a note purged after 48 hours, or deleted forever, still
  counts on the days it was created and deleted.
- Existing databases are upgraded in place; new databases start with the same schema and an
  empty history.
- Agents can read the same numbers through MCP (the parity rule).

## Non-goals

- No other ranges, filters, zoom or clicking through to notes.
- No counts for edits, restores, purges or emptying the trash.
- The graph does not follow the search box; it always shows the whole board.
- No chart library and no JavaScript for the chart.

## Anti-goals

- The history must not weaken permanent delete: it holds no note content and no note id.
- It must not make the board's poll slower or reset focus and text selection.
- It must not add a second accent or make the page louder than the notes.

## Approaches

- **Mirrored columns (chosen).** Daily counts here are mostly 0 to 3; columns stay readable
  at that size, and up or down already says created or deleted.
- Four trend lines (the owner's first idea, mockup B): jagged and hard to read in a
  header-sized space with sparse counts. Dropped by the owner after comparing.
- Pastel green and red columns with outlines: tried and rejected by the owner; the shades
  of red were confusing.
- Human in a purple as strong as the blue (A1): rejected for A2, because blue and purple of
  the same lightness merge for people with red-weak colour vision.

For the data:

- **An activity log table (chosen).** One row per creation or deletion. Purged notes leave
  no row in `notes`, so 30 days of history cannot be derived from `notes`.
- Deriving counts from `notes.created_at` and `deleted_at`: loses everything purged after
  48 hours. Rejected.

## What counts

- **Created:** every successful `create_note`, on both surfaces, counted by the note's
  `author_type` (an MCP caller may declare `human`).
- **Deleted:** a note moved to the trash. A delete from the web page counts as `human`; a
  delete through MCP counts as `agent`. Deleting a note that is already in the trash
  (the existing idempotent path) records nothing.
- Restoring a note does not remove its deletion. Purge, empty trash and the automatic
  48-hour purge record nothing.
- Days are calendar days in the display time zone (`TZ`, `Settings.tz`), the same zone the
  page uses for times. "The last 30 days" is today and the 29 days before it.

## Data

New table `activity`, added by migration step 2 (`SCHEMA_VERSION = 2`):

```sql
CREATE TABLE "activity" ("id" INTEGER NOT NULL PRIMARY KEY, "at" TEXT NOT NULL,
  "kind" TEXT NOT NULL, "author_type" TEXT NOT NULL)
CREATE INDEX "activity_at" ON "activity" ("at")
```

- `at` is UTC in the same format `UTCDateTime` stores; `kind` is `created` or `deleted`;
  `author_type` is `agent` or `human`.
- The step is frozen SQL like step 1 and never reads the live models.
- Backfill, in the same step: one `created` row per existing note (live or in the trash),
  with the note's `created_at` and `author_type`. No `deleted` rows are backfilled, because
  nobody knows who deleted the notes already in the trash. On a fresh database `notes` is
  empty, so the same step creates an empty history.
- The event row is written in the same transaction as the note change it records.
- Rows are never pruned: they are a few bytes each. (Builder's note: if the owner later
  wants pruning, it belongs in the purge loop.)
- A peewee model `Activity` in `models.py`; only the service touches it.

## Service

`Service.get_activity()` returns the last 30 days, oldest first, as a list of DTOs, one per day
including days with no activity:

```
ActivityDay: day (date), created_agent, created_human, deleted_agent, deleted_human (int)
```

The service gets the display time zone at construction (`Service(clock, tz)`), so both
adapters get the same days. `create_note` and `delete_note` write the event rows.
`delete_note` takes an explicit `by` (`human` from the web, `agent` from MCP) rather than
parsing `actor`. The method is named like the tool, so the parity test's operation set
still matches.

## MCP

One new tool, `get_activity`, no arguments, described as "Notes created and deleted per day
over the last 30 days, split into agents and humans." It returns the list of `ActivityDay`.
It goes into `TOOL_NAMES`, `TOOL_DESCRIPTIONS` and the parity tests' operation set.

## Web

- A partial `_activity.html`, rendered on the board page only (not the trash page), in the
  title row: the title block on the left, the chart on the right, both centred vertically.
  When the row is too narrow for both (phones, narrow tablets), the chart wraps below the
  title, as wide as the page allows up to its 540 px.
- Above the chart: "Activity, last 30 days" on the left, the key on the right ("Agents",
  "Human", each with a 10 px square swatch). Below it: the first day's date ("13 Nov") on the
  left and "Today" on the right.
- The chart is inline SVG rendered by Jinja: a 1 px `ink` centre line, columns about 62 % of
  each day's slot, `rx` 1.5, stacked agents first. About 420 × 112 px on desktop; on a phone
  it fills the width at about 64 px tall. It is `role="img"` with an `aria-label` that gives
  the totals.
- Scale: the tallest half of the 30 days fills its half of the chart; the scale never goes
  below 4 notes, so a single note does not draw a full-height column (my call).
- Each day's column carries an SVG `<title>`, such as "12 Dec: 3 created (2 agents,
  1 human), 1 deleted (1 human)", which browsers show on hover (my call; drop it if
  unwanted).
- An empty history draws the centre line, "Created 0" and "Deleted 0", and no columns.
- Live updates: the chart sits outside `#boardRegion`, so it is swapped out-of-band
  (`hx-swap-oob`) whenever the grid renders, like `#trashCount`. The poll's fingerprint
  includes the activity data and today's date, so the chart changes when an agent writes and
  at midnight, and the poll still answers 204 while nothing changed.

## Design profile

- New token `chart-human`: `#8b5cf6`. Agents' columns use `accent` (`#1d4ed8`).
- Added to `tokens.json`, `tokens.css`, and the `:root` block in `app.css`.
- `design/whisper/README.md`, Colour: `chart-human` is a data colour for the activity
  graph's human columns and is used nowhere else; it is not a second accent. Contrast:
  4.05:1 on `surface-raised`, 4.23:1 on `surface` (above the 3:1 for graphics); it differs
  from `accent` in lightness (1.58:1), so agents and humans stay apart without colour vision.
  The key's words carry the meaning as well. "Deliberately absent" keeps "no second accent".
- Layout section: the title row holds the activity graph on the board page.
- The board sketch in `design/whisper/sketches/` gets the graph (builder may copy markup
  from the canvas).

## Tests

Test-first, in the existing files:

- `test_migrations.py`: fresh database at version 2 with an empty `activity`; a version-1
  database with notes upgrades to 2 and backfills one `created` row per note with its
  `author_type`; step 2 independent of the live models.
- `test_service.py`: create and delete record rows; deleting a trashed note records nothing;
  restore and purge record nothing; `get_activity()` returns 30 days, zeros included, cut in the
  display time zone (a creation at 23:30 UTC lands on the next day in `Europe/Oslo`); the
  purge leaves the history intact; erasure tests still pass.
- `test_web.py`: the board shows the chart and totals; the poll answers 204 while nothing
  changed and re-renders (with the out-of-band chart) after a creation; the trash page has
  no chart.
- `test_mcp.py` and `test_parity.py`: `get_activity` registered, described, and returning
  the same days as the service; same operation set on both surfaces.
- `test_browser.py`: the chart sits beside the title on a wide viewport and below it on a
  phone viewport, inside the page width.

## Documentation

`CLAUDE.md` (module map, data rules, test list), the main design spec (data model, service
API, MCP surface, web surface) and the README's tool list describe the new table, method,
tool and graph.

## Left to the builder

Template structure, class names and CSS; the exact SVG geometry.
