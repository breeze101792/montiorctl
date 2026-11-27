# ADR-0004 — One write, confirmed by read-back; indeterminate is not failure

Status: accepted. Amended by ADR-0008 for VCP `0xd6` = `0x04` (Off).

## Context

`ddcutil setvcp` exit 0 means the request left the host without an I/O error. It
does not mean the panel applied it. Two OSD settings can override the input
afterwards (`Auto Select`, `TBT Switch when PC Sleep`), and the input change
disturbs the DDC link exactly when the next read wants to run.

Measured: the write call returns in 0.3–1.0 s and the panel is visibly switched
about 1 s later. A 0.5 s settle is therefore shorter than the operation it waits
for, which would report a landed switch as rejected.

## Decision

1. **One write per invocation, never two.** A rewrite can toggle an input that
   already landed.
2. Settle 1.5 s before each of up to two verify reads.
3. Classify only on evidence: a read equal to the target is success; two reads
   showing a different *known* input is rejected; everything else is
   indeterminate. ADR-0008 adds two exceptions for Off (`0xd6` = `0x04`): an
   acknowledged write followed by genuine silence is success unverified, and a
   single readable non-target reply is indeterminate rather than rejected.
   Off never exits 9.
4. **After a write has been sent, every read failure is indeterminate**, never
   exit 3, 6, 7 or 8 — the link is expected to be unreliable for a moment. A
   post-write read-back never yields 6 or 7. The Off-silence exception is the
   only case that is success instead.
5. A timed-out write is still followed by one verify read.

| Evidence | Outcome | Exit |
| --- | --- | --- |
| pre-read equals target | no-op, no write | 0 |
| a post-write read equals target | success | 0 |
| two post-write reads show a different known input | rejected | 9 |
| one readable non-target reply after an Off write (`0xd6` = `0x04`) | indeterminate (ADR-0008) | 10 |
| no usable post-write read | indeterminate | 10 |
| genuine silence after an acknowledged Off write (`0xd6` = `0x04`) | success, unverified | 0 (ADR-0008) |
| a post-write read fails without a no-reply | indeterminate | 10 |
| write timed out and no read equals the target | indeterminate | 10 |

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| Trust `setvcp` exit 0 | Reports success when the OSD overrides the input |
| Retry the write on mismatch or timeout | The first write may have landed; the retry toggles it back |
| 0.5 s settle | Shorter than the measured switch, so the first read races it |
| Let ddcutil verify (`setvcp` without `--noverify`) | Doubles call time and still cannot separate "not applied" from "not readable" |
| Report an unverifiable write as rejected | A lie that invites a corrective switch |

## Consequences

- A switch costs one write and up to three reads, with 3.0 s of sleeping.
- Exit 9 requires two independent reads for switch and standby, so a single
  racing read cannot produce a false rejection. `off` never exits 9: it gets one
  read, and a readable non-target reply is indeterminate (ADR-0008).
- Scripts treat 10 as "re-run the same command"; the pre-read makes that safe.
  The one exception is `off`: after an Off exit 10, do not re-run. The first
  run's single read is the whole evidence, and a re-run repeats the same
  one-read test; use the monitor's power button (ADR-0008).
