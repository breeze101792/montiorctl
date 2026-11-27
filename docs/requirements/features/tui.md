# Feature — interactive TUI

Covers REQ-TUI. Scripting stays on the CLI (`features/switch.md`,
`features/query.md`); this is the interactive front end.

## Shape

One window, keyboard driven, like `hubctl` in `smartusbhub`: alternate screen, a
bordered frame, a selection cursor, a status line, no mouse. The header carries
the identity and the state badge and nothing else. The footer carries the key
hint and nothing else. Pages are reached through a menu page, which is a page of
the app in its own right.

```
┌ monitorctl ──────────────────────────────────────────────────────────────────┐
│ Dell U2725QE · 6GBQPF4                                                  [ok] │
├──────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  INPUT                                                                       │
│                                                                              │
│     DP   DisplayPort-1   0x0f   active, this desktop   ●                     │
│   ▸ HDMI HDMI-1          0x11   no host                                      │
│     TB4  Thunderbolt 4   0x19   the other PC                                 │
│                                                                              │
│  LAST   switched to tb (0x19)                                      11:42:07  │
│                                                                              │
│                                                                              │
│                                                                              │
│                                                                              │
│                                                                              │
│                                                                              │
├──────────────────────────────────────────────────────────────────────────────┤
│                                m menu  enter switch  o off  a auto:on  q quit│
└──────────────────────────────────────────────────────────────────────────────┘
```

This is the input page at 80×20 with `auto:on`. The byte-exact hint strings are
in "Footer" below; `ui/tui.md` holds the byte-exact glyphs, columns and colours,
and the mockup is the golden reference.

## Pages and menu

Four destination pages: **input**, **info**, **settings**, **help**. `menu` is a
fifth value of the `Page` enum and a real page — it has its own body, its own
cursor and its own footer hint. The four destinations are the only rows the menu
page lists; `menu` is never a row of its own list.

`m` on any of the four pages opens the menu page. The menu page lists the four
destinations in the fixed order input, info, settings, help; one row carries the
cursor. `j`/`k` and the up/down arrows move the cursor, `enter` opens the
destination under the cursor, `esc` and `m` return to the page the menu was opened
from, and `q` quits. Every other key is consumed by the menu page and reaches
nothing below it.

No page indicator is drawn anywhere outside the menu page: the header carries no
page label and the footer carries no page label. A page is identified by its
body.

| Page | Purpose | Writes |
| --- | --- | --- |
| input | pick and switch the active input; power the panel off | yes, on `enter`, and after `o` then `y` |
| info | panel identity, link facts, feature values | no |
| settings | brightness, contrast, volume | yes, on `enter` |
| help | the key list | no |
| menu | open one of the four destinations | no, ever |

### Menu page body

Blank, `  MENU`, blank, then one row per destination in menu order, then blanks.
A row is three spaces, the cursor (`▸` on exactly one row, a space on the
others), one space, and the label in lower case. At 80×20 with the cursor on
`input`, after `m` from the input page:

```
┌ monitorctl ──────────────────────────────────────────────────────────────────┐
│ Dell U2725QE · 6GBQPF4                                                  [ok] │
├──────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  MENU                                                                        │
│                                                                              │
│   ▸ input                                                                    │
│     info                                                                     │
│     settings                                                                 │
│     help                                                                     │
│                                                                              │
│                                                                              │
│                                                                              │
│                                                                              │
│                                                                              │
│                                                                              │
│                                                                              │
├──────────────────────────────────────────────────────────────────────────────┤
│                                      j/k move  enter open  esc/m back  q quit│
└──────────────────────────────────────────────────────────────────────────────┘
```

The row order, the labels and the single cursor are fixed here. `ui/tui.md`
fixes the exact columns, the marker glyph and the colours; its mockup is the
golden reference, and the frame above is the default those values produce. The
body fits at 60 columns unchanged, so width changes nothing on this page except
the footer hint.

The origin page is not marked separately: the cursor is seeded to its row, and
that is the only marking. Colour follows the cursor, not the state — the cursor
row and its marker take the accent colour, the other three labels are muted, and
no row is highlighted to say "you are here".

## Keys

| Key | Effect |
| --- | --- |
| `m` | on a destination page: open the menu page; on the menu page: return to the page the menu was opened from |
| `j` / `Down` | menu page: cursor down, clamped; input: selection down, wrapping; settings: next row |
| `k` / `Up` | menu page: cursor up, clamped; input: selection up, wrapping; settings: previous row |
| `Enter` | menu page: open the destination under the cursor; input: switch to the selection; settings: apply pending values |
| `esc` | menu page: return to the page the menu was opened from; input or `PANEL_OFF`: quit; info, settings, help: return to the previous page; while an action runs: quit when idle; while confirming: cancel |
| `?` | open the help page, remembering where it came from |
| `r` | input or info: re-read; settings: revert pending edits; `PANEL_OFF`, or `NO_MONITOR`: reconnect (busy until it finishes) |
| `a` | toggle automatic refresh; input page only, shown as `a auto:on` / `a auto:off` |
| `o` | input page `READY`: open the power-off confirm; ignored elsewhere; an ordinary decoded character |
| `y` | only while the power-off confirm is open: write Off (`features/power.md`); an ordinary decoded character |
| any other key while confirming | cancel the prompt; the key has no other effect; `Ctrl-C` still quits now |
| `h` / `l`, left/right | settings: adjust the selected value by 5, clamped; menu page: no effect |
| `q` | quit; while confirming it cancels (a second press quits); while an action runs it sets "quit when idle"; on the menu page it quits at once |
| `Ctrl-C` | quit immediately |

`tab`, `shift+tab` and `1`..`4` no longer decode: pressing them does nothing on
every page and in every phase. `m` is the only key that opens the menu page.
`o`, `y` and `m` are ordinary decoded characters matched by the loop, not escape
sequences.

`Enter` is debounced 0.4 s per key so a held key cannot start a second action
while the first is in flight. `Enter` on the menu page only changes the page, and
it arms a 1.5 s guard: the destination page ignores `Enter` until the guard
expires, so a held key cannot switch the input or apply a setting as soon as the
page opens. Any other key clears the guard at once, so pressing `j` or `h` then
`Enter` is never delayed.

## Key routing

The router takes the first matching row. It consumes every decoded key; no key
reaches the terminal or a page below the router.

| Order | State | Keys and effect |
| --- | --- | --- |
| 1 | always | `Ctrl-C` quits now |
| 2 | power-off confirm open | `y` starts one Off write; every other key cancels the prompt and is consumed, `q`, `esc` and `m` included; `Ctrl-C` was handled at 1 |
| 3 | page `MENU` | `q` quits now; `esc` and `m` return to `previous_page`; `j`/`Down` and `k`/`Up` move the cursor, clamped; `enter` opens `MENU_PAGES[menu_row]`; every other key is consumed with no effect |
| 4 | always | `q` quits, or sets quit-when-idle while busy; `esc` sets quit-when-idle while busy, else quits from input or `PANEL_OFF`, else returns to the previous page |
| 5 | `PANEL_OFF` | `r` queues one reconnect; every other key is consumed and ignored, `m` included |
| 6 | `BUSY` | every key is consumed and ignored, `m` included; `q`, `esc` and `Ctrl-C` were handled above |
| 7 | `NO_MONITOR` | `m` opens the menu page; `r` queues one reconnect and a failure stays `NO_MONITOR`; every other key is consumed |
| 8 | page dispatch | `m` opens the menu page; then the page keys in the table above |

Row 3 is the whole menu-page contract. Nothing on the menu page reaches a page
action and nothing on it calls `ops`: the four destinations have no key handler
while the menu page is current. `q` and `Ctrl-C` quit; `esc` and `m` return;
`j`, `k`, `Down`, `Up` and `enter` act on the menu only.

`m` is consumed and has no menu effect in three states: while the confirm is open
(row 2, the prompt cancels and the key is consumed), in `BUSY` (row 6) and in
`PANEL_OFF` (row 5 of the key table). The menu therefore opens only from `LOADING`, `READY` or
`NO_MONITOR`, on any of the four destination pages.

Row 7 exists so that `NO_MONITOR` shows and honours one remedy on every page:
`r` queues the same reconnect the input page does, and the hint is the same.
Without it, `r` on the info page would try an info fetch while no display
answers, and `r` on the settings page would revert edits.

## Menu page state

`ScreenState.menu_row` is the cursor. It is an `int` index into `MENU_PAGES`,
the constant tuple `(INPUT, INFO, SETTINGS, HELP)`, so its valid range is
`0 .. len(MENU_PAGES) - 1` and its seed is the row of the page the menu was
opened from:

- `m` on page P: `page = MENU`, `previous_page = P`, `menu_row = MENU_PAGES.index(P)`.
- `j`/`Down`: `menu_row = min(menu_row + 1, len(MENU_PAGES) - 1)`.
- `k`/`Up`: `menu_row = max(menu_row - 1, 0)`.
- `enter`: `page = MENU_PAGES[menu_row]`; `previous_page` is unchanged and still
  holds the origin.
- `esc` or `m`: `page = previous_page`; `previous_page` is unchanged.

`menu_row` is meaningful only while `page is MENU`. Leaving the menu leaves the
value where it is; the next open re-seeds it from the current page, so a stale
row is never read. Opening the menu starts no action and queues no `ops` call.

`previous_page` never holds `Page.MENU`. While the menu page is shown it holds
the origin page, and `esc`/`m` return to exactly that page. Two consequences, both
intended:

- After `esc`/`m` the origin page has `previous_page` equal to itself, so a
  second `esc` follows that page's own rule: it quits from input, and goes back
  from info, settings or help. The menu round trip consumes the back step.
- After `enter` on a destination D other than input, `esc` on D returns to the
  origin. On input, `esc` quits. The ordinary back path then swaps the pair, so
  D becomes `previous_page` and the two pages alternate; `MENU` still never
  appears.

## States

| State | Header badge | Body |
| --- | --- | --- |
| `LOADING` | `[..]` dim | input list skeleton, `reading…` |
| `READY` | `[ok]` green | the list, active row marked |
| `BUSY` | `[..]` yellow, what is running | the list, input blocked except `q` |
| `NO_MONITOR` | `[x]` red | `no display answered` plus the remedy |
| `PANEL_OFF` | `[off]` muted, or `[?]` yellow | `panel off` plus `press r to reconnect` |
| `TOO_SMALL` | — | one line: `terminal too small (60x16 minimum)` |

The menu page adds no phase and no badge. A menu-page frame carries the badge of
the phase underneath it: `[ok]` on `READY`, `[x]` on `NO_MONITOR`, `[..]` on
`LOADING`. The golden-frame set gains one frame: the menu page with the cursor
on `input`.

Switch and settings outcomes are status lines on `READY`, not phases:
`rejected` (`[!]`, `monitor shows …`) and `indeterminate` (`[?]`, `write sent;
could not verify`). The list stays usable after both, because the fix is usually
another switch. An off success, an off no-op, or an off indeterminate with no
observed value enters `PANEL_OFF`: the panel is off, dark, or unreadable, so there
is nothing to poll and no page to change to until `r` reconnects. An off
indeterminate whose read showed a live panel stays on `READY` with the
indeterminate status line; apart from the no-op, a readable panel is never
`PANEL_OFF`.

While `r` reconnects from `PANEL_OFF`, the phase is `BUSY` with
`busy_action:"reconnect"`: badge `[..]`, body `reconnecting…`, footer hint
`q quit`. Success clears the cached `info`, returns to `READY`, and sets the
status `reconnected to <input> (0xNN)`. Failure returns to `PANEL_OFF` with
`still no answer` and the badge `[?]`. `PANEL_OFF` has exactly two badges,
`[off]` and `[?]`.

## Behaviour

- The loop never blocks. Every DDC operation runs on a worker thread and the
  result arrives on a queue; the frame is redrawn on a 100 ms tick.
- An operation is never cancelled. A switch takes 2–4 s; killing it mid-write
  would leave the panel in an unknown state for no benefit.
- Automatic refresh reads the input every `--poll-interval` seconds (default 5).
  It runs on the input page only. It pauses while an action runs, in
  `NO_MONITOR`, while the power-off confirm is open, and for the whole of
  `PANEL_OFF`.
- The menu page is not the input page, so automatic refresh never runs while it
  is shown. Opening the menu page clears the poll deadline. Returning to the
  input page restarts the interval from the return, so the first refresh is one
  full interval after returning. Returning to info, settings or help schedules
  no poll.
- The info page's first-visit fetch starts only when the info page becomes the
  current page in `READY`: in practice `enter` on the `info` row of the menu
  page, or `esc` returning to an info page whose bundle was cleared. The menu
  page never starts it — while `page is MENU` no fetch is due, and the fetch
  starts on the tick after `enter` makes info current. The settings page uses
  the same bundle and starts the same fetch when it is opened from the menu.
- Every action reuses the same `ops` code as the CLI, so the TUI inherits the
  lock, the deadline, the retry policy and the outcomes unchanged.
- The TUI takes the lock per action, not for the session, so a CLI call is never
  blocked for as long as the window is open.
- Colours are ANSI and only on a TTY; `--no-color`, `NO_COLOR` and `TERM=dumb`
  disable them, leaving the same frame in plain text.

## Header

Row 2 carries the identity on the left and the badge on the right, with nothing
else. At 80 columns:

```
│ Dell U2725QE · 6GBQPF4                                                  [ok] │
```

## Footer

The footer is one line inside the border and carries one thing: the key hint,
right-aligned to the last inner column with no trailing space. There is one
leading space after the left border, then a gap of spaces, then the hint.

At `cols` columns the inner width is `cols − 2` and the gap is exactly
`(cols − 2) − 1 − len(hint)` spaces. The gap is never smaller than one: a hint
that would leave no gap is not drawn. The hint never wraps and never ends in a
space. Between `key action` groups inside the hint: two spaces.

At 80 columns the inner width is 78, so the input page at `auto:on` renders:

```
│                                m menu  enter switch  o off  a auto:on  q quit│
```

That is one leading space, a 31-space gap and the 46-character hint
(`1 + 31 + 46 = 78`). At `auto:off` the gap is 30. On the menu page it is:

```
│                                      j/k move  enter open  esc/m back  q quit│
```

The hint is chosen by the first matching row. Strings are fixed here:

| # | Condition | Hint | Length | Gap at 80 |
| --- | --- | --- | --- | --- |
| 1 | power-off confirm open | `y confirm  any other key cancels` | 32 | 45 |
| 2 | `PANEL_OFF` | `r reconnect  q quit` | 19 | 58 |
| 3 | `BUSY`, any page | `q quit` | 6 | 71 |
| 4 | `LOADING`, any page | `m menu  q quit` | 14 | 63 |
| 5 | the menu page | `j/k move  enter open  esc/m back  q quit` | 40 | 37 |
| 6 | `NO_MONITOR`, any page | `m menu  r retry  q quit` | 23 | 54 |
| 7 | page info | `m menu  r refresh  q quit` | 25 | 52 |
| 8 | page help | `m menu  esc back  q quit` | 24 | 53 |
| 9 | page settings, 80 columns and above | `m menu  j/k row  h/l set  enter apply  q quit` | 45 | 32 |
| 10 | page settings, 72..79 columns | `m menu  j/k row  enter apply  q quit` | 36 | 40 (at 79) |
| 11 | page input, `auto:on`, 80 columns and above | `m menu  enter switch  o off  a auto:on  q quit` | 46 | 31 |
| 12 | page input, `auto:off`, 80 columns and above | `m menu  enter switch  o off  a auto:off  q quit` | 47 | 30 |
| 13 | page input, 72..79 columns | `m menu  enter switch  o off  q quit` | 35 | 41 (at 79) |
| 14 | any page, 60..71 columns | none; the footer row is blank apart from its leading space | 0 | — |

Rows are tested top to bottom and the first match wins. The old one-row-per-frame
table is gone: the rows above are the page × phase set plus the three width
variants, and a frame reads its hint from its state, not from its number. Rows 1
to 3 are state checks that come before every page check, so a busy frame always
shows `q quit` whatever page sits underneath: the info page's first fetch, the
help page, the reconnect and every other `BUSY` state. No `BUSY` frame
advertises `m menu`, `r refresh` or `r retry`. Row 4 is the start-up read: `m`
opens the menu page there, the page keys do not act yet, so only those two keys
are named. Row 5 sits above the page rows because the menu page's keys are fixed
whatever phase is underneath. Row 6 comes before the four page rows because in
`NO_MONITOR` the body is the remedy on every page, so the hint and the `r`
behaviour match it everywhere. Rows 7 to 13 are the page rows.

`PANEL_OFF` and `BUSY` show no `m menu` hint because the menu does not open in
those phases.

## Sizing

| Terminal | Behaviour |
| --- | --- |
| ≥ 80 columns (≥ 16 rows) | the full hint |
| 72 … 79 columns | the short hint where the table offers one; confirm, menu, panel-off, busy, info, help, no-monitor and the settings/input short forms are width-independent and fit |
| 60 … 71 columns | no hint; the footer row is blank |
| < 60 columns or < 16 rows | `TOO_SMALL` line only |

The hint is dropped below 72 columns. No part of the footer survives at that
width, so the footer row is one leading space and blanks. `TOO_SMALL` draws no
frame, so no footer. At 72 columns the input page still shows the role column;
below 72 the role column is dropped with the hint.

## Out of scope for the TUI

| Item | Why |
| --- | --- |
| Mouse | Keyboard-only matches `hubctl` and keeps the renderer pure |
| Brightness and settings beyond the settings page | The request is input switching and power-off; brightness stays out |
| Standby in the TUI | One destructive key; `off --standby` is for scripts |
| Editing monitor identity | `--serial` covers it; a text editor inside a TUI is a new subsystem |
| Multiple monitors in one page | One target; `detect` in the CLI lists the rest |
| A page indicator outside the menu page | The header names the monitor, the body names the page; a persistent label is the shape the user rejected |
