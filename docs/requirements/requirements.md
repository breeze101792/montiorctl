# Requirements

Every requirement is individually testable. "On target" means a check against
the real monitor; "stub" means a recorded-`ddcutil` test
(`testing/TEST_PLAN.md`). Facts and timings are sourced in
`research/panel-facts.md`.

## Exit codes — REQ-ERR

| Code | Meaning | JSON `outcome` | Script action |
| --- | --- | --- | --- |
| 0 | Target reached — input active, or power mode set. An acknowledged `off` may be unverified (ADR-0008). | `success` / `noop` | done |
| 2 | Usage error: unknown command, bad input name, bad flag value | none (no JSON; see REQ-OUT-001) | fix the call |
| 3 | No matching monitor answered | `error` | check power/cable, or use the OSD |
| 4 | Target ambiguous: more than one display matches | `error` | pass `--serial` |
| 5 | `ddcutil` missing, or major version outside 3.x | `error` | install/fix |
| 6 | Permission denied on `/dev/i2c-*` | `error` | fix udev/group |
| 7 | Busy: lock timeout, or DDC contention after retries | `error` | retry later |
| 8 | Failed before the target changed: read failed, write refused, or feature unsupported | `error` | wake the monitor, retry; a refused write needs the OSD |
| 9 | Rejected: two read-backs show a different value for switch and standby, or one for `set`; never `off` | `rejected` | check the OSD, host power, or panel support |
| 10 | Indeterminate: write sent, no conclusive evidence afterwards | `indeterminate` | re-run the same command, except `off`: after an Off exit 10 do not re-run; use the monitor's power button |

`off` is the only command that can exit 0 without a read-back equal to the
target. Silence after an acknowledged Off write is success with
`power.verified:false` (REQ-PWR-004), and silence means a no-reply only. A
second `off` may exit 3, 6, 7 or 8 because the panel is already off; that is not
evidence the first command failed.

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-ERR-001 | Every invocation exits with exactly one of the codes above. | Table-driven stub suite covers all ten; `sys.exit` sites enumerated in `cli.py` |
| REQ-ERR-002 | After a write has been sent, a read failure is never reported as 3, 6, 7 or 8; it is 10, except an acknowledged `off` write followed by genuine silence, which is success unverified (REQ-PWR-004). A `VCP D6 ERR` reply, an unparseable reply, `DdcBusyError`, `DdcAccessError`, or a budget-skipped read is not silence. | Stub: write ok, then `No displays found.` and `Display not found` → exit 10; `off` with one no-reply read (`DdcTimeoutError`, `No displays found.` or `Display not found`) → exit 0, `power.verified:false`; `off` with `VCP D6 ERR`, busy or access → exit 10 |
| REQ-ERR-003 | 9 is emitted only on positive evidence: two read-backs showing a different value for switch and standby, or one written feature reading back a different value for `set`. `off` never emits 9; its one readable non-target reply is indeterminate (10). | Stub: switch read-back always `x11` → exit 9 after exactly two verify reads; `off` read-back `On` → exit 10 after one read |
| REQ-ERR-004 | Stderr names the next action for 5, 6 and 8, and the action differs per cause. The remedy is chosen by exception class, not by command or phase. | Stub asserts a distinct remedy for missing binary, bad version, EACCES, timeout, unresponsive, refused write, unsupported feature |
| REQ-ERR-005 | Every failure exit code is accompanied by a distinct `error.code` (`contracts/schemas.md`). | Table test over all error paths; exit 0 carries `error:null` |

## Switch — REQ-SWT

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-SWT-001 | `switch <input>` sets VCP 0x60 on the one target monitor, then confirms by read-back. | On target: panel changes within 2 s, stdout `switched to tb (0x19)`, exit 0. Stub: argv shows one `setvcp 60 0x19` followed by `getvcp 60` |
| REQ-SWT-002 | Names: `dp`=0x0f, `hdmi`=0x11, `tb`=0x19; aliases `displayport`, `dp1`, `hdmi1`, `thunderbolt`, `tb4`; case-insensitive. | Table test; unknown name → exit 2, zero writes |
| REQ-SWT-003 | The tool never writes twice. A mismatch is followed by a second **read**, not a second write. | Stub with a persistent mismatch: exactly one `setvcp`, exit 9 |
| REQ-SWT-004 | `switch` writes no VCP feature other than `0x60`; the settings page and `set` write only `0x10`, `0x12` and `0x62`; `off` writes only `0xd6` values `0x02` and `0x04`. | Whole suite: no `setvcp` outside those five features, and no `0xd6 01` |
| REQ-SWT-005 | The tool never changes host display state (mode, layout, DPMS, rotation). | On target: `swaymsg -t get_outputs` JSON identical before and after (the session is sway/Wayland) |
| REQ-SWT-006 | Success text is one line on stdout; diagnostics go to stderr. | stdout line count 1; `2>/dev/null` still yields the full line |
| REQ-SWT-007 | Settle 1.5 s before the first verify read, and 1.5 s before the second. | Stub with a fake clock asserts the exact sleep sequence |

## Idempotence — REQ-IDM

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-IDM-001 | If the current input already equals the target, no write occurs and the exit code is 0. | Stub read-back equals target: zero `setvcp`, stdout `already on tb (0x19)`, `changed:false` |
| REQ-IDM-002 | Repeated identical invocations perform at most one write in total. | Five sequential stubs: `setvcp` count 0 once the target is set |
| REQ-IDM-003 | The pre-read happens before every write, so a re-run after exit 10 is safe for switch, standby and set. `off` is the exception: after an Off exit 10, do not re-run (ADR-0008). | Stub asserts the call order: `getvcp` precedes the single `setvcp` |

## Status — REQ-STA

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-STA-001 | `status` reports the current input and never writes. | stdout `tb (0x19)`, exit 0, zero `setvcp` |
| REQ-STA-002 | `status` works while the monitor displays the other host. | On target: switch to `tb`, then `status` on host A prints `tb (0x19)` |
| REQ-STA-003 | A readable, unmapped byte is reported as `unknown (0x12)`, not guessed and not an error. | Stub `x12` → stdout `unknown (0x12)`, exit 0, JSON `{"name":"unknown","vcp":18}` |
| REQ-STA-004 | An unreadable value produces exit 8 and no input line on stdout. | Stub unparseable → exit 8, `error.code="unresponsive"`, stdout empty |
| REQ-STA-005 | `status` takes the tool lock like every other command. | Stub: lock held elsewhere → exit 7, no DDC call |

## Discovery — REQ-DET

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-DET-001 | `detect` lists every parsed DDC display with manufacturer, model, serial, I2C bus path and DRM connector, and marks the target. | On target: one display, serial `6GBQPF4`, `target:true`, exit 0 |
| REQ-DET-002 | The target is the single display matching `DEL` + `DELL U2725QE` + configured serial; zero matches → 3, more than one → 4, no write either way. | Stub scenarios assert exits 0, 3, 4 with zero writes |
| REQ-DET-003 | An unparseable display block is skipped, never fatal; a `detect` run with no usable block is exit 3. | Stub with one junk block and one valid block still lists the valid one |
| REQ-DET-004 | The I2C bus number is discovered per invocation and never persisted or exposed. | No numeric bus literal in `src/`; `--help` has no `--bus` |
| REQ-DET-005 | `--serial SERIAL` overrides the configured serial only; manufacturer and model stay fixed. | Stub: `--serial OTHER` selects that display; `--serial` with a different model does not match |
| REQ-DET-006 | On exit 4, stderr lists the colliding identities and JSON carries the candidates. | Stub with duplicate identity → exit 4, two entries in `displays`, both marked `target:false` |

## Output — REQ-OUT

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-OUT-001 | `--json` writes exactly one JSON object to stdout for exit codes 0 and 3–10. Exit 2 prints human usage on stderr and nothing on stdout. | `jq -e .` succeeds for every code except 2; code 2 asserts empty stdout |
| REQ-OUT-002 | Field names, types and nesting match `contracts/schemas.md`. | Schema test for every command and outcome |
| REQ-OUT-003 | Diagnostics never appear on stdout. | Stderr captured separately under forced failures |
| REQ-OUT-004 | CLI output contains no ANSI escape sequences; the TUI is the only place escapes are emitted, and only on a TTY (REQ-TUI-010). | `\x1b` absent from CLI stdout and stderr in all stub cases |
| REQ-OUT-005 | CLI human output is one line per command, except `detect` (one per display) and errors (stdout empty). The TUI is not covered here. | Line-count assertions per command |
| REQ-OUT-006 | `outcome` is serialised lowercase; the enum's Python names are uppercase. | Stub asserts `success`, `noop`, `rejected`, `indeterminate`, `error` |

## Diagnostics — REQ-DIA

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-DIA-001 | Missing `ddcutil` → exit 5, no device access attempted. | Stub with empty `PATH` → exit 5, `ddcutil_missing` |
| REQ-DIA-002 | `ddcutil` major version other than 3 → exit 5. | Stub `4.0.0` → exit 5, `ddcutil_version` |
| REQ-DIA-003 | Permission denied → exit 6 with an actionable remedy. | Stub EACCES → exit 6, remedy text present |
| REQ-DIA-004 | Unclassified failure → exit 8 with the raw ddcutil text on stderr, unmodified. | Stub arbitrary error → exit 8, `ddc_failed`, raw text verbatim |
| REQ-DIA-005 | Busy is retried at most twice, 0.5 s apart, on every call issued **before** the write, including `detect`. | Stub always busy on `detect` → 3 attempts, exit 7, no write |
| REQ-DIA-006 | Transient access loss is retried once after 1.0 s, on every call issued before the write. | Stub EACCES then success → exit 0, 2 attempts |
| REQ-DIA-007 | At most one write, at most two verify reads, at most three reads in total; no retry after a write. | Call-counter assertions on every path |

## Concurrency and bounds — REQ-CON, REQ-LIM

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-CON-001 | Every command, `status` included, serialises on one exclusive per-user lock for its whole operation. | Two invocations: the second blocks until the first exits |
| REQ-CON-002 | A second invocation waits up to `--lock-timeout` (default 10 s) then exits 7 without a DDC call. | Stub holding the lock: second exits 7, zero ddcutil calls |
| REQ-CON-003 | The lock is released by process exit, leaving nothing to clean up. | Kill a lock holder; the next invocation proceeds immediately |
| REQ-LIM-001 | Every invocation ends within `--budget` (default 25 s), and no child outlives it. | A runner that would block is passed the remaining budget; process exits 8 |
| REQ-LIM-002 | ≤ 12 subprocess calls and ≤ 6 s of sleeping per invocation, before the budget cuts it short. | Worst-case stub asserts both counters |
| REQ-LIM-003 | A timeout on the write is never followed by a rewrite. | Stub times out on `setvcp`: one `setvcp`, exit 10 |

## Interactive TUI — REQ-TUI

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-TUI-001 | `monitorctl` with no arguments on a TTY starts the TUI; `monitorctl tui` starts it explicitly; a non-TTY exits 2. The TUI opens on the input page. | Stub pty test: no args opens the alternate screen on page 1; pipe gives exit 2 |
| REQ-TUI-002 | The input page lists `dp`, `hdmi`, `tb` with value and role, and marks the active input from a real read. | Golden frame test with a fake ops returning `dp` |
| REQ-TUI-003 | `Enter` on the input page switches to the selected input through the same `ops` call the CLI uses, and reports the outcome in the status line. | Fake ops records one `switch` with the selected target |
| REQ-TUI-004 | `j`/`Down` and `k`/`Up` move with wrapping on the input page only; `Enter` is debounced 0.4 s and ignored on other pages and while busy. | Key test: three `j` from the last row wraps to the first; two `Enter` inside 0.4 s give one action; `j` on the info page changes nothing |
| REQ-TUI-005 | The loop never blocks: every DDC operation runs off-thread and the frame redraws on a 100 ms tick. | Fake ops that blocks 2 s: 20 frames still drawn |
| REQ-TUI-006 | While an action runs, every key except `q`, `Esc` and `Ctrl-C` is ignored, and the footer shows `q quit`. | Key test during a fake busy action; golden BUSY frame |
| REQ-TUI-007 | Auto refresh reads the input every `--poll-interval` (default 5 s); it runs on the input page only, pauses during an action, in `NO_MONITOR`, in `PANEL_OFF`, while the power-off confirm is open and while the menu page is shown, and `a` toggles it while `r` forces a read. | Fake clock: exact tick counts; no poll over 20 s with the menu page shown; returning to input restarts a full interval; `a` on another page changes nothing |
| REQ-TUI-008 | Outcomes render distinctly: success, no-op, rejected, indeterminate, error each have their own status line and badge. | Five golden frames |
| REQ-TUI-009 | The page renders `LOADING`, `READY`, `BUSY`, `NO_MONITOR`, `PANEL_OFF` and `TOO_SMALL` states, the power-off confirm, the reconnect-busy frame, the menu page, and a help page. | Every state has a golden frame; the size case is one line |
| REQ-TUI-013 | The footer line carries only the key hint, right-aligned to the last inner column with no trailing space and one leading space after the border; the header carries only the identity and the badge. The hint is the full string at 80 columns and above, the short string at 72..79, and nothing at all below 72, where the footer row is blank apart from its leading space. The exact strings and the first-match selection order are fixed in `features/tui.md`; the hint is never ellipsised and never wraps. | Golden frames for input on/off, confirm, busy, reconnect busy, no-monitor, panel-off, info, settings, help and the menu page; width test at 72, 79 and 80 columns; a 71-column frame whose footer row is blank |
| REQ-TUI-014 | `m` on any of the four pages in `LOADING`, `READY` or `NO_MONITOR` opens the menu page: `page` becomes `MENU`, `previous_page` becomes the page it was opened from, and `menu_row` is seeded from that page. It queues no `ops` call of its own, suspends automatic refresh, and defers the first-visit info fetch. | Fake ops and fake clock: `m` then 20 s yields no `ops` call after the one startup `status`; page, `previous_page` and `menu_row` asserted from each origin page |
| REQ-TUI-015 | While the menu page is shown, `j`/`Down` and `k`/`Up` move `menu_row` over `MENU_PAGES` = input → info → settings → help and clamp at the first and last row; left/right and every other non-routing key move nothing. Each open re-seeds the cursor from the current page. | Key test from each end and from each origin page |
| REQ-TUI-016 | `enter` on the menu page opens the destination under the cursor and leaves `previous_page` holding the origin; `esc` and `m` return to `previous_page` exactly. The menu page itself queues no `ops` call; the first-visit info fetch starts only after the info or settings page has become current. | Fake ops records zero calls for `enter`, `esc` and `m` with `info` cached; page and `previous_page` asserted from each origin; one fetch after `enter` on info with `info` empty |
| REQ-TUI-017 | On the menu page `q` and `Ctrl-C` quit, `esc` and `m` return to the origin page, and every other key is consumed with no page action and no `ops` call. While the power-off confirm is open `m` cancels the prompt and is consumed; in `BUSY` and `PANEL_OFF` `m` is consumed; none of the three opens the menu page. | Key test: `q` and `Ctrl-C` quit; `o`/`r`/`a`/`?`/`h`/`l` change nothing and record no call; the confirm, `BUSY` and `PANEL_OFF` consume `m` |
| REQ-TUI-018 | `tab`, `shift+tab` and `1`..`4` decode to no key and do nothing on every page and phase; `m` is the only key that opens the menu page. | Key test with `\t`, `\x1b[Z`, `1`, `2`, `3`, `4`; no page or state change |
| REQ-TUI-019 | The menu page lists exactly the four destinations `input`, `info`, `settings`, `help`, once each and in that order, and exactly one row carries the cursor. `Page.MENU` is never a row of its own list. | Render of the menu page: four rows, the four labels in order, one cursor marker, no `menu` row |
| REQ-TUI-010 | Colour is emitted only on a TTY; `--no-color`, `NO_COLOR` or `TERM=dumb` produce the same frame with no escape bytes. | Byte comparison of both renderings |
| REQ-TUI-011 | Terminal resize re-renders immediately; below 60×16 only the `TOO_SMALL` line is drawn. | Render test at 100×24, 80×20, 59×15 |
| REQ-TUI-012 | The TUI takes the lock per action, not for the session. | Fake ops: lock acquired and released around each action |

## Info page — REQ-INFO

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-INFO-001 | The menu page (`m`, then `enter` on `info`) switches between the control pages and the info page, preserving the selection and the active input. | Key test: menu to info, menu back to input returns to the same selection |
| REQ-INFO-002 | The info page shows panel identity: manufacturer, product code, manufacture year and week, EDID version, size in cm and MCCS version. | Golden frame T-3002 from the EDID fixture |
| REQ-INFO-003 | It shows link facts: connector, bus path, connector status, DPMS state, preferred mode and the advertised feature count. | Golden frame with a fake sysfs tree |
| REQ-INFO-004 | It shows brightness `0x10`, contrast `0x12` and volume `0x62` as `current / max`, and power mode `0xd6` as a name. | Golden frame; unsupported feature renders `—` |
| REQ-INFO-005 | The bundle is fetched on first visit and on `r`, on the worker; it is cached, and a failure leaves the control page usable. Opening the menu page queues no call of its own; the first-visit fetch starts on the tick after the info page becomes current. | Fake ops: one fetch for two visits; failure keeps `READY`; no fetch while the menu page is shown |
| REQ-INFO-006 | `monitorctl info [--json]` prints the same bundle, exit 0, and performs no write. | End-to-end: zero `setvcp`, schema-conformant `info` object |
| REQ-INFO-007 | Info gathering reads host facts from sysfs only; it runs no new external command. | Grep: no subprocess outside `ddc.py` |
| REQ-INFO-008 | A missing or unreadable EDID/connector file renders `—` for those fields and never fails the page. | Fake sysfs with absent files |
| REQ-INFO-009 | Power mode names map 0x01 `On`, 0x02 `Standby`, 0x03 `Suspend`, 0x04 `Off`, 0x05 `Off (soft)`, else `0xNN`. | Table test |

## Navigation — REQ-NAV

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-NAV-001 | `m` opens a menu page that lists the four destinations `input`, `info`, `settings`, `help`, once each and in that order, with one cursor row. The menu is a page, not a layer over another page: it has its own body. No page label is drawn in the header or the footer in any state. | Golden frame of the menu page from each origin; a scan of every other frame finds no page label outside the body |
| REQ-NAV-002 | `m` opens the menu page from any of the four pages in `LOADING`, `READY` or `NO_MONITOR`; `j`/`k` and the up/down arrows move the cursor, clamped; `enter` opens the destination under the cursor; `esc` and `m` return to the origin page. | Key test from every page, both directions, both ends; `esc` and `m` each land on the origin |
| REQ-NAV-003 | `tab`, `shift+tab` and `1`..`4` do nothing; `m` is the only key that opens the menu page. | Key test from every page; no page change |
| REQ-NAV-004 | `esc` on the menu page returns to the origin page; on info, settings and help it returns to the previous page; on input or in `PANEL_OFF` it quits. | Key test; origin and previous page restored |
| REQ-NAV-005 | `?` opens the help page from any destination page, remembering where it came from. | Key test: `?` then `esc` returns to the originating page |
| REQ-NAV-006 | `q` quits from every page, the menu page included; `Ctrl-C` quits immediately; a page change never writes or reads the device by itself, except the existing first-visit bundle fetch. | Zero `setvcp` across navigation; one fetch only on first entry to info or settings |

## Settings page — REQ-SET

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-SET-001 | A third page lists brightness (`0x10`), contrast (`0x12`) and volume (`0x62`) with `current / max`, taken from the info bundle. | Golden frames for `settings` and `settings_edited` |
| REQ-SET-002 | Entering the page uses the cached bundle and fetches once off-thread when it is absent. | Fake ops: one fetch for two visits; no fetch on the tick |
| REQ-SET-003 | `j`/`k` or arrows move between rows; `h`/`l` or left/right adjust the selected value by 5, clamped to 0..max, and show `was N`. | Key table test at 0, 97 and 100 |
| REQ-SET-004 | `enter` writes each changed feature exactly once and reads it back; the result is success, rejected or indeterminate. | Fake ops records one write per changed row; mismatch → rejected |
| REQ-SET-005 | `r` reverts pending edits without any write; `esc` returns to the previous page and `q` quits, both with pending edits discarded and no write. | Zero `setvcp` in both cases |
| REQ-SET-006 | The TUI writes no feature outside `0x10`, `0x12`, `0x62` and `0xd6`; `0xd6` is written only by the `o` key and only value `0x04`. | Suite-wide argv assertion |
| REQ-SET-007 | `monitorctl set <feature> <value>` writes one feature, reads it back, and exits 0, 9 or 10. | End-to-end over fakes; real write on target |
| REQ-SET-008 | An unknown feature, or a value outside 0..max or non-numeric, exits 2 with no write. | Table test |
| REQ-SET-009 | Setting a value equal to the current one performs no write and exits 0. | Stub: zero `setvcp` |
| REQ-SET-010 | `set --json` returns the `info` payload reflecting post-write reads plus `changed`. | Schema test |

## Power — REQ-PWR

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-PWR-001 | `off` writes VCP `0xd6` value `0x04` once; no other feature; a pre-read of `0x04` writes nothing. | Stub: pre-read then one `setvcp d6 04`; pre-read `04` → zero writes, exit 0 |
| REQ-PWR-002 | `off --standby` writes `0xd6` value `0x02` once; a pre-read of `0x02` writes nothing. | Stub: one `setvcp d6 02`; pre-read `02` → zero writes |
| REQ-PWR-003 | Both modes pre-read `0xd6`; `VCP D6 ERR` exits 8 `unsupported` with zero writes. | Stub `VCP D6 ERR` → exit 8, no `setvcp` |
| REQ-PWR-004 | After an acknowledged off write: target read → success verified; a readable non-target reply → indeterminate (10); genuine silence → success unverified with `power.verified:false`; any other read failure → indeterminate (10). | Four stubs; one write and one read each; the human unverified line contains `sent, not verified`; the readable non-target message names the observed mode |
| REQ-PWR-005 | After an acknowledged standby write: target read → success verified; two reads of another mode → rejected; no usable read → indeterminate. | Stub: one different read is not enough for rejection; two are |
| REQ-PWR-006 | A timed-out write is never rewritten; only a target read is success; otherwise indeterminate. | Stub timeout with each read outcome; one `setvcp` |
| REQ-PWR-007 | A failure before or during the write keeps its exception-typed exit code; a refused write is 8 `ddc_failed` and is not retried or read back. | Table: resolve no match 3; resolve or pre-read timeout 8 `ddc_timeout`; ambiguity 4; missing/version 5; permission 6; lock busy 7; unparseable 8 `unresponsive`; refused 8 `ddc_failed`; `VCP D6 ERR` 8 `unsupported` |
| REQ-PWR-008 | `off` takes no positional argument; `--standby` is accepted only with the literal `off` subcommand, including a bare `--standby` with no command; every violation exits 2 before the TUI branch with zero calls. | Table test: `off dp`, `status --standby`, `switch --standby tb`, `tui --standby`, bare `--standby` on a TTY |
| REQ-PWR-009 | `off --json` emits one object with `command:"off"`, a `power` object, `outcome`, `changed`, and `error:null` for unverified success. | Schema test for verified, unverified, no-op (`observed` = pre-read, `verified:true`), indeterminate with an observed mode, and indeterminate without one |
| REQ-PWR-010 | TUI `o` on the input page opens a confirm; only `y` starts one off action; any other key, `m` included, cancels and is consumed; `m` does not open the menu page; `o` is ignored elsewhere. `o` and `y` are ordinary decoded keys. | Key test; one action per confirm; no menu page after `m` |
| REQ-PWR-011 | `PANEL_OFF` is entered only for an off success, an off no-op, or an off indeterminate with no observed value. A readable non-target reply stays `READY`. `r` runs one reconnect as `BUSY` with `busy_action:"reconnect"`; success clears `info` and returns `READY`, failure returns `PANEL_OFF` with `still no answer`; auto refresh stays suspended throughout, and `m` is consumed in `PANEL_OFF` so the menu page cannot open there. | Fake ops and fake clock; no poll during `PANEL_OFF`; `m` is ignored; reconnect-busy frame; a pre-write error stays on the existing error path |
| REQ-PWR-012 | There is no wake command and no write of `0xd6` value `0x01`. | Grammar/help scan; whole-suite argv scan |

## CLI surface — REQ-CLI

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-CLI-001 | `--help` lists commands, names and exit codes; exit 0; no device access. | Exit 0, zero calls |
| REQ-CLI-002 | `--version` prints the tool version; exit 0; no device access. | Exit 0, zero calls |
| REQ-CLI-003 | An unknown command, or no command on a non-TTY, → usage on stderr, exit 2, empty stdout. | Exit 2, stdout empty, zero calls |
| REQ-CLI-004 | Runs on Python 3.10+ with the standard library only. | `requires-python >= 3.10`, empty dependency list, no third-party import |
| REQ-CLI-005 | A non-numeric, zero or negative `--budget`/`--lock-timeout` → exit 2, zero calls. | Table test for `0`, `-1`, `abc` |
