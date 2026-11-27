# Test cases

T-* IDs are stable. Level: U = unit, E = end-to-end over `FakeRunner`,
T = on target.

## types

| ID | REQ | Level | Case | Expected |
| --- | --- | --- | --- | --- |
| T-1001 | REQ-STA-003 | U | `InputSource(vcp)` for 0x0f, 0x11, 0x19, 0x00, 0x12, 0xff | `dp`, `hdmi`, `tb`, `unknown`, `unknown`, `unknown` |
| T-1002 | REQ-SWT-002 | U | every name and alias, mixed case, unknown text | correct target; `None` for unknown |
| T-1003 | REQ-STA-003 | U | unmapped bytes | `name` is `unknown`, no raise |
| T-1004 | REQ-ERR-001 | U | every exception | non-empty `message` |
| T-1005 | REQ-OUT-006 | U | `Outcome.SUCCESS.name.lower()` | `success`; all five map |

## ddc

| ID | REQ | Level | Case | Expected |
| --- | --- | --- | --- | --- |
| T-1010 | REQ-SWT-001, REQ-DET-004 | U | argv for `version`, `detect`, `get_input`, `set_input` | exact argv, `--noconfig`, feature `60` only, `--bus N` from `MonitorInfo` |
| T-1011 | REQ-DIA-007 | U | terse parse: `x19`, `x0f`, `x0f0f`, `x1919`, `ERR`, `x1` | 0x19, 0x0f, 0x0f, 0x19, raise, raise |
| T-1012 | REQ-DET-001, REQ-DET-003 | U | two valid blocks plus one junk block | two `MonitorInfo`s, junk skipped |
| T-1013 | REQ-DET-002, REQ-DET-005 | U | resolve with 0, 1, 2 matches; no blocks; `serial=` override; wrong model with right serial | `MonitorNotFoundError`, `MonitorInfo`, `AmbiguousMonitorError`, `MonitorNotFoundError`, override matches, no match |
| T-1014 | REQ-DIA-001..004 | U | each error fixture | mapped type; raw text kept on the residual classes; `4.0.0` → `DdcVersionError` |
| T-1015 | REQ-SWT-004 | U | `subprocess.run` patched to raise; run every path | only `ddc.py` triggers it; no non-60 feature |
| T-1016 | REQ-LIM-001 | U | call every method with `timeout_s=0.7` | runner receives 0.7 each time |

## ops

| ID | REQ | Level | Case | Expected |
| --- | --- | --- | --- | --- |
| T-1020 | REQ-IDM-001, REQ-IDM-002 | U | pre-read equals target; five repeats | zero `setvcp`, `noop`, `changed=False` |
| T-1021 | REQ-SWT-001, REQ-IDM-003 | U | pre-read differs, first verify matches | one `setvcp`, `success`, pre-read recorded before it |
| T-1022 | REQ-SWT-003, REQ-ERR-003 | U | verify always `x11` | one `setvcp`, two verify reads, `rejected` |
| T-1023 | REQ-ERR-002 | U | write ok, both reads fail (`No displays found.`, then `Display not found`) | `indeterminate`, one `setvcp` |
| T-1024 | REQ-LIM-003 | U | write times out | one `setvcp`, `indeterminate`, never a rewrite |
| T-1025 | REQ-DIA-005, REQ-DIA-006 | U | busy twice then ok; EACCES once then ok, on `detect` and on `getvcp` | 3 attempts then success; 2 attempts then success |
| T-1026 | REQ-LIM-001, REQ-LIM-002, REQ-DIA-007 | U | always-failing script, fake clock | stops at the budget, ≤ 12 calls, ≤ 3 reads, ≤ 1 write, ≤ 6 s slept |
| T-1027 | REQ-CON-001..003, REQ-STA-005 | U | two descriptors on one temp lock path; close the holder; also run `status` under a held lock | second waits then fails; after close the next acquire succeeds immediately; `status` exits 7 with zero calls |
| T-1028 | REQ-SWT-007 | U | successful switch with a recording fake clock | sleeps are exactly 1.5 s, then 0 in the first verify loop |

## cli

| ID | REQ | Level | Case | Expected |
| --- | --- | --- | --- | --- |
| T-1030 | REQ-SWT-006, REQ-STA-001, REQ-OUT-003, REQ-OUT-005 | E | human output for status, switch, no-op, reject, indeterminate, detect | exact single lines; detect one per display; stdout empty for errors |
| T-1031 | REQ-OUT-001, REQ-OUT-002, REQ-STA-004, REQ-DET-006 | E | `--json` for exit codes 0, 3–10 | one object each, schema-conformant, `outcome` lowercase; exit 2 emits nothing |
| T-1032 | REQ-ERR-001, REQ-ERR-005 | E | table of every exception → exit code and `error.code` | every row exact |
| T-1033 | REQ-CLI-001, REQ-CLI-002 | E | `--help`, `--version` with a runner that raises on use | exit 0, runner never called |
| T-1034 | REQ-CLI-003, REQ-SWT-002 | E | no args, unknown command, unknown input | exit 2, stdout empty, valid names on stderr, zero calls |
| T-1035 | REQ-OUT-004 | E | all cases | no `\x1b` in either stream |
| T-1036 | REQ-ERR-004 | E | exits 5, 6, 8 per cause | a distinct remedy for missing binary, bad version, EACCES, timeout, unresponsive, refused write, unsupported feature |
| T-1041 | REQ-CLI-005 | E | `--budget 0`, `--budget -1`, `--budget abc`, `--lock-timeout -1` | exit 2, zero calls |
| T-1039 | REQ-DET-004 | U | scan `src/**` for `bus\s*=\s*\d` outside a fixture, and `--help` for the string `--bus` | no match in either |
| T-1040 | REQ-CLI-004 | U | `pyproject.toml`; import scan; `python3 -m compileall` | empty dependency list, `requires-python >= 3.10`, no non-stdlib import, compiles clean |

## TUI

| ID | REQ | Level | Case | Expected |
| --- | --- | --- | --- | --- |
| T-2001 | REQ-TUI-002, REQ-TUI-009 | U | `render` at 80×20, 100×24, 60×16 for each phase and for the menu page | golden frames match `ui/tui.md`; `len == rows` |
| T-2002 | REQ-TUI-011, REQ-TUI-013 | U | widths 99, 80, 79, 72, 71, 60 | role column present at 72 and above, dropped below 72; full hint at 80 and above, the short form at 72..79 where the table gives one, and at 71 and 60 a footer row that is one leading space and blanks; no hint is ellipsised; no page label in the header or the footer |
| T-2003 | REQ-TUI-009, REQ-TUI-011 | U | 59×15 and 40×10 | one `terminal too small` line |
| T-2004 | REQ-TUI-010 | U | every frame with `color=True` and `False` | identical after stripping escapes; no escapes when false |
| T-2005 | REQ-TUI-009 | U | five pages, six phases, two outcome statuses, confirm, reconnect busy | every combination renders, none raises |
| T-2006 | REQ-TUI-002, REQ-TUI-008, REQ-NAV-001 | U | parse every `pre.frame` from the mockup in order | byte-identical to `render`; one frame is the menu page with its four rows; no other frame carries a page label outside its body |
| T-2007 | REQ-TUI-002 | U | frozen `ScreenState` fixture | unchanged after `render` |
| T-2010 | REQ-TUI-005 | U | fake ops blocking 2 s, fake terminal, 30 ticks | ≥ 20 frames drawn; no tick skipped |
| T-2011 | REQ-TUI-004 | U | `j`/`k`/arrows from first and last row | wraps in both directions |
| T-2012 | REQ-TUI-004 | U | two `Enter` 0.2 s apart, then 0.5 s apart | one action, then two |
| T-2013 | REQ-TUI-006 | U | `Enter` during a fake busy action; `q` while busy | second action refused; quit deferred until idle |
| T-2014 | REQ-TUI-007, REQ-TUI-014 | U | fake clock over 20 s with `a` toggled, an error state, the menu page shown, and a return to input | polls only on the input page; none during an action, in `NO_MONITOR`, in `PANEL_OFF` or while the menu page is shown; the first poll after returning to input is one full interval after the return |
| T-2015 | REQ-TUI-001 | U | quit, `Ctrl-C`, and a raised exception | alternate screen left, cursor and termios restored on each path |
| T-2016 | REQ-TUI-001, REQ-TUI-003 | E | real pty: open, draw, `j`, `Enter`, `q` | frame drawn, one switch with the selected target, clean exit 0 |
| T-2017 | REQ-TUI-001 | E | run with a pipe as stdout | exit 2, usage on stderr, no alternate screen |
| T-2018 | REQ-TUI-012 | U | fake ops with lock instrumentation | lock acquired and released around each action, not held between |
| T-2019 | REQ-TUI-014 | U | `m` from each of the four pages; 20 s fake clock; render before and after | `page` is `MENU`, `previous_page` is the origin, `menu_row` is the origin's index; no `ops` call after `m` — the one `status` of session startup precedes it, so `switch`, `set_power` and `info` stay at zero; the body is the menu rows and the badge is the phase badge |
| T-2020 | REQ-TUI-015 | U | `m` from each page, then `j` past `help` and `k` past `input`; `m` again from a different page | the seed is the origin's row; the cursor clamps at the first and last row; each open re-seeds |
| T-2021 | REQ-TUI-016 | U | `m`, `enter` on each of the four rows from each origin; `m`, `esc`; `m`, `m`; once with `info` cached and once empty | page is the destination and `previous_page` the origin; `esc`/`m` land on the exact origin; `previous_page` is never `MENU`; zero actions from the menu; `enter` on info with `info` empty starts one fetch, `esc`/`m` start none |
| T-2022 | REQ-TUI-017 | U | `m`, `q`; `m`, `Ctrl-C`; `m`, each of `o`, `y`, `r`, `a`, `?`, `h`, `l`, left, right, `tab`, `1`..`4`; `o` then `m`; `m` attempted while busy and in `PANEL_OFF` | `q` and `Ctrl-C` quit; every other key on the menu page is consumed with the page still `MENU` and zero `ops` calls; the confirm, `BUSY` and `PANEL_OFF` consume `m` and no menu page opens |
| T-2023 | REQ-TUI-018 | U | `\t`, `\x1b[Z`, `1`, `2`, `3`, `4` on every page and phase | no key decoded, no page or state change; `m` is the only key that opens the menu page |
| T-2024 | REQ-TUI-019 | U | `render` of page `MENU` in `LOADING`, `READY` and `NO_MONITOR` at 80×20, 72 and 60 columns | exactly four rows with the labels `input`, `info`, `settings`, `help` in that order; one cursor marker; no `menu` row; the phase badge; the 40-character hint at 72 and above and a blank footer row at 60 |

## Info

| ID | REQ | Level | Case | Expected |
| --- | --- | --- | --- | --- |
| T-3001 | REQ-INFO-002 | U | `Sysfs.panel` on the recorded 256-byte EDID | `DEL`, `0x4363`, `2026, week 11`, `1.4`, `60 x 34` |
| T-3002 | REQ-INFO-003 | U | `Sysfs.link` on a fake tree | `connected`, `On`, `3840x2160` |
| T-3003 | REQ-INFO-008 | U | missing edid/status/dpms/modes, and a 128-byte EDID | `None` fields, no raise |
| T-3004 | REQ-INFO-007 | U | `subprocess.run` patched to raise; call every `sysfs` method | never triggered |
| T-3005 | REQ-INFO-004, REQ-INFO-009 | U | `power_name` table and unsupported feature | names per table; `None` renders `—` |
| T-3006 | REQ-INFO-002..004 | U | `render` of the info page at 80×20 | matches the mockup's info frame byte for byte (eighth block) |
| T-3007 | REQ-INFO-005 | U | `tui` with fake ops: menu to `info` and `enter`, back to `input` via the menu, menu to `info` again, `r` | one fetch for the first visit, started after `enter`; none while the menu page is shown; cached on the second visit; refetched on `r` |
| T-3008 | REQ-INFO-005 | U | info fetch raises | control page still `READY` with the message; the menu page opens and returns cleanly |
| T-3009 | REQ-INFO-001 | U | menu to `info`, then menu to `input` | selection and active mark preserved |
| T-3010 | REQ-INFO-006 | E | `monitorctl info --json` | exit 0, `info` object matches the schema, zero `setvcp` |
| T-3011 | REQ-INFO-006 | E | `monitorctl info` human | one screen of aligned `field value` lines, no escapes |

## Settings

| ID | REQ | Level | Case | Expected |
| --- | --- | --- | --- | --- |
| T-4001 | REQ-SET-001 | U | `render` of the settings page at 80×20 | matches the mockup block byte for byte |
| T-4002 | REQ-SET-001, REQ-SET-003 | U | two pending edits | `was N` on both rows; status `2 pending changes` |
| T-4003 | REQ-SET-003 | U | `j` past the last row, `k` past the first | clamps, does not wrap |
| T-4004 | REQ-SET-003 | U | `h` at 0, `l` at 97 and at 100 | 0 stays 0; 97→100; 100 stays 100 |
| T-4005 | REQ-SET-005 | U | `r`, then `esc` with pending edits | pending cleared with zero writes; quit with zero writes |
| T-4006 | REQ-SET-004, REQ-SET-009 | U | three changed rows, one unchanged | one write per changed code, none for the unchanged |
| T-4007 | REQ-SET-004 | U | read-back returns the old value | outcome rejected; the row shows the read value |
| T-4008 | REQ-SET-004 | U | read-back raises | outcome indeterminate; no second write |
| T-4009 | REQ-SET-007, REQ-SET-010 | E | `set brightness 40` and `--json` | one write, one read-back, `changed:true`, exit 0 |
| T-4010 | REQ-SET-008 | E | unknown feature, `-1`, `101`, `abc` | exit 2, zero ddcutil calls |
| T-4011 | REQ-SET-009 | E | `set brightness` equal to the current value | zero writes, exit 0 |
| T-4012 | REQ-SET-006 | U | whole suite | no `setvcp` outside `60`, `10`, `12`, `62`, `d6`; no `d6 01` |

## Power

| ID | REQ | Level | Case | Expected |
| --- | --- | --- | --- | --- |
| T-6001 | REQ-PWR-001, REQ-PWR-002 | U | `PowerMode(vcp)` for 1, 2, 3, 4, 5, 0, 0xff; `parse_power_name` for `off`, `standby`, mixed case, `on`, unknown | names `on`, `standby`, `suspend`, `off`, `off_soft`, `unknown`, `unknown`, `unknown`; targets only for off/standby |
| T-6002 | REQ-PWR-001, REQ-PWR-002 | U | argv for `get_power`, `set_power(off)`, `set_power(standby)` | `--noconfig --bus N --terse getvcp d6`; `--noverify setvcp d6 0x04` / `0x02` |
| T-6003 | REQ-PWR-001..003 | U | pre-read `04`, pre-read `02` for standby, pre-read `ERR`, pre-read raises | first two: zero writes, `noop`, `verified`; ERR: `UnsupportedFeatureError`; raise: propagates, zero writes |
| T-6004 | REQ-PWR-004 | U | acknowledged off write, read `x04` | one write, one read, `success`, `verified=True`, `changed=True` |
| T-6005 | REQ-PWR-004 | U | acknowledged off write, read `x01` | one read, `indeterminate`, exit 10, `observed=x01`, `verified=False`, `changed=False`; message names `On`; no second read |
| T-6006 | REQ-PWR-004 | U | acknowledged off write; read raises `DdcTimeoutError`, `MonitorNotFoundError`, or `DdcCommandError("Display not found")` | `success`, `verified=False`, `changed=True`, one write; silence only |
| T-6007 | REQ-PWR-005 | U | standby: reads `x04` then `x01`; `x01` then fail; `x01` then `x04`; both fail | rejected; indeterminate; success; indeterminate |
| T-6008 | REQ-PWR-006, REQ-PWR-007 | U | off write times out, then read `x04`, `x01`, or fail; write returns rc 1 | success; indeterminate; indeterminate; rc 1 → `DdcCommandError`, no read-back; one write each |
| T-6009 | REQ-PWR-009 | E | `off --json` verified, unverified, no-op, indeterminate with an observed mode, indeterminate without one | one object each; `command:"off"`; `power` fields; `error:null` only for success and no-op |
| T-6010 | REQ-PWR-004, REQ-PWR-009 | E | human off/standby/no-op/unverified/readable-indeterminate/no-read-indeterminate/refused/unsupported | exact single lines; unverified contains `sent, not verified`; readable indeterminate names the mode; exit 8 cases stdout empty; no off rejected line |
| T-6011 | REQ-PWR-008 | E | `off dp`, `off --standby extra`, `status --standby`, `switch --standby tb`, `tui --standby`, bare `--standby` on a TTY | exit 2, stdout empty, zero ddcutil calls, no alternate screen |
| T-6012 | REQ-PWR-010 | U | `o` on input; `y`; any other key; `m`; `o` on info/settings/help; `o` twice; fake clock while confirming; `Ctrl-C` while confirming | prompt opens, one `set_power` only on `y`, cancel consumes the key, `m` cancels and does not open the menu page, no action elsewhere, no poll while confirming, `Ctrl-C` quits |
| T-6013 | REQ-PWR-011 | U | off no-op, success, indeterminate with no observed value, indeterminate with a readable mode, then 20 s fake clock; `r` success and fail; `q` | first three enter `PANEL_OFF`; readable indeterminate stays `READY`; zero polls in `PANEL_OFF`; one `status` on `r`; success clears `info`; failure stays in `PANEL_OFF`; quit works |
| T-6014 | REQ-PWR-011, REQ-TUI-009 | U | render confirm, off verified, off unverified, off indeterminate with no observed value, readable indeterminate on `READY`, reconnect busy at 80×20 | exact frames; the footer carries only the hint `y confirm`, `r reconnect`, or `q quit`; badge `[off]`/`[?]` in `PANEL_OFF` and `[..]` while reconnecting; no `[x]` in `PANEL_OFF` |
| T-6015 | REQ-PWR-001..007, REQ-PWR-012 | U | whole suite | no `setvcp` outside `60`, `10`, `12`, `62`, `d6`; no `d6 01` |
| T-6016 | REQ-PWR-001..005 | T | `monitorctl off`; wait; power on with the button; `monitorctl off --standby` | off exits 0 only if the read is `x04` or genuine silence; a readable non-target is exit 10; record which no-reply form ddcutil printed; standby read-back `x02` if it answers; no hang |
| T-6017 | REQ-PWR-004, REQ-PWR-011 | T | `off` twice; `status` after off; `off` when already off | when the panel is silent, the second `off` and `status` exit 3, 6, 7 or 8 with zero writes; no hang; wake path is the power button |
| T-6018 | REQ-PWR-004 | U | acknowledged off write; read raises `DdcUnparseableError`, `DdcBusyError`, `DdcAccessError`, another `DdcCommandError` (raw text not `Display not found`), returns `VCP D6 ERR`, or is skipped by the budget | `indeterminate`, exit 10, `verified=False`, `changed=False`, one write; none is success, none is exit 6 or 7 |
| T-6019 | REQ-PWR-001, REQ-PWR-002, REQ-PWR-009 | U | off and standby no-op power object | `outcome=noop`, exit 0, `previous` and `observed` = pre-read, `verified=True`, `changed=False`, zero writes |
| T-6020 | REQ-PWR-008 | E | bare `--standby` on a pty; `monitorctl --standby --json`; `tui --standby` | exit 2, usage on stderr, stdout empty, no alternate screen, zero ddcutil calls |
| T-6021 | REQ-PWR-011 | U | TUI off result: indeterminate with `observed=x01`; indeterminate with `observed=None` | first stays `READY` with `[?]` and the named-mode status; second enters `PANEL_OFF` with `[?]` |
| T-6022 | REQ-PWR-011 | U | TUI `r` in `PANEL_OFF`: render while busy; success; failure | `BUSY`/`[..]`, body `reconnecting…`, footer `q quit`; success clears `info`, `READY`, status `reconnected to dp (0x0f)`; failure back to `PANEL_OFF`, `still no answer`, `[?]` |
| T-6023 | REQ-TUI-013, REQ-PWR-010 | U | input, settings and menu-page footers at 71, 72, 79 and 80 columns, `a` on and off | exact hint strings, two spaces between groups, no ellipsis, ending in the last inner column; the short form at 72..79, the full form at 80 and above, a blank footer row at 71; no page label anywhere in the row |

## Navigation

| ID | REQ | Level | Case | Expected |
| --- | --- | --- | --- | --- |
| T-5001 | REQ-NAV-001 | U | render each of the four destinations and the menu page | each destination shows its own body; the menu page shows the four destination rows in order with one cursor; no page label appears in the header or the footer |
| T-5002 | REQ-NAV-002 | U | `m` from input; `j` three times; `enter`; `m`, `k`, `enter` | pages visited input → info and back; the cursor starts on the origin row; clamping at both ends |
| T-5003 | REQ-NAV-003 | U | `tab`, `shift+tab`, `1`..`4` from each page | no page change, no action |
| T-5004 | REQ-NAV-002 | U | `m`, `esc` from each of the four pages; `m`, `enter` on the seeded row | `esc` lands on the exact origin; `enter` on the origin row also returns to it; `previous_page` never becomes `MENU` |
| T-5005 | REQ-NAV-004, REQ-NAV-005 | U | `?` from settings, then `esc`; `esc` from input; `m` then `m`; `m` then `esc` | returns to settings; quit from input; `m` and `esc` both return to the exact origin page |
| T-5006 | REQ-NAV-006 | U | navigate every page, the menu page included, with no action | zero `setvcp`, one info fetch at most |

## On target

| ID | REQ | Level | Case | Expected |
| --- | --- | --- | --- | --- |
| T-1050 | REQ-DET-001 | T | `monitorctl detect` | serial `6GBQPF4`, bus path, exit 0 |
| T-1051 | REQ-SWT-001, REQ-STA-002, REQ-IDM-003 | T | switch to `tb`, `status` from host A, switch back to `dp` | both directions verified, panel changes in about 1 s |
| T-1052 | REQ-SWT-006 | T | switch with `2>/dev/null` | success line still complete |
| T-1053 | REQ-SWT-005 | T | `swaymsg -t get_outputs` before and after | identical |
| T-1054 | REQ-SWT-003, REQ-SWT-007 | T | 20 alternating switches | all exit 0; no exit 9/10; latency within the settle window |
| T-1055 | fixtures | T | compare real `--version`, `--brief detect`, `--terse getvcp 60` with the recorded fixtures | byte-identical shapes |
