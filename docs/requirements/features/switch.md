# Feature — input switching

Covers REQ-SWT, REQ-IDM, REQ-ERR.

## What it does

`monitorctl switch <name>` makes the Dell U2725QE display the host attached to
that input.

| Name | Aliases | VCP 0x60 |
| --- | --- | --- |
| `dp` | `displayport`, `dp1` | 0x0f |
| `hdmi` | `hdmi1` | 0x11 |
| `tb` | `thunderbolt`, `tb4` | 0x19 |

Values come from the panel's own capabilities string (F-02). HDMI exists on the
panel but has no host in v0.1.

## Sequence

1. Version guard (`ddcutil --version`, exit 5 on a non-3.x major).
2. Acquire the lock (ADR-0006).
3. Resolve by manufacturer + model + serial (ADR-0002). Zero → exit 3, more than
   one → exit 4.
4. Pre-read VCP 0x60. Equal to target → exit 0, no write.
5. One write: `ddcutil --bus N --noverify setvcp 60 0xNN`.
6. Settle 1.5 s, then read back.
7. Equal → exit 0. Different known input → settle 1.5 s, read once more.
8. Still different → exit 9. No usable read → exit 10.

**There is no second write.** A mismatch produces another read, not another
write: a rewrite can toggle an input that already landed, and the panel needs
time, not repetition.

## Verification semantics

A `ddcutil` write exit code means the request was delivered, not that the panel
applied it (ADR-0004).

| Observation after the write | Result | Exit |
| --- | --- | --- |
| First or second read equals target | success | 0 |
| Both reads show a different known input | rejected | 9 |
| Both reads fail, are unparseable, or time out | indeterminate | 10 |
| The write call itself times out | indeterminate, never rewritten | 10 |

Indeterminate is not failure. If a script reacts to failure by "switching back",
and the write did land, the panel ends up in the wrong place. Re-running the
same command is the safe reaction: the pre-read turns it into a no-op when the
switch landed.

## Edge cases

| Case | Behaviour |
| --- | --- |
| Already on target | exit 0, `changed:false`, zero writes |
| Target host powered off | exit 0; the panel shows no signal |
| `Auto Select` / `TBT Switch when PC Sleep` overrides the input | exit 9 after both reads; disable both in the OSD |
| Panel asleep and not answering | exit 8, message says to wake it or use the OSD |
| Panel powered off by `off` | exit 3, 6, 7 or 8, no write; the power button is the only wake path (`features/power.md`) |
| Panel moved to the other input between `detect` and the write | The bus may answer for nothing or the write may land on a stale bus; read-back fails → exit 10 (RISK-0002) |
| Two Dells attached | serial plus model picks one; duplicate identity → exit 4 |
