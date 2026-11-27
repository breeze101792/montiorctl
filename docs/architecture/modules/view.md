# MOD-0005 — view

**Purpose.** Turn a `ScreenState` into the exact lines of one frame, or the same
frame without colour. **Must not:** read the clock, touch the device, read the
terminal, or print.

- Dependencies: `types` only.
- State: none. Pure function of its arguments.
- Visibility: internal; called by `tui`, parsed by the golden-frame tests.

## PROVIDES

```
def render(state: ScreenState, cols: int, rows: int,
           color: bool = True) -> list[str]
```

| Field | Content |
| --- | --- |
| Purpose | Produce a complete frame, one string per terminal row |
| Parameters | `state`: immutable snapshot; `cols`/`rows`: terminal size; `color`: emit ANSI or not |
| Returns | exactly `rows` strings when `rows >= MIN_ROWS`, otherwise one line |
| Preconditions | `cols >= 1`, `rows >= 1` |
| Postconditions | every line is at most `cols` characters after escape removal; no line contains a newline; the only escape sequences are the colour resets and the style codes |
| Side effects | none |
| Context | any; reentrant; allocation only |
| Timing | O(rows × cols), well under 1 ms |

## Layout rules (pure)

| Rule | Detail |
| --- | --- |
| Frame | border, header line, body, footer line; uses `┌ ┐ └ ┘ ─ │ ├ ┤` (UTF-8) |
| Minimum | `MIN_COLS = 60`, `MIN_ROWS = 16`; below either, return the single `TOO_SMALL` line |
| Header | `_header` renders the identity on the left and the badge at the right border; it holds no page labels and reads no page or menu state |
| Footer | `_keys` composes one zone on row `rows−1`: one leading space, a gap, then the hint right-aligned to the last inner column (`cols − 2`), with no trailing space |
| Gap | `(cols − 2) − 1 − len(hint)` spaces, never fewer than one; a hint that would leave no gap is not drawn |
| Hint by width | 80 columns and above: the full hint; 72..79: the short hint where one exists (settings, input), otherwise the same hint; 60..71: no hint, the footer row is one leading space and blanks |
| Degrade | `_DEGRADE_COLS = 72` on the total frame width. At `cols < _DEGRADE_COLS` the input rows drop the role column and `_keys` draws the footer with no hint. At 72 columns and above the role column is rendered and every hint shown fits: at 72 columns the widest is `settings` at 36 characters, so `1 + 1 + 36 = 38 <= 70` inner |
| Truncation | text is cut with `…` at the last fitting column; never wraps inside a row |
| Page | `_body` tests `state.page is MENU` first, then `PANEL_OFF`, reconnect `BUSY` and `NO_MONITOR`, then dispatches on `state.page` to the input, info, settings or help body. The `MENU` test comes first because `m` works in `NO_MONITOR`: the menu page shows its own body with the `[x]` badge, never the no-monitor remedy. `_hint` follows the same order, with the menu-page row between the `BUSY` row and the no-monitor row |
| Menu | `state.page is MENU` makes `_body` render the menu body: blank, `  MENU`, blank, one row per `types.MENU_PAGES` entry as `   {cursor} {label}`, then blanks. `label` is `page.name.lower()`, the cursor is `_CURSOR` on the row at `state.menu_row` and a space on the other three, and no other page is rendered underneath. `_hint` returns the menu hint. The page adds no phase and no badge |
| Confirm | `state.confirm_power` replaces the input `LAST` text with `power off the panel?  y confirm; any other key cancels` and drops the timestamp; the hint becomes `y confirm  any other key cancels` |
| Panel off | `state.phase is PANEL_OFF` replaces the body with the off text and the reconnect remedy, and the hint becomes `r reconnect  q quit`; badges are `[off]` or `[?]` only |
| Reconnect busy | `state.phase is BUSY` with `busy_action == "reconnect"` renders the body `  reconnecting…` and the hint `q quit` |
| Busy hint | `_hint` tests `state.phase is BUSY` before any page check, so every busy frame — the info first fetch, help, settings, the input list and the reconnect — shows `q quit`; the footer has no page marker to keep |
| Help | the help body is six two-column key rows, with `m` in place of the removed `tab` row |

## Footer strings (owned here)

`_keys` draws the leading space, then `gap` spaces, then the hint, padded to `cols − 2`. `_hint` tests
`cols < _DEGRADE_COLS` first and returns no hint; then it runs the states below
in this order, and the first match wins. The thirteen footer states are:

| State | Hint |
| --- | --- |
| confirm | `y confirm  any other key cancels` |
| panel off | `r reconnect  q quit` |
| busy, any page, including reconnect and the info first fetch | `q quit` |
| page `MENU` | `j/k move  enter open  esc/m back  q quit` |
| no monitor, any other page | `m menu  r retry  q quit` |
| info, cached bundle | `m menu  r refresh  q quit` |
| help | `m menu  esc back  q quit` |
| settings, 80 and above | `m menu  j/k row  h/l set  enter apply  q quit` |
| settings, 72..79 | `m menu  j/k row  enter apply  q quit` |
| input, `auto:on`, 80 and above | `m menu  enter switch  o off  a auto:on  q quit` |
| input, `auto:off`, 80 and above | `m menu  enter switch  o off  a auto:off  q quit` |
| input, 72..79 | `m menu  enter switch  o off  q quit` |
| any page, 60..71 | none; one leading space and blanks |

`PANEL_OFF` and `BUSY` are phase checks above every page check, so a busy info,
help, settings or menu page shows `q quit` and never `m menu`, `r refresh`,
`esc back` or `r retry`. The confirm row sits above them because it cannot
coexist with `PANEL_OFF` or `BUSY`. The menu-page row sits above the page rows
because the menu page's keys are fixed whatever phase is underneath, and it
cannot coincide with `PANEL_OFF` or `BUSY` either, because `m` is consumed there.
The no-monitor row comes before the four page rows because in `NO_MONITOR` the
body is the remedy on every page, so hint and behaviour match it everywhere.

The confirm hint is 32 characters, menu 40, panel off 19, info 25, help 24,
settings 45/36, no monitor 23, busy 6, input 46/47/35. The strings are chosen by
`cols`, never by ellipsis. They live in the `_keys` constant block;
`src/monitorctl/view.py` defines `_FULL_KEYS_ON`, `_FULL_KEYS_OFF`,
`_INPUT_SHORT_KEYS`, `_INFO_KEYS`, `_HELP_KEYS`, `_SETTINGS_KEYS`,
`_SETTINGS_SHORT_KEYS`, `_NO_MONITOR_KEYS`, `_BUSY_KEYS`, `_CONFIRM_KEYS`,
`_PANEL_OFF_KEYS`, `_MENU_PAGE_KEYS` and `_HELP_ROWS`. The 72..79 input band uses
one string, because the `a auto` group is omitted there. `_keys` receives `cols`
(equal to `inner + 2`) so it can see the 80-column band. `_hint` returns the
empty hint when `cols < _DEGRADE_COLS` before anything else, so the input hint is
only reached at 72 columns and above; it returns the 80-column string when
`cols >= 80` and the 72..79 string otherwise. `_HELP_ROWS` has six rows.

The menu rows come from `types.MENU_PAGES`, read by `_body`'s `MENU` branch; the
renderer holds no separate label table, and `MENU` is not in `MENU_PAGES`, so the
menu never lists itself. `_CURSOR` is `▸`; the rows use the same three-space
prefix and cursor column as the input rows, so a label starts in inner column 6.

## Colour

`color=False` must produce the identical characters with every escape removed —
a test asserts that by stripping `\x1b\[[0-9;]*m` from both renderings.

| Token | SGR | Use |
| --- | --- | --- |
| accent | 36 | selection cursor and selected row name; menu-page cursor row label and its `▸` |
| active | 32 | the row currently on screen, `[ok]` |
| busy | 33 | `[..]` badge, indeterminate and rejected status lines |
| error | 31 | `[x]` badge for `NO_MONITOR` and ordinary error statuses only, no-monitor body |
| muted | 90 | `[off]` badge, menu-page non-cursor labels, hint, secondary detail, `LAST` label |
| reset | 0 | after every styled span |

No token marks the active page. The body's page title names the page, and on the
menu page colour follows the cursor only: the cursor row takes 36, the other
three labels 90, and no row is styled to say "you are here".

## REQUIRES

| From | What |
| --- | --- |
| `types.ScreenState`, `types.MonitorInfo`, `types.InputSource`, `types.PowerMode` | the snapshot |
| `types.INPUT_ROWS` | the three input rows with their labels and roles |
| `types.Phase` | including `PANEL_OFF` |
| `types.Page` | the five page values, `MENU` included |
| `types.MENU_PAGES` | the four menu rows in order, and `menu_row` as their index |

## OWNS

The frame geometry, the degrade thresholds, the palette, the hint table, the
menu-page row layout and the help body text.

## INVARIANTS

| # | Invariant |
| --- | --- |
| 1 | `len(render(...)) == rows` for `rows >= MIN_ROWS` |
| 2 | No rendered line exceeds `cols` visible characters |
| 3 | `render(state, c, r, False)` == `strip_ansi(render(state, c, r, True))` |
| 4 | Rendering never mutates `state` and never raises for any state |
| 5 | A drawn frame's footer is one leading space, a gap of at least one, and the hint ending in the last inner column with no trailing space — or, below 72 columns, one leading space and blanks. No page indicator is drawn anywhere |
| 6 | `state.page is MENU` renders the four `MENU_PAGES` rows with exactly one `▸` at `menu_row`, the menu hint, the phase's badge, and no page body underneath |

## ERRORS

None. Every state, including a partial one (`monitor=None`, `active=None`), has
a rendering.

## CONCURRENCY

Pure; may be called from any thread.

## RESOURCES

One list of `rows` strings per call.

## VERIFICATION

| Clause | Method | Test |
| --- | --- | --- |
| Frame geometry at three sizes | golden frames | T-2001 |
| Degrade thresholds | golden frames at 99, 72, 60 columns | T-2002 |
| `TOO_SMALL` below 60×16 | unit | T-2003 |
| Colour and no-colour equality | render both, strip | T-2004 |
| Every state renders | table over six phases, two outcome statuses, confirm, reconnect busy, menu page, and help | T-2005 |
| Frames match the mockup, all thirteen | parse `pre.frame` from `docs/ui/mockup/index.html` | T-2006 |
| Menu-page frame matches `features/tui.md` byte for byte | golden frame, compare all twenty lines | T-2006 |
| Info page matches its frame | parse the ninth block | T-3006 |
| No mutation of the state | compare frozen fixtures before and after | T-2007 |
| Power confirm and panel-off frames | golden frames | T-6014 |
| Reconnect-busy frame and body | golden frame | T-6022 |
| Footer composition and gaps at 72..79 and 60..71 columns | exact strings, no ellipsis | T-6023 |
