# TUI screen

UI-TUI-001. Five pages, keyboard driven, alternate screen: **input**, **info**,
**settings**, **help**, and the **menu page**. The footer carries one thing: the
key hint, right-aligned to the last inner column. No page indicator is drawn
anywhere; a page is identified by its body, and the menu page lists the four
destinations. The renderer is pure (`architecture/modules/view.md`), so
every frame below is byte-exact: the golden tests compare `view.render()` against
the `pre.frame` blocks in `mockup/index.html`.

The mockup carries **13 frames**, in this order:

| # | Frame | Badge |
| --- | --- | --- |
| 1 | input, ready, cursor on HDMI, DP on screen | `[ok]` |
| 2 | menu page, cursor on input | `[ok]` |
| 3 | input, power-off confirm | `[ok]` |
| 4 | input, switch in flight | `[..]` |
| 5 | input, rejected | `[!]` |
| 6 | input, indeterminate | `[?]` |
| 7 | input, no monitor | `[x]` |
| 8 | panel off | `[off]` |
| 9 | info, ready | `[ok]` |
| 10 | info, first visit, fetched on the worker | `[..]` |
| 11 | settings, no pending changes | `[ok]` |
| 12 | settings, two pending edits | `[ok]` |
| 13 | help | `[ok]` |

The reconnect-in-flight frame and the `TOO_SMALL` line are specified here and
proved by T-6022 and T-2003 rather than by a mockup block.

## Layout

Frame 1 at 80 × 20. Inner width is 78 on every row.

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

| Row(s) | Content |
| --- | --- |
| 1 | `┌ monitorctl ` then `─` to `┐` |
| 2 | identity left, badge right, nothing between |
| 3 | `├─…─┤` |
| 4 … `rows−3` | page body, padded with blanks |
| `rows−2` | `├─…─┤` |
| `rows−1` | footer: one leading space, then the hint right-aligned to the last inner column |
| `rows` | `└─…─┘` |

The body is the only page identifier. Row 2 names the monitor and the phase and
nothing else; row `rows−1` names the keys and nothing else.

## Header

Row 2 carries the identity on the left and the badge on the right. It carries no
page label and no menu. At 80 columns:

```
│ Dell U2725QE · 6GBQPF4                                                  [ok] │
```

The identity is ` Dell U2725QE · 6GBQPF4` (leading and separating spaces
included). The badge sits at the right border with exactly one space after it,
so the row ends `[ok] │`. The gap between identity and badge is spaces; when the
identity does not fit it is truncated with `…` at the last column that leaves the
badge intact.

## Footer

The footer is one line inside the border, on row `rows−1`, and it has one zone:
the key hint.

```
 [one leading space][gap ≥ 1][hint, ending in the last inner column]
```

- One leading space after the left border.
- A gap of spaces, never fewer than one.
- The hint, ending in the last inner column with no trailing space.
- Between `key action` groups inside the hint: two spaces. The hint never wraps
  and never ends in a space.

At `cols` columns the inner width is `cols − 2` and the gap is exactly
`(cols − 2) − 1 − len(hint)` spaces. The gap is never smaller than one: a hint
that would leave no gap is not drawn.

At 80 columns the inner width is 78, so the input page at `auto:on` renders:

```
│                                m menu  enter switch  o off  a auto:on  q quit│
```

That is one leading space, a 31-space gap and the 46-character hint
(`1 + 31 + 46 = 78`). At `auto:off` the gap is 30. On the menu page it is:

```
│                                      j/k move  enter open  esc/m back  q quit│
```

### Hint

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

Rows are tested top to bottom and the first match wins. Rows 1 to 3 are state
checks that come before every page check, so a busy frame always shows `q quit`
whatever page sits underneath: the info page's first fetch, the help page, the
settings page, the reconnect and every other `BUSY` state. No `BUSY` frame
advertises `m menu`, `r refresh` or `r retry`. Row 4 sits above the page rows
because the menu page's keys are fixed whatever phase is underneath. Row 5 comes
before the four page rows because in `NO_MONITOR` the body is the remedy on every
page, so the hint and the `r` behaviour match it everywhere. Rows 6 to 12 are the
page rows. Row 13 drops the hint on every page.

`PANEL_OFF` and `BUSY` show no `m menu` hint because the menu does not open in
those phases. The confirm row has no `m menu` group either: `m` cancels the
prompt like any other key. Only pages that can open the menu page advertise it.

## Menu page

`m` opens the menu page from input, info, settings or help. It is consumed in
`BUSY`, in `PANEL_OFF` and while the power-off confirm is open. Frame 2 is the
page at 80 × 20 with the cursor on `input`, opened from the input page:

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

Row format: `   {cursor} {label}` — three spaces, the cursor, one space, the
label in lower case. The cursor is `▸` on exactly one row and a space on the
other three. The rows are the four destinations in the fixed order `input`,
`info`, `settings`, `help`; `menu` is never a row, so the page never lists
itself. Labels start in inner column 6, the same column as the input names; the
cursor sits in inner column 4.

Above the rows: blank, `  MENU`, blank. Below `help`: blanks, so the body is the
same height as every other page and the footer never moves.

The cursor is seeded to the row of the page the menu was opened from
(`MENU_PAGES.index(page)`), so `m` from settings opens with the cursor on
`settings`. `j`/`k` and the up/down arrows move it, clamped at `input` and
`help`; it never wraps. `enter` opens the destination under the cursor, `esc` and
`m` return to the page the menu was opened from, and `q` quits. Every other key
is consumed with no effect. The page starts no action and queues no `ops` call.

The menu page adds no phase and no badge: the frame carries the badge of the
phase underneath it — `[ok]` on `READY`, `[x]` on `NO_MONITOR`, `[..]` on
`LOADING`. In `NO_MONITOR` the page still shows its four rows and its footer, not
the remedy: `m` opens it from every destination page, so the menu body wins over
the no-monitor body while `page is MENU`.

The footer is `j/k move  enter open  esc/m back  q quit` from 72 columns up. The
body fits at 60 columns unchanged, so width changes nothing on this page except
the footer.

Colour follows the cursor, not the state: the cursor row's label and its `▸`
take the accent (36), the other three labels are muted (90), and `  MENU` is a
page title in the terminal default like `  INPUT`. No row is styled to mark
the origin page — the seeded cursor is the only marking.

## Frames

Every frame has the row-2 header of "Header" above. Only the body and the footer
change between states. Frame 1 is quoted in "Layout" and frame 2 in "Menu page";
the rest are described below. Each frame's footer is the hint its state selects:

| # | Frame | Footer hint | Gap at 80 |
| --- | --- | --- | --- |
| 1 | input, ready, `auto:on` | `m menu  enter switch  o off  a auto:on  q quit` | 31 |
| 2 | menu page | `j/k move  enter open  esc/m back  q quit` | 37 |
| 3 | confirm | `y confirm  any other key cancels` | 45 |
| 4 | busy | `q quit` | 71 |
| 5 | rejected, input `auto:on` | `m menu  enter switch  o off  a auto:on  q quit` | 31 |
| 6 | indeterminate, input `auto:on` | `m menu  enter switch  o off  a auto:on  q quit` | 31 |
| 7 | no monitor | `m menu  r retry  q quit` | 54 |
| 8 | panel off | `r reconnect  q quit` | 58 |
| 9 | info | `m menu  r refresh  q quit` | 52 |
| 10 | info first visit (busy) | `q quit` | 71 |
| 11 | settings | `m menu  j/k row  h/l set  enter apply  q quit` | 32 |
| 12 | settings, two pending | `m menu  j/k row  h/l set  enter apply  q quit` | 32 |
| 13 | help | `m menu  esc back  q quit` | 53 |

### INPUT — ready (frame 1)

Body, rows 4 onward: blank, `  INPUT`, blank, the three input rows, blank,
`  LAST   <status>` with `HH:MM:SS` two columns from the right border. The footer
follows row 10 or 11 of the hint table and shows `a auto:on` or `a auto:off` to
match `auto`. The list is always visible, the cursor is independent of the active
mark, and the `LAST` line reports what happened.

### INPUT — power-off confirm (frame 3)

`o` opens this prompt; no DDC call has happened yet. The `LAST` line becomes
`  LAST   power off the panel?  y confirm; any other key cancels` with no
timestamp, and the footer becomes `y confirm  any other key cancels`. Any key
other than `y` cancels and is consumed, so `q` needs a second press to quit and
`m` cancels instead of opening the menu page. `Ctrl-C` still quits immediately.

### INPUT — busy (frame 4)

The list and the selection stay; the cursor sits on the row being switched to and
`LAST` reads `switching to tb…` (for `o`, `turning off…`). The footer shrinks to
`q quit`, the only key that still works — `esc` sets quit-when-idle and `m` is
ignored.

### INPUT — rejected and indeterminate (frames 5, 6)

Status lines on `READY`, not phases: the list stays usable and the footer is the
ordinary input footer for the current `auto` state. Badges are `[!]` and `[?]`.
In frame 5 the mark has moved to HDMI and `LAST` reads
`monitor shows hdmi (0x11), requested tb (0x19)`; in frame 6 the cursor is on DP
and `LAST` reads `write sent; could not verify`.

### INPUT — no monitor (frame 7)

The list is replaced by the remedy; the identity line stays. The body is blank,
`  no display answered on any DDC bus`, blank,
`  check the cable and power, or run:  monitorctl detect`, blank,
`  a panel asleep on the other host needs the OSD joystick`, then blanks. Footer
`m menu  r retry  q quit`, badge `[x]`. Auto refresh stops here; `r` retries and
`m` still opens the menu page.

### PANEL OFF (frame 8)

Entered only for an off success, an off no-op, or an off indeterminate where no
observed value came back. Badge `[off]` or `[?]`; footer `r reconnect  q quit`.
The body is blank, the off line, blank, the reconnect line, blanks.

| Result | First line | Badge |
| --- | --- | --- |
| off verified or no-op | `panel off` | `[off]` |
| off, genuine silence | `panel off (sent, not verified)` | `[off]` |
| off indeterminate, no observed value | `panel may be off (unverified)` | `[?]` |
| reconnect failed | `still no answer` | `[?]` |

`PANEL_OFF` uses exactly two badges: `[off]` and `[?]`. There is no `[x]`
variant. `NO_MONITOR` keeps `[x]`; it is a different phase.

### INPUT — reconnect in flight

While `r` runs, the phase is `BUSY` with `busy_action:"reconnect"` and
`PANEL_OFF` remembered as the return phase: badge `[..]`, body `  reconnecting…`,
footer `q quit`. Success clears the cached `info`, returns to the input page at
`READY`, and sets the status `reconnected to dp (0x0f)`. Failure returns to
`PANEL_OFF` with `still no answer` and badge `[?]`.

### INFO (frames 9, 10)

Read-only bundle, fetched on first visit, on `r`, and after a switch or
reconnect; cached between visits. Once the bundle is cached the footer is
`m menu  r refresh  q quit` (frame 9). While the first fetch runs the body is
`  reading panel and features…`, the badge is `[..]` and the phase is `BUSY`, so
the footer is `q quit`, not the info hint (frame 10). The same rule applies to a
refresh or a switch started from another page: any page under `BUSY` shows
`q quit`.

| Block | Fields | Source |
| --- | --- | --- |
| PANEL | manufacturer, product code, manufacture year and week, EDID version, size in cm, MCCS version | EDID from sysfs; MCCS from the capabilities string |
| LINK | DRM connector, I2C bus path, connector status, DPMS state, preferred mode, advertised feature count | sysfs; `ddcutil detect`; capabilities |
| FEATURES | brightness `0x10`, contrast `0x12`, volume `0x62` as `current / max`, power mode `0xd6` as a name | VCP reads |

### SETTINGS (frames 11, 12)

Edits are local until `enter`, because every write is an NVRAM write on the
panel. Adjusted rows show `was N`, which does not change the hint: frames 11 and
12 share the footer `m menu  j/k row  h/l set  enter apply  q quit`.

| Element | Rule |
| --- | --- |
| Rows | `brightness`, `contrast`, `volume`, in that order |
| Value | current value, right-aligned in a 3-character column, then ` / max` |
| Pending | `was N` appended when the row differs from the panel |
| Status | `no pending changes`, `N pending changes`, or the apply result |
| Applying | one write per changed row, then one read per written row |

A row that did not take snaps back to the read value and the status line names
it, for example `panel kept volume`. On this panel brightness and contrast apply;
volume is advertised and readable but keeps its value
(`research/panel-facts.md` F-11).

### HELP (frame 13)

A normal page, reached from the menu page like any other, so the key list never
hides the state. Six two-column rows. `m` replaced `tab`; the `shift+tab` and
`1-4` rows are gone.

```
│   j / down        move down            r         refresh now                 │
│   k / up          move up              a         auto refresh on/off         │
│   enter           switch to selection  m         open page menu              │
│   o               power off panel      y         confirm off prompt          │
│   h / l           adjust a setting     esc       back                        │
│   ?               open this page       q         quit                        │
```

Row format: `   ` then key in 16, description in 21, second key in 10, second
description. Footer `m menu  esc back  q quit`.

## Geometry

| Element | Rule |
| --- | --- |
| Frame | `┌ ┐ └ ┘ ─ │ ├ ┤`; interior width is `cols − 2` |
| Row 1 | `┌ monitorctl ` then `─` to the corner |
| Row 2 | identity, gap, badge, as in "Header" |
| Row 3 | `├─…─┤` |
| Body | rows 4 … `rows − 3`, page-specific, padded with blanks |
| Row `rows−2` | `├─…─┤` |
| Row `rows−1` | footer: one leading space, then the hint right-aligned |
| Row `rows` | `└─…─┘` |

| Page | Body |
| --- | --- |
| input | blank, `  INPUT`, blank, three input rows, blank, `  LAST   <status>` |
| confirm | as input, but `LAST` is the power-off prompt with no timestamp |
| menu | blank, `  MENU`, blank, four label rows, blanks |
| info | blank, `  PANEL`, three rows, blank, `  LINK`, three rows, blank, `  FEATURES`, two rows |
| settings | blank, `  SETTINGS`, blank, three rows, blank, `  LAST   <status>` |
| help | blank, `  HELP`, blank, six two-column key rows |
| panel off | blank, the off line, blank, the reconnect line, blanks |
| reconnect busy | blank, `  reconnecting…`, blanks |

## Input row

```
   {cursor} {name:<4} {label:<15} {vcp}   {role:<22} {mark}
```

The `role` field and its trailing space are rendered only at 72 columns and
above; below 72 the row ends after the `vcp` gap, then the mark.

| Field | Values |
| --- | --- |
| `cursor` | `▸` when selected, space otherwise |
| `name` | `DP`, `HDMI`, `TB4` |
| `label` | `DisplayPort-1`, `HDMI-1`, `Thunderbolt 4` |
| `vcp` | `0x0f`, `0x11`, `0x19` |
| `role` | `active, this desktop`, `no host`, `the other PC` |
| `mark` | `●` on the input currently on screen |

## Keys

| Scope | Keys |
| --- | --- |
| every page, every phase | `q` quit, `Ctrl-C` quit now |
| input, info, settings, help in `LOADING`, `READY` or `NO_MONITOR` | `m` opens the menu page |
| input | `j`/`k`/arrows move, `enter` switch, `o` power off (`READY` only, then `y`), `r` refresh, `a` auto refresh |
| confirm | `y` confirm; any other key, including `q`, `esc` and `m`, cancels and is consumed; `Ctrl-C` quits now |
| menu page | `j`/`k` and up/down move the cursor, clamped; `enter` opens the destination under it; `esc` and `m` return to the page the menu was opened from; `q` quits; every other key is consumed with no effect |
| info | `r` refresh |
| settings | `j`/`k` row, `h`/`l` or left/right adjust by 5, `enter` apply, `r` revert |
| help | none beyond the common keys; `esc` returns to the previous page |
| panel off | `r` reconnect (then `BUSY`/`q quit` while it runs), `q`/`esc`/`Ctrl-C` quit; every other key is ignored, `m` included |
| busy | `q`/`esc` sets quit-when-idle, `Ctrl-C` quits now; every other key, including `m`, `r` and the page keys, is ignored, whichever page is underneath |

`m` is the only key that opens the menu page; `?` is the only other key that
changes the page from an ordinary page. It is consumed and has no menu effect in
`BUSY`, in `PANEL_OFF` and while the confirm is open. `tab`, `shift+tab` and
`1`..`4` do not decode and do nothing. `o`, `y` and `m` are ordinary decoded
characters that the loop matches directly; they are not escape sequences or menu
accelerators. `esc` returns to the page the menu was opened from, returns to the
previous page from info, settings and help, quits from input, and cancels the
power-off confirm. The footer names exactly the keys that work in the current
state.

## Badges

| Phase | Badge | Colour |
| --- | --- | --- |
| `LOADING` | `[..]` | muted |
| `READY` | `[ok]` | green |
| `BUSY` | `[..]` | yellow |
| rejected | `[!]` | yellow |
| indeterminate | `[?]` | yellow |
| `PANEL_OFF`, off written or no-op | `[off]` | muted |
| `PANEL_OFF`, indeterminate or reconnect failed | `[?]` | yellow |
| `NO_MONITOR` | `[x]` | red |

`PANEL_OFF` has exactly two badges, `[off]` and `[?]`. `[x]` belongs only to
`NO_MONITOR` and ordinary error statuses, never to `PANEL_OFF`. The menu page
adds no badge: its frame carries the badge of the phase underneath it.

## Sizing

The degrade threshold is 72 columns on the total frame width (`_DEGRADE_COLS`).

| Columns (rows ≥ 16) | Rendering |
| --- | --- |
| 80 and above | the full hint |
| 72 … 79 | the short hint where the table offers one; the confirm, menu, panel-off, busy, info, help, no-monitor and settings/input short forms are width-independent and fit |
| 60 … 71 | no hint; the footer row is one leading space and blanks |
| < 60, or < 16 rows | one line: `monitorctl: terminal too small (60x16 minimum)` |

The hint is dropped below 72 columns, and with it every part of the footer: the
footer row is one leading space and blanks. `TOO_SMALL` draws no frame, so no
footer. At 72 columns the input page still shows the role column; below 72 the
role column is dropped with the hint. Choices are by column count, never by
ellipsis, and the hint never wraps.

## Colour

| Element | SGR |
| --- | --- |
| frame title, borders, identity, `  INPUT`, `  MENU` and the other page titles | terminal default |
| selection cursor and selected row name | 36 |
| `●` active mark | 32 |
| menu page: cursor row label and its `▸` | 36 |
| menu page: the other three labels | 90 |
| hint, `LAST` label | 90 |
| `[ok]` | 32 |
| `[off]` | 90 |
| `[..]`, `[!]`, `[?]`, rejected/indeterminate status | 33 |
| `[x]`, no-monitor text | 31 |

No element exists to mark the active page. The body's page title identifies the
page, and on the menu page colour follows the cursor: the cursor row takes 36,
the other labels 90, and no row is styled as "you are here". With
`--no-color`, `NO_COLOR` or `TERM=dumb` the same characters are emitted without
escapes; the menu cursor still reads `▸`, and no bracketed page label appears.
