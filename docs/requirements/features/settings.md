# Feature — settings page

Covers REQ-SET. This page writes only `0x10`, `0x12` and `0x62`. `off`
(`features/power.md`, VCP `0xd6`) is the other writing feature.

## What it edits

| Row | VCP | Range | Step |
| --- | --- | --- | --- |
| brightness | 0x10 | 0..max (100 on this panel) | 5 |
| contrast | 0x12 | 0..max | 5 |
| volume | 0x62 | 0..max | 5 |

The maximum comes from the panel's reply (`VCP 10 C 14 100` → value 14, max 100),
so the range is whatever the panel advertises, not a constant.

Not every advertised feature accepts a write: on this panel `0x10` and `0x12`
apply, while `0x62` (volume) returns success and keeps its value
(`research/panel-facts.md` F-11). A row like that snaps back to the read value
and the status line names it (`panel kept volume`). Nothing is guessed before
the read-back.

## Edit model

Edits are local until `enter`. Nothing is written while a key changes a value,
because every write is an NVRAM write on the panel and a held key would be a
write flood.

| Action | Effect |
| --- | --- |
| `j`/`k`, arrows | move the row cursor |
| `h`/`l`, left/right | pending ±5, clamped; the row shows `was N` |
| `enter` | write every changed feature once, then read each back |
| `r` | discard pending edits; no write |
| `m` | open the menu page; no write |
| `q` | quit; pending edits are discarded without a write |
| `esc` | return to the previous page; pending edits are discarded without a write |

## Apply and verification

One `setvcp --noverify` per changed feature, then one read per written feature,
following ADR-0004's rule that a write is only believed after a read-back.

| Evidence | Outcome | Exit (CLI) |
| --- | --- | --- |
| every written feature reads back the new value | success | 0 |
| a feature reads back a different value | rejected | 9 |
| a feature cannot be read back | indeterminate | 10 |

On the page the same three cases become three status lines; the values shown are
whatever was last read, so a rejected edit visibly snaps back.

## CLI parity

```
monitorctl set brightness 40
monitorctl set volume 20 --json
```

- Exactly one feature and one value per invocation.
- Value must be an integer inside 0..max; otherwise exit 2, no device access.
- A value equal to the current one is a no-op, exit 0, no write.
- `--json` prints the same `info` payload as `monitorctl info`, with `changed`
  reflecting whether a write happened.

## Edge cases

| Case | Behaviour |
| --- | --- |
| Panel does not support a row | The row shows `—` and rejects adjustment |
| Panel reports no maximum | Step stays 5, range 0..100 fallback |
| Apply partially succeeds | Each row's status is reported; exit 9 for the CLI |
| Monitor disappears mid-apply | Remaining rows are skipped, result indeterminate |
| Two invocations race | The tool lock serialises them; the second sees the first's value |
