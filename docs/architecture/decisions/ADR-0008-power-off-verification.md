# ADR-0008 — A power-off write is believed when the panel goes silent

Status: accepted. Amends ADR-0004 for VCP `0xd6` = `0x04` only.

## Context

ADR-0004 makes a write believable only after a read-back equal to the target.
That rule fits a switch and a settings write, because the panel stays readable
and a mismatch is positive evidence.

A hard-off write is different. It removes the DDC/CI reply. After an acknowledged
Off write the panel is *expected* to stop answering, so silence cannot be
classified as indeterminate without inventing a failure. It also cannot be
ignored: `setvcp --noverify` exit 0 proves delivery, not application.

The panel's DDC/CI behaviour in sleep and off is untested (`research/panel-facts.md`
F-09). No Off or Standby write was made at design time.

## Decision

1. Pre-read `0xd6`; equal to the target is a no-op with no write. The no-op
   records the pre-read in `power.previous` and `power.observed`, sets
   `verified:true` and `changed:false`; there is no post-write read.
2. One write, never repeated. Settle 1.5 s.
3. **Off (`0x04`) uses one read-back attempt.** The panel is about to stop
   answering; a second read is expected to fail and cannot overturn the first.
4. **Silence means no reply, and nothing else.** For the Off read-back, silence
   is exactly: a read timeout, `Display not found`, or `No displays found.` A
   `VCP D6 ERR` reply, a malformed or unparseable reply, `DdcBusyError`,
   `DdcAccessError`, or a read skipped because the budget ran out is a *failed
   read*, not silence. A post-write read-back busy or permission failure is
   indeterminate (10); exits 6 and 7 on a write mean the write call itself
   failed with that typed exception.
5. **Off classification:**
   - read equals `0x04` → success, `verified:true`, exit 0;
   - a readable reply shows another power mode → **indeterminate, exit 10**;
   - genuine silence after an acknowledged write → **success,
     `verified:false`, exit 0**. The human line says `sent, not verified`.
     `error` is null;
   - any failed read that is not silence → **indeterminate, exit 10**.
6. **A single readable non-target reply is not a rejection.** ADR-0004 requires
   two independent reads before a mismatch is positive evidence. Off gets one.
   The panel is readable, so the state is uncertain, not refused; the message
   names the observed mode. A re-run repeats the same single-read evidence, so
   the remedy is the monitor's power button.
7. **Standby (`0x02`) uses the switch rule:** up to two reads, each after a
   1.5 s settle. Either read equal to `0x02` is success; two reads showing
   another mode are rejected (9); anything else is indeterminate (10). Silence
   is not expected for standby, so it is not success. Standby is the only power
   mode that can exit 9.
8. **A timed-out write is not acknowledged.** Only a read equal to the target
   can make it success. A different mode, silence or a failed read is
   indeterminate (10). It is never rewritten.
9. A refused write (`rc ≠ 0`, not a timeout) is exit 8. Nothing was applied.
10. **Pre-write failures keep their exception-typed exit codes.** No matching
    display from the resolve is 3; a resolve or pre-read timeout is 8
    `ddc_timeout`; ambiguity 4; ddcutil missing or bad version 5; permission
    6; lock busy 7; an unparseable reply, refused write or unsupported feature
    before the write is 8 with `unresponsive`, `ddc_failed` or `unsupported`.
    They are not normalised to 8 and they write nothing.
11. Silence before a write is never read as "already off". A resolve that finds
    no display is exit 3; a resolve failure of another type takes the typed code
    from item 10; neither writes.

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| Report an acknowledged, silent Off as exit 10 | Exit 10 tells a script to re-run. The re-run cannot verify, and with the panel off it exits 3, 6, 7 or 8. The loop never ends. |
| Report an acknowledged, silent Off as rejected (9) | A lie: the write may have landed, and the remedy for 9 is a corrective write or OSD check that cannot help. |
| Report one readable non-target Off reply as rejected (9) | One read is not two (ADR-0004). The panel answered, so the state is uncertain rather than refused; a re-run repeats the same single-read evidence. The power button is the remedy. |
| Count a failed read as silence | `VCP D6 ERR`, an unparseable reply, a busy or permission failure, or a budget-skipped read is positive evidence that the panel did not give a no-reply. Making it success would report a panel off while it may be on and the bus is wedged. |
| Require two read-backs after Off | The second read is expected to fail. It turns a definite first answer into silence and doubles the settle. |
| Trust `setvcp` exit 0 for both modes | Standby can fail while the panel still answers; its read-back is available and must be used. |
| Add an `on`/wake command | A panel that is off does not answer DDC/CI. Waking over DDC would require disabling DDC/CI in the OSD, which removes the tool's control path. |
| Treat a pre-read failure as "already off" | No evidence. It may be unplugged, asleep, or on a dead bus. |
| Normalise every pre-write failure to 8 | It erases the distinction between a missing monitor (3), ambiguity (4), a missing binary (5), permission (6), contention (7) and a genuine ddcutil failure (8), which the remedies depend on. |

## Consequences

- `off` is the only command that can exit 0 without a read-back equal to the
  target. `power.verified:false` and the human suffix `sent, not verified` mark
  that case.
- ADR-0004's "SUCCESS implies a matching read-back" invariant gains exactly one
  exception: an acknowledged Off write followed by silence.
- `off` never exits 9. A single readable non-target reply is indeterminate (10)
  and names the observed mode. Only standby can exit 9.
- A second `off` may exit 3, 6, 7 or 8 because the panel is already off. Scripts
  must not treat that as evidence the first `off` failed.
- **After an Off exit 10, do not re-run.** The first run's single read is the
  whole evidence; a re-run starts a new write and repeats the same one-read
  test, so it cannot add certainty. Use the monitor's power button. This is the
  one exception to "exit 10 means re-run the same command".
- Standby remains fully verifiable and can exit 9 or 10.
- A panel that answers Off with a different mode is exit 10, not 9; the 1.5 s
  settle is still the guard against a late transition.
- The exact no-reply text ddcutil emits after Off is unmeasured (F-09). The
  contract accepts a timeout, `Display not found` or `No displays found.`; any
  other no-reply form is treated as a failed read (10) until T-6016 records it.
