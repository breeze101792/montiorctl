# Feature — power off and standby

Covers REQ-PWR. Writes VCP `0xd6` at most once. This is the only feature whose
success can rest on silence rather than a matching read-back (ADR-0008).

## What it does

| Mode | CLI | TUI | VCP `0xd6` |
| --- | --- | --- | --- |
| off (default) | `monitorctl off` | `o`, then `y` | `0x04` |
| standby | `monitorctl off --standby` | not exposed; CLI only | `0x02` |

`0x05` Off (soft) is not a target. A panel that reports `0x05` is not in the
requested state and receives one write of `0x04`.

There is no `on` or wake command. A panel that is off stops answering DDC/CI;
waking it over DDC would require disabling DDC/CI in the OSD, which removes the
tool's control path. The monitor's power button is the wake path.

## Sequence

1. Version guard, lock, resolve by manufacturer + model + serial (ADR-0002).
2. Pre-read `ddcutil --bus N --terse getvcp d6`.
3. `VCP D6 ERR` on the pre-read → exit 8, `unsupported`, no write.
4. Pre-read equals the target → no-op, exit 0, no write.
5. One write: `ddcutil --bus N --noverify setvcp d6 0xNN`.
6. Settle 1.5 s, then read back: once for Off, up to twice for Standby.
7. Classify by the table below.

The write is never repeated within one invocation. A re-run is a new invocation:
it may write again if the panel is readable and not already at the target. When
the panel is already off, the re-run exits 3, 6, 7 or 8 because there is nothing
to read. That is not evidence that the first `off` failed. After an Off exit 10,
do not re-run at all; use the monitor's power button.

## Silence and failed reads

Silence is a **no-reply**, and only a no-reply counts. For the Off read-back,
silence is exactly one of:

| No-reply form | Raised as |
| --- | --- |
| the read timed out (child killed at its timeout) | `DdcTimeoutError` |
| ddcutil reported `No displays found.` | `MonitorNotFoundError` |
| ddcutil reported `Display not found` | `DdcCommandError` whose raw text contains `Display not found` |

Everything else is a **failed read**, not silence:

- `VCP D6 ERR` (the reply parses to no value);
- a malformed or unparseable reply (`DdcUnparseableError`);
- `DdcBusyError`;
- `DdcAccessError`;
- a read skipped because fewer than 0.5 s of budget remain (no attempt was made);
- any other typed failure.

After an acknowledged Off write, each of these is the same indeterminate result:

| Post-write read outcome | `power.observed` | Outcome | Exit |
| --- | --- | --- | --- |
| `VCP D6 ERR` | null | indeterminate | 10 |
| malformed or unparseable reply | null | indeterminate | 10 |
| `DdcBusyError` | null | indeterminate | 10 |
| `DdcAccessError` | null | indeterminate | 10 |
| read skipped by the budget | null | indeterminate | 10 |

After an acknowledged Off write, a failed read is indeterminate, exit 10. It is
never success. A busy or permission failure on the post-write read-back is exit
10, never success and never 6 or 7; exits 6 and 7 on a write mean the write call
itself failed with that typed exception, and no read-back follows.

The exact text ddcutil emits when a panel has just gone dark is not yet measured
(F-09). If the panel emits another no-reply form, it is treated as a failed read
(exit 10) until T-6016 records the form and this table is extended.

## Verification and outcome

A `ddcutil` write exit code means the request was delivered, not that the panel
applied it (ADR-0004). Power-off changes what silence means.

A readable reply showing another power mode includes `0x01` On, `0x02` Standby,
`0x03` Suspend, `0x05` Off (soft), and any unmapped byte.

| Target | Write | Evidence after the settle | Outcome | `power.verified` | `changed` | Exit | `error.code` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| off | rc 0 | read is `0x04` | success | true | true | 0 | null |
| off | rc 0 | readable reply shows another mode | indeterminate | false | false | 10 | `verify_failed` |
| off | rc 0 | silence (the three no-reply forms above) | success | false | true | 0 | null |
| off | rc 0 | failed read (not silence) | indeterminate | false | false | 10 | `verify_failed` |
| off | timed out | read is `0x04` | success | true | true | 0 | null |
| off | timed out | readable reply shows another mode | indeterminate | false | false | 10 | `verify_failed` |
| off | timed out | silence | indeterminate | false | false | 10 | `verify_failed` |
| off | timed out | failed read (not silence) | indeterminate | false | false | 10 | `verify_failed` |
| off | rc ≠ 0 | no read attempted | error, `ddc_failed` | false | false | 8 | `ddc_failed` |
| standby | rc 0 | a read is `0x02` | success | true | true | 0 | null |
| standby | rc 0 | two reads each show another mode | rejected | false | false | 9 | `rejected` |
| standby | rc 0 | any other combination of reads | indeterminate | false | false | 10 | `verify_failed` |
| standby | timed out | a read is `0x02` | success | true | true | 0 | null |
| standby | timed out | otherwise | indeterminate | false | false | 10 | `verify_failed` |
| standby | rc ≠ 0 | no read attempted | error, `ddc_failed` | false | false | 8 | `ddc_failed` |
| off or standby | none (pre-read equals the target) | no post-write read; the pre-read is the evidence | noop | true | false | 0 | null |

Failures before or during the write are typed by exception class. They write
nothing:

| Stage | Failure | Exit | `error.code` |
| --- | --- | --- | --- |
| resolve | no display answered (`No displays found.` or no identity match) | 3 | `monitor_not_found` |
| resolve | timed out | 8 | `ddc_timeout` |
| resolve | more than one identity match | 4 | `ambiguous` |
| version guard | ddcutil missing or major version outside 3.x | 5 | `ddcutil_missing` / `ddcutil_version` |
| lock, a pre-write call, or the write call | permission denied | 6 | `permission_denied` |
| lock, a pre-write call, or the write call | lock timeout or DDC contention | 7 | `busy` |
| pre-read | timed out, or budget exhausted before the write | 8 | `ddc_timeout` |
| pre-read | reply is malformed or unparseable | 8 | `unresponsive` |
| pre-read | `Display not found` (rc 1) | 8 | `ddc_failed` |
| resolve or pre-read | any other rc ≠ 0 command failure | 8 | `ddc_failed` |
| pre-read | `No displays found.` | 3 | `monitor_not_found` |
| pre-read | `VCP D6 ERR` | 8 | `unsupported` |
| write | rc ≠ 0 (not a timeout) | 8 | `ddc_failed` |
| — | unexpected exception | 8 | `internal` |

A timeout **on the write** is not in this table. It is unacknowledged: one
read-back follows, and only a read equal to the target makes it success;
otherwise the result is indeterminate (10). It is never rewritten.

The rules behind the outcome table:

- **Off uses one read-back, not two.** The panel is expected to stop answering
  as soon as it turns off. A second read would usually fail, and a failure
  cannot overturn a definite answer from the first read.
- **One readable non-target reply after Off is indeterminate, not rejected.**
  ADR-0004 requires two independent reads before a mismatch is positive
  evidence. Off gets one read, so one readable reply is not enough for 9. The
  panel is readable, which means the state is uncertain, not refused. The
  message names the observed mode. A re-run repeats the same single-read
  evidence, so the remedy is the monitor's power button, not another write.
- **Genuine silence after an acknowledged Off write is success, unverified.**
  The write reached the panel (`rc 0`), and losing the DDC reply is the expected
  result of Off. Reporting exit 10 would invite a retry that cannot add a second
  read to the same write; reporting 9 would claim a failure the evidence does
  not support. The human line says `sent, not verified`; JSON sets
  `power.verified:false` and `error:null`.
- **A failed read that is not silence is indeterminate.** The panel may be on
  and the bus may be wedged (busy, permission, unparseable, `VCP D6 ERR`) or the
  budget may have skipped the read. None of these is evidence that the panel
  went dark, and exiting 6 or 7 would claim a typed failure the write does not
  support.
- **Standby is verified like a switch.** Standby normally keeps DDC/CI alive, so
  silence is not expected. Up to two reads, each after a 1.5 s settle, apply:
  either read equal to `0x02` is success; two reads showing another mode are
  rejected; anything else is indeterminate.
- **A timed-out write is not acknowledged.** Only a read equal to the target can
  turn it into success. A different mode, silence or a failed read is
  indeterminate, because the request may still arrive. It is never rewritten.
- **A refused write is exit 8.** `rc ≠ 0` (not a timeout) means ddcutil refused
  the command; nothing changed and no read-back follows.

`changed` is true for an off success, verified or unverified, and for a standby
success. It is false for a no-op, a rejection and an indeterminate result, even
though a write was sent.

## CLI surface

```
monitorctl [GLOBAL] off [--standby] [--json] [--serial S]
```

| Item | Rule |
| --- | --- |
| `off` | writes `0xd6` = `0x04`; default |
| `--standby` | accepted only with the literal `off` subcommand; writes `0xd6` = `0x02` |
| extra positional | exit 2, usage on stderr, zero ddcutil calls |
| `--standby` with no subcommand | `monitorctl --standby` on a TTY is exit 2, not the TUI; rejected before the TUI branch |
| `--standby` on another command | `status --standby`, `switch --standby`, `tui --standby` → exit 2, zero ddcutil calls; it is not a global flag |
| `--json` | global; emits the object in `contracts/schemas.md` |
| `--serial` | applies as for every command |

Human stdout, one line:

| Situation | Line |
| --- | --- |
| off verified | `powered off (0x04)` |
| off already set | `already off (0x04)` |
| off unverified | `powered off (0x04); sent, not verified` |
| off indeterminate, readable reply | `write sent; monitor shows On (0x01), could not verify Off (0x04)` |
| off indeterminate, no readable reply | `write sent; could not verify power mode` |
| standby verified | `on standby (0x02)` |
| standby already set | `already on standby (0x02)` |
| standby rejected | `monitor shows On (0x01), requested Standby (0x02)` |
| standby indeterminate | `write sent; could not verify power mode` |

There is no `off rejected` line: Off never exits 9.

In human mode, exit 8 writes no stdout. Its message names the cause. `_classify`
in `src/monitorctl/cli.py` dispatches on the exception class, not on the command
or phase, so the remedy follows the class:

| Exception class | Exit | Remedy on stderr |
| --- | --- | --- |
| `MonitorNotFoundError` | 3 | none beyond the message |
| `AmbiguousMonitorError` | 4 | message appends `; pass --serial` |
| `DdcMissingError` | 5 | `install ddcutil, then retry` |
| `DdcVersionError` | 5 | `install a ddcutil 3.x release, then retry` |
| `DdcAccessError` before or during the write | 6 | `add the user to group i2c, check the udev rule, then re-login` |
| `DdcBusyError` from the lock, a pre-write call, or the write call | 7 | none beyond the message |
| `DdcTimeoutError` before the write | 8 | `wake the monitor or use its OSD, then retry` |
| `DdcUnparseableError` before the write | 8 | `wake the monitor, then retry; run monitorctl detect to check the link` |
| `DdcCommandError` from a pre-read or a refused write | 8 | `run ddcutil detect to see what the device reports` |
| `UnsupportedFeatureError` from a pre-read `VCP D6 ERR` | 8 | `the panel does not report VCP 0xd6; use the OSD` |
| unexpected exception | 8 | none |

An indeterminate power result uses `error.code:"verify_failed"` with the message
`power mode not verified`, or the `write sent; monitor shows …` line when a
readable reply names another mode.

## JSON

`--json` emits the shared object (`contracts/schemas.md`) with `command:"off"`.
`requested`, `previous` and `observed` at the top level are null; the power data
is in the `power` object:

```
"power":{"requested":{"name":"off","vcp":4},
         "previous":{"name":"on","vcp":1},
         "observed":null,"verified":false}
```

`power.requested.name` is `off` or `standby`. `power.observed.name` is `on`,
`standby`, `suspend`, `off`, `off_soft` or `unknown`, with the raw byte in
`vcp`. `changed` is true for success, false for no-op, rejected and
indeterminate.

**No-op exception.** A no-op has no post-write read. Its `power.observed` is the
pre-read, `power.previous` is the same pre-read, `power.verified` is `true` and
`changed` is `false`. This is the one case where `observed` is not "the last
read-back after the write"; the general definition in `contracts/schemas.md`
and `architecture/data-model.md` names this exception explicitly.

`error` is null on exit 0. Otherwise `error.code` is `rejected` (9, standby
only), `verify_failed` (10), or one of the typed pre-write codes from the table
above: `monitor_not_found` (3), `ambiguous` (4), `ddcutil_missing` or
`ddcutil_version` (5), `permission_denied` (6), `busy` (7), `ddc_timeout`,
`unresponsive`, `ddc_failed`, `unsupported` or `internal` (8).

On a failure before any write, the object still carries `power.requested` for
the attempted mode, with `power.previous` and `power.observed` null and
`power.verified:false`; `changed` is false.

## TUI surface

One key on the input page, one confirm, one post-off state.

| Step | Behaviour |
| --- | --- |
| `o` on the input page, `READY` | opens the confirm; no DDC call |
| Prompt | `LAST` line reads `power off the panel?  y confirm; any other key cancels`; no timestamp |
| `y` | starts one `off` action; the worker is busy until it finishes |
| Any other key while prompting, `m` included | cancels the prompt and is consumed; `m` does not open the menu page; the key has no other effect, so `q` needs a second press to quit; `Ctrl-C` still quits now |
| `o` on another page, while busy, in `PANEL_OFF`, or on the menu page | ignored |
| Busy | badge `[..]`; `LAST` reads `turning off…`; footer hint `q quit` |

`o` and `y` are ordinary decoded characters, not terminal sequences. `o` is
matched only on the input page in `READY`; `y` is matched only while the confirm
is open.

After the action:

| Result | Phase | Badge |
| --- | --- | --- |
| off success (verified or unverified) | `PANEL_OFF` | `[off]` |
| off no-op | `PANEL_OFF` | `[off]` |
| off indeterminate, `power.observed` is set (a readable reply showed another mode) | stays `READY` with the indeterminate status line | `[?]` |
| off indeterminate, `power.observed` is null (no observed value: silence on an unacknowledged write, a failed read, or a budget-skipped read) | `PANEL_OFF` | `[?]` |

Apart from the no-op (the panel answered `0x04`), a readable panel is never
`PANEL_OFF`. A readable panel here means a read that returned a power mode; a
`VCP D6 ERR`, an unparseable reply, `DdcBusyError`, `DdcAccessError`, or a
skipped read returns no `observed` value and therefore enters `PANEL_OFF`. An
Off indeterminate whose read showed a live panel keeps the list usable, because
the panel answered and a page change or a retry is still possible.

`PANEL_OFF` is a phase, not a page. It replaces the body:

| Result | First body line | Badge |
| --- | --- | --- |
| off verified or no-op | `panel off` | `[off]` |
| off unverified | `panel off (sent, not verified)` | `[off]` |
| off indeterminate, no observed value | `panel may be off (unverified)` | `[?]` |
| reconnect failed | `still no answer` | `[?]` |

The second body line is always `press r to reconnect; the monitor's power button
turns it back on`. The footer carries only the hint `r reconnect  q quit`, right-aligned to the last inner
column. `PANEL_OFF` uses exactly two badges: `[off]` and
`[?]`; there is no third variant. The menu page does not open in `PANEL_OFF`: `m` is consumed there.

- Auto refresh is suspended in `PANEL_OFF`, so a dead bus is not polled. It is
  also paused while the confirm is open; cancelling resumes it.
- A no-op off (the pre-read was `0x04`) enters `PANEL_OFF` too: no write, but the
  panel is already off, so polling would only fail.
- `r` runs one `status` on the worker. While it runs the phase is `BUSY` with
  `busy_action:"reconnect"` and the previous phase (`PANEL_OFF`) remembered: the
  badge is `[..]`, the body reads `reconnecting…`, and the footer is `q quit`.
  Success clears the cached `info` (so a stale `power: On` cannot survive),
  returns to `READY`, and sets the status `reconnected to <input> (0xNN)`.
  Failure returns to the phase the reconnect started from: `PANEL_OFF` keeps the
  first line `still no answer`, and a reconnect from `NO_MONITOR` stays there.
  Reconnect failure never becomes `NO_MONITOR`, because the reason for the
  silence is known.
- An Off indeterminate with a readable non-target reply stays `READY` with the
  ordinary indeterminate status; the message names the observed mode.
- A pre-write failure (no answer, busy, unsupported) uses the existing error
  path; no off write was sent. `NO_MONITOR` for a resolve that found no display
  (exit 3); otherwise a `READY` error status.
- Standby is not exposed in the TUI. One key and one destructive action are the
  whole surface; `--standby` is scripted.

## Edge cases

| Case | Behaviour |
| --- | --- |
| Pre-read is `0x04` | no-op, exit 0, `changed:false`, `power.observed` = pre-read, `power.verified:true` |
| Pre-read is `0x02` for `off` | one write of `0x04`; a later read of `0x02` is indeterminate (10), and the message names Standby |
| Panel already off, `detect` finds no display | exit 3, no write; a second `off` can look like this |
| Panel answers `detect`, pre-read fails | typed exit 3, 6, 7 or 8, no write; the message names the cause |
| No reply after an acknowledged off write | success unverified, exit 0, `error:null` |
| Busy, permission, unparseable or `VCP D6 ERR` on the off read-back | indeterminate, exit 10; not success, not 6/7 |
| Read skipped because the budget ran out | indeterminate, exit 10; not silence |
| No reply after standby | indeterminate, exit 10 |
| Write times out | one write only; target read → success; otherwise exit 10 |
| Panel reports `VCP D6 ERR` on the pre-read | exit 8, `unsupported`, no write |
| Panel reports `VCP D6 ERR` on the read-back | indeterminate, exit 10 |
| Panel refuses `0x02` | exit 8, `ddc_failed`; nothing changed |
| Panel accepts `0x02` but stays On | two reads show `On`; rejected, exit 9 |
| Panel accepts `0x04` but stays On | one read shows `On`; indeterminate, exit 10 |
| Panel reports `0x05` Off (soft) | not the target; one write of `0x04`; a read-back of `0x05` is indeterminate for off, rejected only after two reads for standby |
| `--standby` on a panel that is Off | the panel may not answer; a refused write is exit 8, silence is exit 10; wake it first |
| Panel on the other input | off still applies; the tool does not switch input |
| Second invocation during the settle | waits on the lock, then reads; a non-answering panel gives exit 3, 6, 7 or 8 |

## Non-goals

| Item | Why |
| --- | --- |
| `on` / wake over DDC | A panel that is off stops answering; DDC/CI must be enabled in the OSD, which defeats the purpose |
| Brightness | Still out of scope (`scope.md`) |
| Standby in the TUI | One destructive key; standby is for scripts |
| Scheduled or idle-off | A daemon is out of scope; the user's keybind or timer calls `off` |

## Acceptance criteria

| ID | Requirement | Acceptance |
| --- | --- | --- |
| REQ-PWR-001 | `off` writes VCP `0xd6` value `0x04` once; no other feature; a pre-read of `0x04` writes nothing. | Stub: pre-read then one `setvcp d6 04`; pre-read `04` → zero writes, exit 0 |
| REQ-PWR-002 | `off --standby` writes `0xd6` value `0x02` once; a pre-read of `0x02` writes nothing. | Stub: one `setvcp d6 02`; pre-read `02` → zero writes |
| REQ-PWR-003 | Both modes pre-read `0xd6`; `VCP D6 ERR` exits 8 `unsupported` with zero writes. | Stub `VCP D6 ERR` → exit 8, no `setvcp` |
| REQ-PWR-004 | After an acknowledged off write: target read → success verified; a readable non-target reply → indeterminate (10); genuine silence → success unverified with `power.verified:false`; any other read failure → indeterminate (10). | Four stubs; one write and one read each; the unverified line contains `sent, not verified`; the readable non-target message names the observed mode |
| REQ-PWR-005 | After an acknowledged standby write: target read → success verified; two reads of another mode → rejected; no usable read → indeterminate. | Stub: one different read is not enough for rejection; two are |
| REQ-PWR-006 | A timed-out write is never rewritten; only a target read is success; otherwise indeterminate. | Stub timeout with each read outcome; one `setvcp` |
| REQ-PWR-007 | A failure before or during the write keeps its exception-typed exit code; a refused write is 8 `ddc_failed` and is not retried or read back. | Table: resolve no match 3; resolve or pre-read timeout 8 `ddc_timeout`; ambiguity 4; missing/version 5; permission 6; lock busy 7; unparseable 8 `unresponsive`; refused 8 `ddc_failed`; `VCP D6 ERR` 8 `unsupported` |
| REQ-PWR-008 | `off` takes no positional argument; `--standby` is accepted only with the literal `off` subcommand, including a bare `--standby` with no command; every violation exits 2 before the TUI branch with zero calls. | Table test: `off dp`, `status --standby`, `switch --standby tb`, `tui --standby`, bare `--standby` on a TTY |
| REQ-PWR-009 | `off --json` emits one object with `command:"off"`, a `power` object, `outcome`, `changed`, and `error:null` for unverified success. | Schema test for verified, unverified, no-op (`observed` = pre-read, `verified:true`), indeterminate with an observed mode, and indeterminate without one |
| REQ-PWR-010 | TUI `o` on the input page opens a confirm; only `y` starts one off action; any other key cancels; `o` is ignored elsewhere. `o` and `y` are ordinary decoded keys. | Key test; one action per confirm |
| REQ-PWR-011 | `PANEL_OFF` is entered only for an off success, an off no-op, or an off indeterminate with no observed value. A readable non-target reply stays `READY`. `r` runs one reconnect as `BUSY` with `busy_action:"reconnect"`; success clears `info` and returns `READY`, failure returns `PANEL_OFF` with `still no answer`; auto refresh stays suspended throughout. | Fake ops and fake clock; no poll during `PANEL_OFF`; reconnect-busy frame; a pre-write error stays on the existing error path |
| REQ-PWR-012 | There is no wake command and no write of `0xd6` value `0x01`. | Grammar/help scan; whole-suite argv scan |
