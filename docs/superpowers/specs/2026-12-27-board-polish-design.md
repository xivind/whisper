# Board polish: design

Approved by the owner on 2026-12-27. Follows `2026-12-26-small-improvements-design.md`.

## Naming

What a person reads says "whisper", not "note": headings, buttons, labels, toasts, counts,
questions and error texts. The error texts are shared, so agents see them too (parity).
MCP tool names and fields, URLs, code and the database keep "note": renaming the tools would
break connected agents. The descriptions of `create_note` and `list_notes` say that a note is
called a whisper on the web page.

**Later the same day** the owner chose to rename the MCP tools as well, and `NoteOut` to
`WhisperOut`, so agents see one word too. Agents fetch the tool names when they connect, so
only sessions already open need a restart. Code, URLs and the database keep "note".

## Board

- **Copy whisper** (was "Copy text") copies the title, an empty line and the text; or only the
  one there is. It is always offered, at the left end of the read dialog's buttons, and as an
  icon with edit and delete on the board's cards. The button by the id still copies the id.
- **Card icons** lie over the end of the first line on hover or focus, so titles get the full
  width. They are 32 px there: three of 44 px would cover the middle of a title, and a click
  meant to open it would copy instead. Where there is no hover they always show and keep their own space.
- **No title, no title:** a whisper without a title shows only its text, on cards, in the read
  dialog, in the trash and in the conflict view. A button "Open whisper", visible on keyboard
  focus, replaces the title as the way to open it without a mouse.
- **Links** in a whisper open in a new tab.
- **Titles** are not underlined on hover.
- **Composer:** headed "New whisper"; the text placeholder is "Write a whisper (for yourself or
  for the agents)". The labels Title and Note are only for screen readers; their space stays.
  The edit dialog keeps visible labels, Title and Text, as it has no placeholders.

## README

- Screenshot and diagram name no products: "Coding harness A" and "Coding harness B". The setup
  text still does, as its commands are specific.
- Diagram: "Home network" holds you, the agents and the container. The container holds the web
  page, the MCP server and a box "Whisper" with SQLite inside. Under the agents: "Instructions
  for using Whisper". The backup stays dashed and outside.

## Approaches considered

- Icons in the card's bottom row: never cover the title, but put two copy icons side by side.
- Renaming everything, tools included: consistent, but breaks every connected agent.
