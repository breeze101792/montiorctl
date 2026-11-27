# MOD-0006 — tui

**Purpose.** Own the interactive session: terminal setup, key decoding, the
100 ms tick, one background worker for DDC work, and the transition between
`ScreenState` values. **Must not:** render (that is `view`), parse ddcutil text,
or duplicate any retry, lock or outcome rule from `ops`.

- Dependencies: `types`, `ops`, `view`, and `ddc` only to construct `ops`.
- State: the current `ScreenState`, the worker, the result queue.
- Visibility: public entry point for the interactive mode.

## PROVIDES

```
def run(*, ops: Ops, stdin, stdout, clock=time.monotonic,
        sleep=time.sleep, poll_interval_s: float = 5.0,
        color: bool = True) -> int
```

| Field | Content |
| --- | --- |
| Purpose | Run the interactive session until the user quits |
| Parameters | injected streams, clock and sleep; `poll_interval_s`; `color` |
| Returns | 0 on a normal quit, 2 when not a TTY, 1 on an unrecoverable terminal error |
| Preconditions | `stdin` and `stdout` are TTYs |
| Postconditions | the alternate screen is left, the cursor restored, the termios settings restored, and no worker thread is running |
| Side effects | terminal modes, one alternate-screen enter/leave pair, one `ops` call per action and per refresh |
| Context | single thread for input and rendering; one worker thread that only calls `ops` |
| Timing | tick 100 ms; a frame per tick only when the state changed |

## Key map

Routing order, first match wins. Every decoded key is consumed; none is passed
to the page or the terminal.

| Order | Guard | Keys and effect |
| --- | --- | --- |
| 1 | always | `Ctrl-C` (`interrupt`) quits now |
| 2 | `confirm_power` | `y` (`confirm`) starts one `ops.set_power(off)`; every other key, `m` included, clears the flag and is consumed |
| 3 | `page is MENU` | `q` (`quit`) quits now; `esc` (`escape`) and `m` (`menu`) set `page = previous_page`; `j`/`Down` and `k`/`Up` move `menu_row` over `MENU_PAGES`, clamped; `Enter` sets `page = MENU_PAGES[menu_row]`; every other key is consumed |
| 4 | always | `q` quits, or sets quit-when-idle while busy; `esc` sets quit-when-idle while busy, else quits from `INPUT` or `PANEL_OFF`, else returns to `previous_page` |
| 5 | `PANEL_OFF` | `r` queues one reconnect; every other key is consumed and ignored, `m` included |
| 6 | `BUSY` | every key is consumed and ignored, `m` included |
| 7 | `NO_MONITOR` | `m` opens the menu page; `r` queues one reconnect and a failure stays `NO_MONITOR`; every other key is consumed |
| 8 | dispatch | `m` opens the menu page; then the page keys below |

| Page key | Effect |
| --- | --- |
| `j`, `Down` | input: selection down, wrapping; settings: next row |
| `k`, `Up` | input: selection up, wrapping; settings: previous row |
| `Enter` | input: `ops.switch(selected)`, debounced 0.4 s; settings: apply changed values |
| `r` | input: refresh now; info: refetch; settings: revert pending |
| `o` | input `READY`, ordinary decoded character: open the power-off confirm; ignored elsewhere |
| `a` | input: toggle auto refresh |
| `?` | open the help page, remembering the current page |
| `h`, `l`, `Left`, `Right` | settings: adjust the selected value by 5, clamped |
| `tab`, `shift+tab`, `1`..`4` | not decoded; no effect |
| other | ignored |

`decode_keys` maps `m` to `menu`; it no longer emits `tab`, `shift_tab` or
`page1`..`page4`, so `\t`, `\x1b[Z` and the digit bytes yield no key.

Row 7 covers `NO_MONITOR` before the page table so one remedy holds on every
page: `r` queues the same reconnect the input page runs, instead of an info
fetch on the info page or a revert on the settings page, and `m` still opens the
menu page so the user can move between pages while no display answers.

## Menu page

`Page.MENU` is a page, not a flag and not a layer. It has a body of four rows —
`MENU_PAGES = (INPUT, INFO, SETTINGS, HELP)`, one row each, in that order — a
cursor `menu_row` and its own footer hint. `MENU` is not a member of
`MENU_PAGES`, so the menu never lists itself.

`m` on page P sets `page = MENU`, `previous_page = P` and
`menu_row = MENU_PAGES.index(P)`. `Esc` and `m` set `page = previous_page` and
leave `previous_page` alone, so they return to the exact origin page. `Enter`
sets `page = MENU_PAGES[menu_row]` and leaves `previous_page` at the origin, so
`esc` on the destination returns there. `previous_page` never holds `MENU`, and
after `esc`/`m` the origin page has `previous_page` equal to itself, so a second
`esc` there follows that page's own rule: quit from input, back elsewhere.

No page action runs while the menu page is current: row 3 of the key map
consumes every key that is not the menu's own. The menu page queues no `ops`
call on any key, and `enter` only changes `page`.

No action starts while the menu page is current: `_auto_allowed` requires
`page is INPUT` and `_info_due` requires `page in (INFO, SETTINGS)`, so both are
false on `MENU`. Returning to `INPUT` restarts the poll interval from the
return; returning to info or settings lets `_info_due` start the first-visit
fetch on the next tick if `info` is empty.

## State machine

```
        start
          │
      ┌───▼────┐  read ok        ┌───────┐
      │LOADING │────────────────▶│ READY │◀──────── refresh ok
      └───┬────┘                 └───┬───┘
          │ read fails               │ Enter
          ▼                          ▼
     ┌────────────┐             ┌───────┐
     │ NO_MONITOR │             │ BUSY  │
     └────────────┘             └───┬───┘
                                    │ result
              ┌─────────────────────┼──────────────┐
              ▼                     ▼              ▼
          READY(success)     READY(rejected)  READY(indeterminate)

      READY ── o,y ──▶ BUSY(power) ── success/noop ──▶ PANEL_OFF
                              ├── indeterminate, observed=None ──▶ PANEL_OFF
                              └── indeterminate, observed set ──▶ READY
      PANEL_OFF ── r ──▶ BUSY(reconnect) ── ok ──▶ READY
                                       └── fail ──▶ PANEL_OFF (still no answer)
```

`REJECTED` and `INDETERMINATE` are status lines on `READY`, not separate pages:
the list stays usable, which matters because the fix is often another switch.
`PANEL_OFF` is the one phase that replaces the list. Off never produces
`REJECTED`: a single readable non-target reply is `INDETERMINATE` and stays on
`READY` because the panel answered. An off indeterminate with no observed value
enters `PANEL_OFF` because the panel may already be dark.

## Concurrency

| Rule | Detail |
| --- | --- |
| One worker | at most one `ops` call in flight; a second action is refused, not queued |
| No cancellation | a switch always completes; killing it mid-write leaves unknown state |
| Delivery | results go through a `SimpleQueue`; the loop drains it on every tick |
| Quit | quit-when-idle waits for the worker, restores the terminal, then returns |
| Lock | `ops` takes and releases the lock inside each call, so the session never holds it |
| Polling | automatic refresh runs only when `page is INPUT`; it is suspended in `NO_MONITOR` and `PANEL_OFF`, while an action runs, while the power-off confirm is open, and on the menu page, which is not the input page |

## Info page

`Enter` on the menu page sets `state.page`. Entering the info page with
`state.info is None` queues one `ops.info()` on the worker on the next tick,
after the info page has become current; the menu page never starts the fetch.
A successful switch clears `state.info`, so the next visit refreshes link facts. A power result that
enters `PANEL_OFF` clears `state.info` and blocks page changes until `r`
reconnects; a successful reconnect clears `state.info` again. `r` on the info
page refetches. A failed fetch leaves the control page untouched and puts the
message in the status line.

## Power-off

`o` sets `state.confirm_power`; no DDC call. `y` clears the flag and queues
`ops.set_power(off)`. Any other key clears the flag and is consumed; the confirm
is checked before the menu page row, so `m` cancels it and does not open the
menu page. A result that is NOOP or SUCCESS enters `PANEL_OFF` and clears
`state.info`. An
INDETERMINATE result enters `PANEL_OFF` only when `power.observed` is null; when
a readable reply showed another mode, it stays on `READY` with the indeterminate
status line and badge `[?]`. Off never produces REJECTED. A pre-write failure
takes the existing exception path: `NO_MONITOR` for a resolve that found no
display (exit 3), otherwise a `READY` error status.

`r` in `PANEL_OFF` queues one `ops.status()` and enters `BUSY` with
`busy_action:"reconnect"`; the loop remembers the phase it started from and
restores it on failure. Success clears `state.info`, returns to `READY`, and sets
`reconnected to <input> (0xNN)`. Failure from `PANEL_OFF` returns there with
`still no answer`; failure from `NO_MONITOR` stays in `NO_MONITOR`. The same
rule applies when `r` is pressed on another page in `NO_MONITOR`. Standby is not
exposed in the TUI.

## REQUIRES

| From | What |
| --- | --- |
| `ops.Ops` | `status`, `switch`, `set_power`, `set_features`, `info` |
| `view.render` | the frame |
| `types` | `ScreenState`, `InputSource`, `PowerMode`, `parse_input_name`, exceptions |
| `termios`, `tty`, `select`, `queue`, `threading` | terminal and threading |

## OWNS

The `ScreenState`, `menu_row`, the worker, the queue, the debounce timer and
the tick.

## INVARIANTS

| # | Invariant |
| --- | --- |
| 1 | At most one `ops` call runs at any time |
| 2 | The frame is drawn at least every 100 ms |
| 3 | Terminal modes are restored on every exit path, including `Ctrl-C` and exceptions |
| 4 | A `switch` or `off` is never started while another action runs |
| 5 | `q` while busy never interrupts the write |
| 6 | `o` never writes; only `y` starts the off action |
| 7 | Auto refresh never runs in `PANEL_OFF`, and never while the menu page is shown; `r` is the only reconnect |
| 8 | `PANEL_OFF` is entered only for an off success, an off no-op, or an off indeterminate with `observed is None`; a readable non-target reply stays `READY` |
| 9 | While `r` reconnects, the phase is `BUSY` with `busy_action:"reconnect"` and the starting phase (`NO_MONITOR` or `PANEL_OFF`) is restored on failure; success clears `info` |
| 10 | `page is MENU` only in `LOADING`, `READY` or `NO_MONITOR`; the confirm, `BUSY` and `PANEL_OFF` consume `m` |
| 11 | While `page is MENU`, no page action runs, no `ops` call is made, and only `page` and `menu_row` change |
| 12 | `q` quits from the menu page and `Ctrl-C` quits everywhere, so no menu state can swallow either |
| 13 | `previous_page` is never `MENU`; `esc` and `m` on the menu page land on the exact origin |

## ERRORS

`ops` exceptions become status lines, not crashes: `REJECTED` and
`INDETERMINATE` from the result; a pre-write failure fills the status line with
its message and keeps the list usable. A `NO_MONITOR` state stops auto refresh.

## RESOURCES

One 100 ms tick, one worker thread, one queue, one alternate-screen pair.

## VERIFICATION

| Clause | Method | Test |
| --- | --- | --- |
| Non-blocking loop | fake ops sleeping 2 s, count frames | T-2010 |
| Key routing and wrap | pure key test over `handle_key` | T-2011 |
| Enter debounce | fake clock | T-2012 |
| Busy refuses actions, quit defer | fake ops + scripted keys | T-2013 |
| Auto refresh timing and pause | fake clock | T-2014 |
| Terminal restore on quit and on exception | fake terminal records calls | T-2015 |
| Real pty session | `pty.openpty` end to end | T-2016 |
| Power confirm and key routing | pure key test | T-6012 |
| `PANEL_OFF` polling and reconnect | fake ops + fake clock | T-6013 |
| `PANEL_OFF` and confirm frames | golden frames | T-6014 |
| Readable Off indeterminate stays `READY` | fake ops | T-6021 |
| Reconnect busy, info clear, status text | fake ops + golden frame | T-6022 |
| Menu page opens, seeds the cursor, pauses polling | fake ops + fake clock | T-2019 |
| Menu cursor clamps and re-seeds | pure key test | T-2020 |
| Menu `enter`, `esc` and `m` queue no action and return to the origin | fake ops | T-2021 |
| `q`, `Ctrl-C`, other keys, the confirm, `BUSY` and `PANEL_OFF` with the menu page | pure key test | T-2022 |
| Removed keys decode to nothing | decoder test | T-2023 |
| Menu page rows, one cursor, no `menu` row | golden frames | T-2024 |
