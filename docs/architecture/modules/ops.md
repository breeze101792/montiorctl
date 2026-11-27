# MOD-0003 — ops

**Purpose.** Own the workflow: lock, deadline, retries, idempotent switch,
verification, and classification into an `Outcome`.
**Must not:** parse ddcutil text, build argv, print, or call `sys.exit`.

- Dependencies: `types`, `ddc`.
- State: the lock descriptor, held for one invocation.
- Visibility: internal.

## PROVIDES

```
class Ops:
    def __init__(self, ddc: DdcUtil, *, clock=time.monotonic, sleep=time.sleep,
                 lock_path: Path | None = None, budget_s: float = 25.0,
                 lock_timeout_s: float = 10.0)
    def status(self, serial: str | None = None) -> StatusResult
    def switch(self, serial: str | None, target: InputSource) -> SwitchResult
    def set_power(self, serial: str | None, target: PowerMode) -> PowerResult
```

### switch

| Field | Content |
| --- | --- |
| Purpose | Make `target` the active input, or prove it already is |
| Parameters | `serial`: identity override; `target`: from `parse_input_name` |
| Returns | `SwitchResult` with `outcome` ∈ SUCCESS, NOOP, REJECTED, INDETERMINATE |
| Raises | pre-write failures only, as `types` exceptions |
| Preconditions | no other tool lock held |
| Postconditions | SUCCESS only after a read equalling the target; no write when the pre-read matches; at most one write and two verify reads |
| Side effects | at most one VCP 0x60 write; lock file; sleeps totalling ≤ 6 s |
| Timing | ≤ budget (default 25 s); typical 2–4 s |

### status

| Field | Content |
| --- | --- |
| Purpose | Read the active input |
| Returns | `StatusResult`; `input.name` may be `unknown` |
| Side effects | none on the device; takes the lock |
| Timing | ≤ budget; typical 2–3 s |

### set_power

| Field | Content |
| --- | --- |
| Purpose | Write one VCP `0xd6` value (Off or Standby), or prove it is already set |
| Parameters | `serial`: identity override; `target`: `PowerMode` from `parse_power_name` |
| Returns | `PowerResult` with `outcome` ∈ SUCCESS, NOOP, REJECTED (standby only) or INDETERMINATE and `verified` |
| Raises | `UnsupportedFeatureError` and typed `Ddc*` failures before or during the write, including a refused write; post-write read failures never raise |
| Preconditions | no other tool lock held |
| Postconditions | no write when the pre-read matches, with `observed` = pre-read and `verified:true`; at most one write; one read for Off, up to two for Standby |
| Side effects | at most one VCP `0xd6` write; lock file; one settle for Off, up to two for Standby |
| Timing | Off adds about 2 s after resolve; Standby about 4 s; both ≤ budget |

The Off-silence rule is ADR-0008. `set_power` never writes `0xd6` value `0x01`;
there is no wake path.

### info

| Field | Content |
| --- | --- |
| Purpose | Collect the read-only panel bundle: EDID facts, link facts, MCCS, feature samples |
| Returns | `InfoData`; every field optional |
| Side effects | none on the device; takes the lock; reads sysfs and up to five VCP features |
| Timing | 2–3 s typical; failures degrade to `None` fields, never an exception |
| Order | resolve → sysfs (local) → capability reads → feature reads |

Feature read failures are swallowed per feature: a panel that does not support
`0x62` is normal, not an error.

### set_features

| Field | Content |
| --- | --- |
| Purpose | Write changed feature values, then read each back |
| Parameters | `values: dict[int, int]`, only codes `0x10`, `0x12`, `0x62`; values already clamped by the caller |
| Returns | `SetResult(info, changed, outcome)`; `info` reflects the post-write reads |
| Raises | pre-write failures only (`DdcMissingError`, `MonitorNotFoundError`, `DdcBusyError`, `DdcAccessError`); post-write read failures become `INDETERMINATE` |
| Side effects | one `setvcp` per changed code, then one read per written code; takes the lock |
| Timing | ≤ budget; about 0.6 s per feature written |

Order: resolve → drop values equal to the last read → write each remaining code →
read each written code → classify. It never writes a code outside the three, and
never writes when the value already matches (REQ-SET-009).

## Policy constants (with sources)

| Constant | Value | Source |
| --- | --- | --- |
| Settle before first verify | 1.5 s | measured switch ~1.0 s (F-03) plus margin |
| Settle before second verify | 1.5 s | same |
| Verify reads, switch | 2 | REQ-SWT-003 |
| Verify reads, off | 1 | silence is expected after Off (ADR-0008) |
| Verify reads, standby | 2 | Standby keeps DDC alive (ADR-0008) |
| Writes | 1 | REQ-SWT-003 |
| Reads per invocation | ≤ 3 (pre-read + up to 2 verifies) | REQ-DIA-007 |
| Busy retries, pre-write calls only | 2 × 0.5 s | contention window 0–3 s (F-05) |
| Access retries, pre-write calls only | 1 × 1.0 s | udev "transitory EACCES on resume" (F-06) |
| Default budget | 25 s | > 2× worst measured cycle |
| Default lock timeout | 10 s | 10× the measured switch |

## Algorithm

```
lock(lock_timeout_s)                       # DdcBusyError on timeout
info = retry(ddc.resolve, serial)          # busy×2, access×1
cur  = retry(ddc.get_input, info)          # pre-write: exceptions propagate
if cur.vcp == target.vcp: return NOOP

try:
    retry(ddc.set_input, info, target)
except DdcTimeoutError:
    pass                                   # may have landed; never rewrite
except (DdcBusyError, DdcAccessError, DdcUnparseableError, DdcCommandError):
    raise                                  # nothing was sent
sleep(settle1)
return classify_after_write(info, target)

def classify_after_write(info, target):
    bad = None
    for wait in (0, settle2):
        sleep(wait)
        try: obs = ddc.get_input(info)      # no retries: the two reads are the retry
        except MonitorCtlError:             # timeout, busy, access, unparseable,
            continue                        # not-found or command — no evidence
        if obs.vcp == target.vcp: return SUCCESS(obs)
        if obs.name != "unknown": bad = obs
    return REJECTED(bad) if bad else INDETERMINATE()
```

Two rules the pseudocode encodes:

1. **After a write, every read failure becomes INDETERMINATE, never 3, 6, 7 or
   8.**
   The panel often stops answering for a moment exactly when the input moves
   (ADR-0004).
2. **A timed-out write still attempts one verify read**, because the write may
   have been delivered before the child was killed.

### set_power

```
lock(lock_timeout_s)
info = retry(ddc.resolve, serial)
prev = retry(ddc.get_power, info)       # None -> UnsupportedFeatureError
if prev.vcp == target.vcp:
    return NOOP(prev, observed=prev, changed=False, verified=True)
require_budget()

ack = True
try:
    retry(ddc.set_power, info, target)
except DdcTimeoutError:
    ack = False                          # may have landed; never rewrite

sleep(settle1)                           # 1.5 s, as for a switch

if target.vcp == POWER_OFF:
    read = read_power_once(info)         # one attempt only
    if read is TARGET: return SUCCESS(verified=True)
    if read is SILENCE and ack: return SUCCESS(verified=False)
    if read is OBSERVED_MODE: return INDETERMINATE(read)   # readable, non-target
    return INDETERMINATE(None)           # failed read, budget skip, or silence
                                         # after an unacknowledged write

bad = None
bad_count = 0
for wait in (0, settle2):                # two reads, switch rule
    sleep(wait)
    read = read_power_once(info)
    if read is TARGET: return SUCCESS(verified=True)
    if read is OBSERVED_MODE:
        bad = read
        bad_count += 1
return REJECTED(bad) if ack and bad_count == 2 else INDETERMINATE(bad)
```

An unacknowledged write (`ack` false) is never REJECTED, even if two standby
reads show another mode: only a read equal to the target can make it success.

`read_power_once` classifies each read into exactly one of four results:

| Result | Typed source |
| --- | --- |
| `TARGET` / `OBSERVED_MODE` | a `FeatureSample`; `None` from `VCP D6 ERR` is `FAILED`, not silence |
| `SILENCE` | `DdcTimeoutError`, `MonitorNotFoundError` (from `No displays found.`), or `DdcCommandError` whose raw text contains `Display not found` |
| `FAILED` | `DdcUnparseableError`, `DdcBusyError`, `DdcAccessError`, any other `DdcCommandError`, or `None` from `VCP D6 ERR` |
| `SKIPPED` | fewer than 0.5 s of budget remain, so no read is attempted |

`FAILED` and `SKIPPED` are never silence. After an acknowledged Off write they
produce INDETERMINATE (10); they never become success, and a post-write busy or
permission read failure is not exit 6 or 7.

The standby branch records a different mode only when both reads show one; a
single different read plus a failed read is indeterminate, not rejected.

Five rules govern power:

1. **Off uses one read.** The panel is about to stop answering; a second read is
   expected to fail and cannot overturn the first.
2. **Acknowledged Off + genuine silence is SUCCESS with `verified=False`.** This
   is the only success without a matching read-back (ADR-0008).
3. **One readable non-target Off reply is INDETERMINATE (10), not REJECTED.**
   One read is not two (ADR-0004); the panel answered, so the result is
   uncertain. `off` never emits REJECTED.
4. **Standby is verified like a switch.** Silence is not expected, so it is
   INDETERMINATE; two reads showing another mode are REJECTED.
5. **A timed-out write is unacknowledged.** Only a read equal to the target is
   success; a different mode, silence or a failed read is INDETERMINATE. It is
   never rewritten.

## Deadline

Every ddc call receives `timeout_s = min(per_call_default, remaining_budget)`.
If fewer than 0.5 s remain before a step, the operation stops: before a write
with exit 8, after a write with exit 10.

## REQUIRES

| From | What |
| --- | --- |
| `ddc.DdcUtil` | `version`, `resolve`, `get_input`, `set_input`, `get_power`, `set_power`, `get_feature`, `set_feature` |
| `types` | results, exceptions, `InputSource`, `PowerMode` |
| `fcntl`, `time`, `os`, `pathlib` | lock and time |
| `$XDG_RUNTIME_DIR` or `~/.cache/monitorctl` | lock directory |

## OWNS

- The lock descriptor and its lifetime.
- The deadline and every sleep.
- The retry counters and their classification.
- Turning evidence into an `Outcome`.

## INVARIANTS

| # | Invariant |
| --- | --- |
| 1 | The lock is held for the whole operation, sleeps included |
| 2 | A write never precedes the pre-read |
| 3 | At most one write per invocation |
| 4 | SUCCESS implies a post-write read equalled the target, except an acknowledged Off write followed by genuine silence (`verified=False`, ADR-0008); a NOOP sets `observed` to the pre-read and `verified=True` |
| 5 | REJECTED implies positive evidence: two post-write reads both returned a different value for an acknowledged switch/standby write, or one written feature read back a different value for `set`; `off` never returns REJECTED |
| 6 | Every post-write read failure yields INDETERMINATE, including `DdcBusyError` and `DdcAccessError`; the exception is an acknowledged Off write followed by genuine silence, which yields SUCCESS with `verified=False` |
| 7 | Every sleep is bounded by the remaining budget; a zero sleep is skipped |
| 8 | No retry is attempted after a write has been sent; the verify reads replace it |
| 9 | `set_power` never writes `0xd6` value `0x01`; there is no wake path |
| 10 | A timed-out power write is never rewritten; only a read equal to the target makes it SUCCESS |

## ERRORS

Pre-write and write-call failures propagate `types` exceptions unchanged, so
exit 3, 4, 5, 6, 7 or 8 is chosen by exception class; a write timeout is the
exception, handled as unacknowledged. Post-write: converts every read exception
into `INDETERMINATE`, including `DdcBusyError` and `DdcAccessError`, except an
acknowledged Off write followed by genuine silence, which becomes
`SUCCESS(verified=False)`. A write timeout becomes `INDETERMINATE` unless a read
equals the target. A lock timeout becomes `DdcBusyError`. An expired budget
before the write becomes `DdcTimeoutError`. An expired budget after the write
skips the read and yields `INDETERMINATE`. A `get_power` reply of `None` becomes
`UnsupportedFeatureError` before any write; after a write it is a failed read,
not silence.

## CONCURRENCY

One instance per process. `fcntl.flock(LOCK_EX | LOCK_NB)` in a 0.1 s poll loop
until `lock_timeout_s`. The descriptor is closed on exit, so a `SIGKILL` cannot
leave the lock held. The file is opened with `O_CREAT|O_NOFOLLOW|O_CLOEXEC`,
mode 0600, inside a directory the user owns (ADR-0006).

## RESOURCES

One descriptor, at most 12 subprocess calls, at most 6 s of sleeping. `off` uses
one write, one read and 1.5 s; `--standby` uses one write, up to two reads and
up to 3 s.

## VERIFICATION

| Clause | Method | Test |
| --- | --- | --- |
| No write when already on target | fake runner | T-1020 |
| Success only on a matching read | fake runner | T-1021 |
| Rejected after two known-different reads, one write | fake runner | T-1022 |
| Post-write read failures → indeterminate | fake runner | T-1023 |
| Write timeout never rewritten | fake runner | T-1024 |
| Busy/access retry sequences on every call | fake runner, fake clock | T-1025 |
| Deadline arithmetic, call and sleep bounds | fake runner, fake clock | T-1026 |
| Lock contention and release on exit | two descriptors, temp dir | T-1027 |
| Sleep sequence | fake clock | T-1028 |
| Off/standby pre-read, no-op, unsupported | fake runner | T-6003, T-6019 |
| Off verified, readable non-target indeterminate, unverified | fake runner | T-6004, T-6005, T-6006 |
| Failed reads that are not silence | fake runner | T-6018 |
| Standby verified, rejected, indeterminate | fake runner | T-6007 |
| Power write timeout and refused write | fake runner | T-6008 |
| On-target latency and idempotence | on target | T-1051 |
| On-target off and standby | on target | T-6016, T-6017 |
