# Whisper

Whisper is a shared note board for one person and the agents they work with. Humans use a
small, simple web page; agents use an MCP server; both see and change the same notes. The
page calls a note a whisper.
The look is calm and tool-like: one blue accent, Inter, a light theme only, English UI, no
emoji. The notes' colours are the only colourful thing on the page; everything around them
stays quiet.

## Colour

- `accent` is the only accent: the primary button ("Add whisper", "Save"), links, the focus
  ring, the selected colour swatch and the progress fill. Text on it is `on-accent`.
- The page is `surface-raised`; cards, the header and the dialog are `surface`. Text is
  `ink`, secondary text `ink-muted`.
- `line` is for dividers and card borders only. Control borders use `ink-muted`; focus
  rings use `accent`.
- The eight note colours are the only colourful thing: `note-default` (white), `note-yellow`,
  `note-green`, `note-blue`, `note-pink`, `note-purple`, `note-orange` and `note-grey`, each
  an accessible tint read with `ink` text. Notes store the token name, never the hex, so the
  palette can change without touching data.
- The activity graph's agents' columns use `accent`; its human columns
  use `chart-human` (`#8b5cf6`), a data colour used nowhere else. It is not a second
  accent: nothing tappable, no text and no state uses it. It measures 4.05:1 on
  `surface-raised` and 4.23:1 on `surface` (above the 3:1 graphics need), and differs from
  `accent` in lightness (1.58:1), so agents and humans stay apart without colour vision. The
  key's words ("Agents", "Human") carry the meaning too.
- Author badges are neutral: `ink-muted` on `surface-raised`. They carry text ("Human",
  "Agent", plus the agent's name), so colour is never the only signal.
- Green, amber and red are one feedback scale and mean the same everywhere: `success-text`
  on `success-tint` for saved, restored or copied; `warning-text` on `warning-tint` for a
  warning that does not block (a version conflict); `error-text` on `error-tint` for errors.
  They are used for nothing else.
- Every text pair used is at least 4.5:1: `ink` on `surface`, `surface-raised` and every
  note tint; `ink-muted` text only on `surface` and `surface-raised` (4.83:1 and 4.63:1).
  Card meta, ids and trash meta switch to `ink` on a tinted note, because `ink-muted` on the
  tints measures 3.96–4.47:1, below AA. The white default note counts as `surface`.

## Type

Inter (SIL Open Font License), one family, vendored with the app. Headings are large and
confident: the page title is 24 px/30 px at weight 700, a card's title 16 px/22 px at 600.
Body text is 15 px/22 px; meta, badges and help are 13 px/18 px at 500. Note ids use `mono`.
Numbers that line up (counts, times) use tabular figures.

## Layout

Bootstrap 5 provides the grid and base components; the tokens and a small `app.css` override
its look. The page is a centred container (about 1120 px) with 16 px gutters. The header is
one row: the logo and wordmark on the left (on phones the logo alone, with the word kept for
screen readers, so the search keeps its room), the trash link on the right. On the board
page the title row holds the title on the left and the activity graph on the right, centred
vertically; on narrow screens the graph wraps below the title, as wide as the page allows up
to 540 px. The board's cards sit in CSS columns, 1/2/3/4 by width, with `break-inside:
avoid` so a card is never split; cards have 16 px padding, 12 px gaps and `radius-lg`.
Sections are `space-6` apart. The composer sits above the grid and outside the polled
region, so a refresh cannot wipe what the human is typing.

## Focus and targets

Focus is a 2 px `accent` ring with a 2 px offset, on every control, link and card action.
Anything tappable is at least 44 px in both directions, except card actions under a mouse; text fields are 44 px tall.
Icon-only buttons carry an accessible label. With a mouse, everything clickable shows the
hand cursor and a hover state; touch screens get no hover state. Card actions (copy, edit,
delete) appear on hover and on keyboard focus, over the end of the card's first line, so a
title gets the full width, and at 32 px so that they leave its middle free; on touch screens they are always visible, in their own space. A
whisper without a title shows only its text; a button "Open whisper" appears on keyboard focus.

## Copy

Sentence case everywhere: "Add whisper", "Delete forever", "Empty trash". Buttons say what they
do, with a verb and its object when it is not obvious. Dates are relative ("2 hours ago")
with the absolute time in the `title`. Ids are shown in `mono` with a copy button. The empty
states are fixed: "No whispers yet. Write one above, or connect an agent to `/mcp`." and "The
trash is empty." No emoji.

## Deliberately absent

No dark mode, no gradients, and no shadows beyond the dialog. No icons loaded from a
network, no second accent, no colour that is not a token here.

## Files

- `tokens.json`: every token with its value.
- `tokens.css`: the same tokens as CSS custom properties, for the app and the sketches.
- The logo is `src/whisper/static/favicon.svg`: a white note with a folded corner and a
  speech-bubble tail on an `accent` tile, with two `accent` text lines and the fold in
  `note-blue`. It is the favicon and the header logo. `apple-touch-icon.png` (180 px) is the
  same drawing rendered with square corners, since iOS rounds them itself; render it again
  from the SVG when the logo changes.
- `sketches/`: static mockups, one HTML file per screen, plus `app.css` with their styles.
  Open any `.html` file in a browser; they need no server and no network.
