# MOD-0001 — types

**Purpose.** Hold the typed vocabulary shared by all modules, with no I/O.
**Must not:** run a process, read a file, print, or import another project
module.

- Dependencies: standard library only.
- State: none; every value is immutable.
- Visibility: internal to the package.

## PROVIDES

### InputSource

```
@dataclass(frozen=True)
class InputSource:
    vcp: int                      # raw VCP 0x60 byte
    @property
    def name(self) -> str         # "dp" | "hdmi" | "tb" | "unknown"
```

| Field | Content |
| --- | --- |
| Purpose | Represent any readable input byte, named when known |
| Parameters | `vcp`: 0..255 |
| Returns | `name` maps 0x0f→`dp`, 0x11→`hdmi`, 0x19→`tb`, else `unknown` |
| Preconditions | none |
| Postconditions | Total: every byte has a name; never raises |
| Side effects | none |
| Context | any |
| Timing | O(1) |

### parse_input_name

```
def parse_input_name(text: str) -> InputSource | None
```

Returns a target for a name or alias (`features/switch.md`), `None` otherwise.
No I/O, no exception for bad input.

### PowerMode

```
@dataclass(frozen=True)
class PowerMode:
    vcp: int                      # raw VCP 0xd6 byte
    @property
    def name(self) -> str         # "on" | "standby" | "suspend" | "off" | "off_soft" | "unknown"
```

| Field | Content |
| --- | --- |
| Purpose | Represent any readable power-mode byte, named when known |
| Parameters | `vcp`: 0..255 |
| Returns | `name` maps `0x01`→`on`, `0x02`→`standby`, `0x03`→`suspend`, `0x04`→`off`, `0x05`→`off_soft`, else `unknown` |
| Preconditions | none |
| Postconditions | Total; never raises |
| Side effects | none |
| Timing | O(1) |

### parse_power_name

```
def parse_power_name(text: str) -> PowerMode | None
```

Returns `off` for `off` and `standby` for `standby`, case-insensitive; `None`
otherwise. There is no `on` target (REQ-PWR-012). No I/O.

`VCP_POWER = 0xd6`, `POWER_OFF = 0x04`, `POWER_STANDBY = 0x02` live here.

### MonitorInfo

```
@dataclass(frozen=True)
class MonitorInfo:
    mfg: str; model: str; serial: str; bus: int; connector: str
```

Identity is `(mfg, model, serial)`. `bus` is the **integer** bus number; the
`/dev/i2c-N` path is rendered by `cli` from this int (one formatting rule, one
place).

### ProcResult

```
@dataclass(frozen=True)
class ProcResult:
    argv: tuple[str, ...]; rc: int; stdout: str; stderr: str; timed_out: bool
```

### Outcome and results

```
class Outcome(Enum): SUCCESS NOOP REJECTED INDETERMINATE ERROR
class Page(Enum): INPUT INFO SETTINGS HELP MENU  # values "input" "info" "settings" "help" "menu"

@dataclass(frozen=True)
class StatusResult: monitor: MonitorInfo; input: InputSource; outcome: Outcome

@dataclass(frozen=True)
class SwitchResult: monitor: MonitorInfo; requested: InputSource
                    previous: InputSource | None; observed: InputSource | None
                    changed: bool; outcome: Outcome

@dataclass(frozen=True)
class PowerResult: monitor: MonitorInfo; requested: PowerMode
                   previous: PowerMode | None; observed: PowerMode | None
                   changed: bool; verified: bool; outcome: Outcome

@dataclass(frozen=True)
class FeatureSample: code: int; value: int; maximum: int | None

@dataclass(frozen=True)
class PanelInfo: manufacturer: str | None; product: str | None
                 made: str | None; edid: str | None; size: str | None

@dataclass(frozen=True)
class LinkInfo: status: str | None; dpms: str | None; preferred: str | None

@dataclass(frozen=True)
class InfoData: panel: PanelInfo | None; link: LinkInfo | None
                mccs: str | None; features: int | None
                brightness: FeatureSample | None; contrast: FeatureSample | None
                volume: FeatureSample | None; power: FeatureSample | None
```

`power_name(value)` maps 0x01 `On`, 0x02 `Standby`, 0x03 `Suspend`, 0x04 `Off`,
0x05 `Off (soft)`, else `0xNN`, for display (`info.power`). `PowerMode.name`
maps the same bytes to the machine strings used in JSON.

A `PowerResult` NOOP sets `previous` and `observed` to the pre-read,
`verified=True` and `changed=False`; it has no post-write read.

`Phase` adds `PANEL_OFF` for the TUI. `ScreenState` holds the page (`page`),
the return page (`previous_page`), `confirm_power` for the power-off confirm,
`busy_action` (`reconnect` while `r` runs from `PANEL_OFF`), and `menu_row: int`
for the menu page cursor, an index into the module constant
`MENU_PAGES = (INPUT, INFO, SETTINGS, HELP)`. `Page.MENU` is a page of its own
and is not in `MENU_PAGES`. `m` sets `page = MENU`, `previous_page` to the origin
and `menu_row` to the origin's index; `esc` and `m` restore `previous_page`;
`enter` opens `MENU_PAGES[menu_row]`. See `architecture/data-model.md`.

JSON serialises `outcome` as `outcome.name.lower()` (REQ-OUT-006).

### Exceptions

```
MonitorCtlError            base
├── UsageError             bad argv or input name
├── MonitorNotFoundError   no matching display
├── AmbiguousMonitorError  more than one match
├── DdcMissingError        binary absent
├── DdcVersionError        major version outside 3.x
├── DdcAccessError         EACCES on /dev/i2c-*
├── DdcBusyError           flock contention, or lock timeout
├── DdcTimeoutError        child killed at its timeout
├── DdcUnparseableError    rc 0, output shape unknown
├── DdcCommandError        rc 1, unclassified; carries raw text
└── UnsupportedFeatureError the panel reports a feature as ERR
```

`DdcCommandError` and `DdcUnparseableError` carry `raw: str`, the verbatim
ddcutil output — the only form in which that text leaves `ddc`.

## REQUIRES

Nothing.

## OWNS

Nothing mutable.

## INVARIANTS

| # | Invariant |
| --- | --- |
| 1 | `InputSource.name` never raises |
| 2 | No dataclass has a mutable default |
| 3 | No value holds a file handle or a subprocess |
| 4 | `MonitorInfo.bus` is an int in every value that crosses a module boundary |

## ERRORS

Declarations only; no code here raises.

## CONCURRENCY

Immutable values; safe to share.

## RESOURCES

Frozen instances per call.

## VERIFICATION

| Clause | Method | Test |
| --- | --- | --- |
| Name mapping total and correct | host test | T-1001 |
| Alias table | host test, table-driven | T-1002 |
| `unknown` for unmapped bytes | host test | T-1003 |
| Exceptions carry a message | host test | T-1004 |
| Outcome serialises lowercase | host test | T-1005 |
| Power mode names and targets | host test, table-driven | T-6001 |
