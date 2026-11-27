# IF-0003 — ddcutil protocol and invocation

The contract with the outside world on the device side. Everything here was
observed on the target machine on 2026-11-09 unless marked otherwise.
Evidence index: `research/panel-facts.md`.

## Monitor and link

| Item | Value | Source |
| --- | --- | --- |
| Monitor | Dell UltraSharp U2725QE, 27" 4K | EDID |
| EDID manufacturer | `DEL` (0x10AC) | EDID bytes 8–9 |
| Product code | 0x4363 | EDID bytes 10–11 |
| EDID serial | `6GBQPF4` | EDID descriptor 0xFF |
| Manufacture | 2026 week 11, EDID 1.4 | EDID bytes 16–19 |
| MCCS version | 2.1 | `ddcutil detect` |
| Host link | DisplayPort, `card1-DP-1`, RTX 4060 Ti, Nvidia 615.78.08 | sysfs / lspci |
| Other inputs | 1× HDMI, 1× Thunderbolt 4 | Dell U2725QE user guide, p.15 |
| DDC permission | `/dev/i2c-N` `crw-rw----+ root i2c`, uaccess ACL | `ls -l` |

## VCP 0x60 — Input Source

| Value | Input | Verification |
| --- | --- | --- |
| 0x0f | DisplayPort-1 | monitor `capabilities` lists `0f: DisplayPort-1` |
| 0x11 | HDMI-1 | monitor `capabilities` lists `11: HDMI-1` |
| 0x19 | Thunderbolt 4 | monitor `capabilities` lists `19` (unnamed); a live TB4 host read back `0x19` |
| others | not used | reported as `unknown` |

The panel advertises only these three values:
`60( 19 0F 11)` in the raw capabilities string.

## VCP 0xd6 — Power Mode

| Value | Mode | Verification |
| --- | --- | --- |
| 0x01 | On | never written; there is no wake path |
| 0x02 | Standby | normally keeps DDC/CI alive; two read-backs, switch rule |
| 0x03 | Suspend | not used |
| 0x04 | Off | may remove the DDC reply; one read-back, silence = success unverified |
| 0x05 | Off (soft) | not a target; a panel reporting it receives one write of 0x04 |
| others | unnamed | reported as `unknown` |

Values are the MCCS 2.1 definition. This panel's support for 0x04 and 0x02 is
not yet observed (F-09, F-13); the read-back and the `ERR` reply are the
evidence. ADR-0008 defines the Off-silence rule.

## Invocations

All calls use `env LC_ALL=C` and include `--noconfig` (a user `ddcutilrc` must
not change sleeps or output).

| Purpose | argv | Observed time |
| --- | --- | --- |
| Version | `env LC_ALL=C ddcutil --version` | 0.003 s |
| Discover | `ddcutil --brief --noconfig detect` | 1.5–2.6 s |
| Read input | `ddcutil --noconfig --bus N --terse getvcp 60` | 0.25–0.33 s; ~3.3 s under contention |
| Write input | `ddcutil --noconfig --bus N --noverify setvcp 60 0xNN` | 0.3–1.0 s |
| Read power | `ddcutil --noconfig --bus N --terse getvcp d6` | ~0.3 s, measured for 0x60 |
| Write power | `ddcutil --noconfig --bus N --noverify setvcp d6 0xNN` | ~0.3–1.0 s, measured for 0x60 |
| Advertised values | `ddcutil --noconfig --bus N capabilities` — evidence only, not called by the tool | ~1 s |

`--noverify` is mandatory for `setvcp` on `0x60` and `0xd6`: the tool verifies
by reading back itself, and ddcutil's own verify doubles the call time.

## Parsed output shapes (fixtures)

| Output | Fixture |
| --- | --- |
| `--brief detect` | `Display 1` / `   I2C bus:          /dev/i2c-5` / `   DRM connector:    card1-DP-1` / `   drm_connector_id: 828` / `   Monitor:          DEL:DELL U2725QE:6GBQPF4` |
| terse `getvcp 60` | `VCP 60 SNC x19` |
| terse `getvcp 60` after a switch | `VCP 60 SNC x0f` |
| terse `getvcp d6` | `VCP D6 SNC x04` for Off, `x02` for Standby |
| terse `getvcp d6`, unsupported | `VCP D6 ERR` → `None`; on the pre-read `off` exits 8 `unsupported`; on a post-write read it is indeterminate (10) |
| capabilities, feature 60 | `   Feature: 60 (Input Source)` / `      Values:` / `         19: Unrecognized value` / `         0f: DisplayPort-1` / `         11: HDMI-1` |
| `--version` | `ddcutil 3.0.2` |

Rejected / never parsed: plain `getvcp 60`, which prints
`Invalid value (sl=0x19)` for a value the panel advertises, and
`DisplayPort-1 (sl=0x0f)` for another. Names in that output are unreliable, so
plain mode is not used for reads that decide an outcome.

Duplicated-byte replies: siblings of this panel report `x0f0f`, `x1919`. The
parser accepts 2–4 hex digits and takes the low byte, which is a stated rule
(`architecture/modules/ddc.md`), not a guess.

## Error surface

| Condition | What ddcutil emits | rc |
| --- | --- | --- |
| Success | (silent) | 0 |
| No DDC display | `No displays found.` | 0 |
| Serial not present | `Display not found` | 1 |
| Bus locked by another process | `flock() for /dev/i2c-5 failed` then `Display not found` | 1 |
| No permission | EACCES diagnostic mentioning the device | 1 |
| Unknown feature | `VCP 99 ERR` | 0 |
| Unsupported operation | versioned error text | 1 |

ddcutil has **no machine-readable output mode** and returns only 0 or 1, so
classification is textual and is therefore confined to one module
(`ADR-0005`).

## Behaviour that constrains the design

| Fact | Consequence |
| --- | --- |
| Switch DP→TB4 and TB4→DP both work from host A, each verified by read-back | One host can drive both directions (F-07) |
| The panel answers DDC/CI while displaying the other host, at least minutes later | `status` works from the inactive host |
| The I2C bus number renumbers across boots and depends on GPU enumeration (two GPUs present) | Never hardcode or persist the bus (`ADR-0002`) |
| `Auto Select` and `TBT Switch when PC Sleep` can change the input behind the tool | Read-back is the only truth; exit 9 exists for this |
| An Off write may remove the DDC reply; Standby is expected to keep it | Silence after an acknowledged Off write is success unverified; silence after Standby is exit 10 (ADR-0008) |
| USB peripherals follow the OSD's input pairing | Out of scope; the tool switches video only |
| DDC/CI in DPMS sleep, standby, or soft-off | **Unverified** (Q3, F-09) |
