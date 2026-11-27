# MOD-0007 — sysfs

**Purpose.** Read the host-side facts about the display link and the panel's
EDID from `/sys`. **Must not:** run a command, talk DDC, render, or decide what
is missing.

- Dependencies: `types` only.
- State: none.
- Visibility: internal; called by `ops.info`.

## PROVIDES

```
class Sysfs:
    def __init__(self, root: Path = Path("/sys"))
    def panel(self, monitor: MonitorInfo) -> PanelInfo | None
    def link(self, monitor: MonitorInfo) -> LinkInfo
```

| Method | Purpose | Returns |
| --- | --- | --- |
| `panel` | parse `class/drm/<connector>/edid` | `PanelInfo` with `None` fields when the file is missing or short |
| `link` | read `status`, `dpms`, `modes[0]` | `LinkInfo` with `None` fields when absent |

`root` is injectable so tests build a fake tree (`root/class/drm/card1-DP-1/...`).

## Parsing rules

| Field | Rule |
| --- | --- |
| manufacturer | EDID bytes 8–9, five-bit letters |
| product | bytes 10–11 little-endian, rendered `0x%04x` |
| made | byte 16 week, byte 17 + 1990 |
| EDID version | bytes 18 and 19, `%d.%d` |
| size | bytes 21 and 22, `<w> x <h>` cm |
| status | first line of `status`, stripped |
| dpms | first line of `dpms`, stripped |
| preferred | first line of `modes`, stripped; empty file → `None` |

EDID is read with a single `os.read` of 256 bytes, because the file reports size
0 and a buffered `read()` can return empty. A short read yields `None` fields,
never an exception.

## REQUIRES

| From | What |
| --- | --- |
| `types.PanelInfo`, `types.LinkInfo`, `types.MonitorInfo` | value types |
| `os`, `pathlib` | file access |

## OWNS

The sysfs path layout, the EDID offsets and the read-size constant.

## INVARIANTS

| # | Invariant |
| --- | --- |
| 1 | No subprocess is started here |
| 2 | Every field is optional; the module never raises for a missing file |
| 3 | The connector name comes from `MonitorInfo`; no path is hardcoded |

## ERRORS

None. Unreadable or short data becomes `None` fields.

## CONCURRENCY

Read-only; safe from any thread.

## RESOURCES

One 256-byte buffer and a handful of small strings.

## VERIFICATION

| Clause | Method | Test |
| --- | --- | --- |
| EDID fields from a real 256-byte fixture | unit | T-3001 |
| Link fields from a fake tree | unit | T-3002 |
| Missing files and short EDID yield `None`, no raise | unit | T-3003 |
| No subprocess | patch `subprocess.run` to raise | T-3004 |
