# Feature — panel info page

Covers REQ-INFO. Read-only: this page never writes a VCP feature.

## Why

The control page answers "which input is live". The info page answers "what am I
actually attached to": the panel's identity, the link the host thinks it has,
and the settings the panel exposes over DDC. It is the page you open when a
switch misbehaves, or when you want one place with the model, firmware-era
fields and current brightness.

## Contents

| Block | Field | Source | Cost |
| --- | --- | --- | --- |
| PANEL | manufacturer `DEL` | EDID bytes 8–9 | file read |
| PANEL | product `0x4363` | EDID bytes 10–11 | file read |
| PANEL | made `2026, week 11` | EDID bytes 16–17 | file read |
| PANEL | EDID `1.4` | EDID bytes 18–19 | file read |
| PANEL | size `60 x 34 cm` | EDID bytes 21–22 | file read |
| PANEL | MCCS `2.1` | capabilities string | ~1 s |
| LINK | connector `card1-DP-1` | `ddcutil --brief detect` | already paid |
| LINK | bus `/dev/i2c-5` | same | already paid |
| LINK | status `connected` | `/sys/class/drm/<connector>/status` | file read |
| LINK | dpms `On` | `/sys/class/drm/<connector>/dpms` | file read |
| LINK | preferred `3840x2160` | `/sys/class/drm/<connector>/modes`, first line | file read |
| LINK | features `44` | number of `Feature:` entries in capabilities | already paid |
| FEATURES | brightness `100 / 100` | VCP `0x10` | ~0.3 s |
| FEATURES | contrast `75 / 100` | VCP `0x12` | ~0.3 s |
| FEATURES | volume `50 / 100` | VCP `0x62` | ~0.3 s |
| FEATURES | power `On` | VCP `0xd6`, value name | ~0.3 s |

Total about 2.5 s, once per visit, on the worker thread.

## Behaviour

- Fetched on the first visit (`m`, then `enter` on the `info` row), on `r`, and
  after a successful switch or reconnect (the link facts may have changed).
- Auto refresh runs on the input page only; it pauses while the info page is
  open.
- Cached between visits; the menu page queues no call of its own. The first-visit
  fetch starts on the tick after the info page becomes current.
- A failed field renders `—`; a failed fetch leaves the control page untouched
  and shows the message in the status line.
- The page is read-only even though it displays writable features. Brightness
  and volume are shown with their current and maximum value so a later version
  can add editing without a new layout.
- `monitorctl info [--json]` prints the same bundle for scripts and logs.

## Edge cases

| Case | Behaviour |
| --- | --- |
| Panel does not support `0x62` | `volume —` |
| `modes` is empty (no link) | `preferred —` |
| EDID file unreadable | PANEL fields `—`, the page still renders |
| Capabilities call fails | MCCS and features `—`, no error state |
| No monitor at all | The info page shows the `NO_MONITOR` body instead |
| Panel off (`PANEL_OFF`) | The page is not reachable; `r` on the input page reconnects first |
