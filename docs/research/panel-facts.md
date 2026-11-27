# Panel facts

RES-0001. Evidence for the numbers in the design. Tags: **OBS** = observed on
target on 2026-11-09, **DOC** = vendor or upstream documentation, **INF** =
inference from the two.

## F-01 Identity

**OBS** `ddcutil detect`: monitor `DELL U2725QE`, serial `6GBQPF4`, product code
17251 (0x4363), MCCS/VCP version 2.1.

**OBS** EDID bytes read from `/sys/class/drm/card1-DP-1/edid`:

| Field | Value |
| --- | --- |
| Manufacturer | `DEL` (0x10AC) |
| Product | 0x4363 |
| Serial string | `6GBQPF4` |
| Manufacture | 2026, week 11 |
| EDID version | 1.4 |
| Screen size | 60 × 34 cm |
| Detailed timing | 3840 × 2160 @ 533.25 MHz pixel clock |

**OBS** 3840×2160 is advertised; the desktop was running 2560×1440 @ 120 Hz at
design time. Display mode is out of scope (`scope.md`).

## F-02 Inputs

**DOC** The panel has one DisplayPort, one HDMI and one Thunderbolt 4 input, plus
a USB hub. Source: Dell UltraSharp U2725QE User's Guide, p.15
(`https://dl.dell.com/content/manual9020664-dell-ultrasharp-27-4k-thunderbolt-hub-monitor-u2725qe-user-s-guide-en-us.pdf`).

**OBS** `ddcutil --bus 5 capabilities` reports
`Feature: 60 (Input Source)` with values `19`, `0f`, `11`; the raw string carries
`60( 19 0F 11)`. The panel names `0f` DisplayPort-1 and `11` HDMI-1; `19` is
unnamed in its own capabilities parse.

**OBS** A host attached on Thunderbolt 4 read back `0x19` (`VCP 60 SNC x19`).

**INF** 0x0F = DP, 0x11 = HDMI, 0x19 = TB4. Corroborated for the sibling
U2724DE by a published CLI mapping (BetterDisplay discussion #4892 and #5647 in
`waydabber/BetterDisplay`). Not documented by Dell for this model.

## F-03 Switching works in both directions from one host

**OBS** From host A on DisplayPort:

| Action | Command | Result |
| --- | --- | --- |
| A → B | `ddcutil --bus 5 --noverify setvcp 60 0x19` | rc 0, read-back `x19` |
| B → A | `ddcutil --bus 5 --noverify setvcp 60 0x0f` | rc 0, read-back `x0f`, ~1.0 s |
| DDC while B is displayed | `ddcutil --bus 5 --terse getvcp 60` | `VCP 60 SNC x19`, ~5 min after the switch |

**OBS** `/sys/class/drm/card1-DP-1/status` stayed `connected` throughout.

**INF** The panel answers DDC/CI on the non-selected input, at least over
minutes, so a single host can drive both directions. Contrast: ddcutil's
maintainer states this is monitor-dependent
(`https://github.com/rockowitz/ddcutil/issues/487`).

## F-04 ddcutil surface

**OBS** Version 3.0.2. No `--json` or other machine-readable mode in `--help`.
Exit codes are only 0 and 1, including the cases where the display is missing
(`No displays found.`, rc 0) and where a serial does not exist
(`Display not found`, rc 1).

**OBS** `--terse getvcp 60` → `VCP 60 SNC x19`.
`--terse getvcp 0x99` → `VCP 99 ERR`, rc 0.

**OBS** Plain `getvcp 60` prints `Invalid value (sl=0x19)` for a value the
panel's own capabilities advertise, and `DisplayPort-1 (sl=0x0f)` for another.
The names in plain mode are not trustworthy.

**OBS** `--terse capabilities` prints `Unparsed capabilities string: …`; the
plain form is the parseable one.

## F-05 Timings and contention

**OBS**, single runs on an idle bus:

| Call | Time |
| --- | --- |
| `--version` | 0.003 s |
| `--terse getvcp 60 --bus 5` | 0.25–0.33 s |
| `--noverify setvcp 60 0xNN --bus 5` | 0.3–1.0 s |
| `-n 6GBQPF4 --terse getvcp 60` (selection by serial) | ~1.5 s |
| `--brief detect` | 1.5–2.6 s |
| `capabilities` | ~1 s |

**OBS** When two ddcutil processes meet, the loser prints
`flock() for /dev/i2c-5 failed` followed by `Display not found`, rc 1 — which
looks like an absent monitor. Lock wait varies from 0 to about 3 s.

## F-06 Access

**OBS** `/dev/i2c-5`: `crw-rw----+ root i2c`, ACL
`user:shaowu:rw-`, mode 0660.

**DOC** Two udev rules apply: `45-i2c-tools.rules` assigns group `i2c` mode
0660, and `60-ddcutil-i2c.rules:1` adds `TAG+="uaccess"` for display-class I2C
adapters.

**DOC** The same file notes at lines 8–10: "Some systems have been seen to
exhibit transitory EACCES errors on return from sleep when tag uaccess is
relied on." This is why one retry exists (REQ-DIA-006).

## F-07 Bus numbering is not stable

**OBS** Two GPUs are present: RTX 4060 Ti at `01:00.0` (`card1`, i2c-4..8) and
RTX 2070 at `02:00.0` (`card0`, i2c-9..14). The panel's bus was `/dev/i2c-5`,
DRM connector `card1-DP-1`, `drm_connector_id` 828.

**INF** Bus number and connector id depend on adapter enumeration and therefore
on boot order, driver version and GPU topology. Nothing may persist them
(`ADR-0002`).

## F-08 OSD settings that can override a script

**DOC** User's Guide p.58 documents `Auto Select` and `TBT Switch when PC Sleep`;
both can change the active input independently of the tool.

**DOC** User's Guide p.63 and pp.80–81: USB upstream is paired per input via
`DP assign to` / `HDMI assign to`; USB switching is OSD-side, not a VCP
command. `USB Switch` exists only in PBP/PIP mode (p.77).

**INF** A switch moves video, and moves USB peripherals only as the OSD pairing
dictates. Out of scope for v0.1.

## F-09 Sleep behaviour — unverified

**OBS** Not tested: whether DDC/CI answers while the panel is in DPMS sleep,
standby, or soft-off. The tool defines exit 8 for that case. Dell firmware
M2T102 fixed wake-from-sleep issues on this model
(`https://www.dell.com/support/home/en-au/drivers/driversdetails?driverid=fpc6w`),
so the installed firmware version should be recorded during on-target
verification (Q3).

## F-11 Write support differs per feature

**OBS** On this panel (2026-11-09), with the panel on DP:

| Feature | Write | Read back | Verdict |
| --- | --- | --- | --- |
| `0x10` brightness | `setvcp 0x10 15` → rc 0 | `VCP 10 C 15 100` | writable |
| `0x12` contrast | `setvcp 0x12 76` → rc 0 | `VCP 12 C 76 100` | writable |
| `0x62` volume | `setvcp 0x62 55` and `0x37` → rc 0 | `VCP 62 C 50 100` | **read-only in practice** |

**INF** `ddcutil` reports success when the write is delivered, not when the panel
applies it. A feature can therefore be advertised and readable yet ignore
writes; the read-back is the only evidence. This is why the settings page shows
the value it read and names the row that did not take.

## F-12 No network or serial control

**DOC** The RJ45 port is a 2.5 GbE NIC for the attached host, not a control
interface (User's Guide p.15, p.31). Dell Display and Peripheral Manager is host
software that itself uses DDC/CI; the model has no documented HTTP, IP or CLI
control API.

**INF** Any trigger on host B must reach host A by other means (Q1), or use the
OSD.

## F-13 Power mode — VCP 0xd6

**DOC** MCCS 2.1 defines VCP `0xd6` Power Mode: `0x01` On, `0x02` Standby,
`0x03` Suspend, `0x04` Off, `0x05` Off (soft).

**OBS** No Off or Standby write was made on this panel during design. Support
for `0x04` and `0x02`, and whether DDC/CI answers afterwards, is unverified
(F-09, Q3).

**INF** An Off write is expected to remove the DDC reply; a Standby write is
expected to keep it. The tool therefore treats silence after an acknowledged Off
write as success unverified, and silence after Standby as indeterminate
(ADR-0008).
