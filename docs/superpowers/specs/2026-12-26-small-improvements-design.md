# Small improvements: design

Status: approved by the owner on 2026-12-26.
Source: Whisper note `zx3aj2`.

## Intent

Remove small daily frictions on the board, give a newcomer a README that shows what Whisper
is and how to connect an agent, and write down who does what in this repo.

## Goals

1. A note can have only a title.
2. Clicking a card's text opens the note, as clicking its title does.
3. The read dialog can copy the note's text.
4. The README has a screenshot, a diagram and the text for a user's own `CLAUDE.md`.
5. `CLAUDE.md` says how the owner, the reviewer and the builder share the work.

## Non-goals

- Editing from the read dialog: its Edit button already exists.
- Sharing Claude's memory between machines (note `zqvtjx`): discussed after this.
- No database migration, no new dependency, no new route or MCP tool.

## Behaviour

### Title-only notes

- A note needs a title or a body; whitespace alone counts as neither. A blank body is stored
  as `""`.
- The rule holds on both surfaces, for create and update. An update is checked against the
  note as it would be after the save, so clearing one is fine while the other remains.
- Error text, everywhere: `A note needs a title or some text.` It replaces
  `A note needs some text.` A refused save keeps the draft, as today.
- MCP: `body` becomes optional in `create_note`; in `update_note`, `body=""` clears it and
  leaving it out still means unchanged. The tool descriptions say so.
- The composer and the edit dialog no longer mark the text as required.
- A card or dialog without a body shows no empty text area.

### Click the text to open

- Applies to cards on the board and in the trash.
- A link in the text still opens the link. Dragging to select text does not open the note; a
  double-click does, because its first click opens it.
- The title stays the keyboard and screen-reader way in; the text adds no second tab stop.

### Copy the text

- The read dialog gets a "Copy text" button with the copy icon, also for notes in the trash.
- It copies the body exactly as stored, without the title. Without a body there is no button.
- It uses the existing copy code, which also works over plain http on the LAN.
- The confirmation is visible. Today Bootstrap's own style hides every toast on the board;
  that is fixed here, for all of them. Over an open note the toast can be closed too, and on
  a phone it sits at the top, clear of the dialog's buttons.

### README

- A screenshot of the board near the top, made from a local run with invented notes: the
  repository is public. Stored in `docs/images/`.
- A diagram near the top, as a hand-written SVG in `docs/images/how-it-works.svg`, modelled
  on the one in another of the owner's READMEs: boxes grouped by where they run, one
  colour per role, short labels, a title and description for screen readers, and a plain
  paragraph under it that says the same in words.
  - Left, "Home network": "You" (in a browser) and "Agents" (Claude Code, opencode).
  - Middle, "Whisper, one container": "Web page" and "MCP server", both leading to "One
    service" (all the rules), which leads to "SQLite" (all notes).
  - Right, dashed because it is the owner's to set up: "Your backup", from SQLite.
  - Whisper's own look: light, Inter with system fallbacks, colours from `tokens.json`. It
    has its own background, so it also reads well in GitHub's dark mode.
- Under "Connecting an agent": the text to paste into `~/.claude/CLAUDE.md`, copied from the
  note. The note's last paragraph is for an agent doing the setup, so it stands outside
  that text.
- The MCP commands are already there and stay.

## CLAUDE.md

The model is the guide in another of the owner's repos, cut down to Whisper's size. The
facts already in the file stay. New text:

> Two roles appear below. **The builder** is the agent that implements a plan, task by task.
> **The reviewer** is a stronger model that designs and plans with the owner and reviews the
> result. If you were given a plan to implement, you are the builder.
>
> ## Who does what
>
> - **The owner** decides, approves designs and plans, checks the result on the real host,
>   merges and pushes.
> - **The reviewer** writes the design and the plan, reviews the build, and builds the front
>   end itself: templates, CSS, JavaScript and the routes that render them.
> - **The builder** builds everything below the front end from the plan.
> - **Small changes skip the handover.** The reviewer builds them whole when writing a plan
>   for the builder would cost more than the work. The owner still approves the design.
> - A plan says *what* and *how to check it*: exact names, signatures, texts and tests. The
>   builder writes *how*.
> - The reviewer commits documents on `main`. Code goes on a branch, whoever writes it.
>
> ## How the builder works
>
> - Start the branch named in the plan from `main` as pushed. Never commit to `main`, never
>   push, never merge.
> - Follow the plan in order, test first, one commit per task. The full test run passes
>   before every commit.
> - Never delete, skip or weaken a test to make the run pass.
> - Exact texts are exact, character for character.
> - If the plan is unclear, contradicts itself or this file, or fails in a way it does not
>   cover: write it in the plan's progress log and stop. Do not work around it.
> - After each task, log what was done, the commit, the test result and any deviation, in at
>   most 15 lines.
> - HTML tests do not prove a screen. For a change the browser shows, log "Needs a browser
>   check:" and what to look at.

Not taken over: the numbered hard rules (Whisper's equivalents already stand under Security,
Data and trash rules, and the parity rule), the single check command with linting and strict
types (Whisper has none; adding it is a separate decision), and a roadmap.

## Approaches

- **The diagram.** Chosen: a hand-written SVG, which can look like Whisper and needs no
  tool. Rejected: Mermaid, which GitHub draws in its own style with little control of layout.
- **Where the title-or-text rule lives.** Chosen: the schema checks a new note, and the
  service checks an update, since only it knows the stored note. Rejected: checking in each
  adapter, which breaks the parity rule.
- **How the text opens the note.** Chosen: a small click handler that presses the title's
  button, ignoring links and selected text. Rejected: wrapping the text in a button, which
  cannot hold links and makes selecting text hard.
- **The working method.** Chosen: a short section in `CLAUDE.md`, which every agent reads.
  Rejected: a separate method document, too much for a project this size.

## Done when

- Tests cover the rule on create and update through both surfaces, with the same error text.
- Browser tests cover: click on text opens, click on a link does not, selecting text does
  not, copy gives the exact body, and its confirmation is visible.
- The original design spec, `CLAUDE.md` and the README match the new behaviour.
- The owner has looked at the board on the host.

## Who builds

The reviewer builds all of it, on a branch: it is mostly front end and documents.
