# MOD-0002 — ddc

**Purpose.** The only module that executes `ddcutil` and the only module that
parses its text; it turns that text into typed values or typed exceptions.
**Must not:** decide retry policy, take a lock, format output, read the clock.

- Dependencies: `types` only.
- State: none between calls.
- Visibility: internal; constructed by `cli`, passed to `ops`.

## PROVIDES

```
class DdcUtil:
    def __init__(self, runner: Runner, default_timeout_s: float = 5.0)
    def version(self, timeout_s: float | None = None) -> str
    def detect(self, timeout_s: float | None = None) -> list[MonitorInfo]
    def resolve(self, serial: str | None = None,
                timeout_s: float | None = None) -> MonitorInfo
    def get_input(self, monitor: MonitorInfo,
                  timeout_s: float | None = None) -> InputSource
    def get_feature(self, monitor: MonitorInfo, code: int,
                    timeout_s: float | None = None) -> FeatureSample | None
    def capabilities(self, monitor: MonitorInfo,
                     timeout_s: float | None = None) -> tuple[str | None, int | None]
    def set_input(self, monitor: MonitorInfo, target: InputSource,
                  timeout_s: float | None = None) -> None
    def get_power(self, monitor: MonitorInfo,
                  timeout_s: float | None = None) -> PowerMode | None
    def set_power(self, monitor: MonitorInfo, target: PowerMode,
                  timeout_s: float | None = None) -> None
    def set_feature(self, monitor: MonitorInfo, code: int, value: int,
                    timeout_s: float | None = None) -> None
```

`Runner = Callable[[Sequence[str], float], ProcResult]`, where the second
argument is the timeout handed to the child.

**Every method accepts `timeout_s`.** The caller (`ops`) passes the smaller of
its per-call default and the remaining budget, so the invocation deadline is
enforceable (REQ-LIM-001). `None` means `default_timeout_s`.

Identity constants live here with their source noted: `DEFAULT_MFG = "DEL"`,
`DEFAULT_MODEL = "DELL U2725QE"`, `DEFAULT_SERIAL = "6GBQPF4"`
(`research/panel-facts.md` F-01). `--serial` overrides only the serial.

| Method | Purpose | Raises |
| --- | --- | --- |
| `version` | Parse `ddcutil --version` | `DdcMissingError`, `DdcUnparseableError` |
| `detect` | `--brief detect`; skip blocks without `Monitor:` | `DdcMissingError`, `DdcAccessError`, `DdcBusyError`, `DdcTimeoutError`, `DdcCommandError` |
| `resolve` | `detect()` then match the identity tuple | above, plus `MonitorNotFoundError`, `AmbiguousMonitorError` |
| `get_input` | `--bus N --terse getvcp 60` | above, plus `DdcUnparseableError` |
| `get_feature` | `--bus N --terse getvcp <code>`; `None` when the panel reports `ERR` | above |
| `capabilities` | plain `capabilities`; returns MCCS version and the feature count | above; a parse failure yields `(None, None)` |
| `set_input` | `--bus N --noverify setvcp 60 0xNN` | above |
| `get_power` | `--bus N --terse getvcp d6`; `None` when the panel reports `ERR` | above |
| `set_power` | `--bus N --noverify setvcp d6 0xNN`, values `0x02` and `0x04` only | above |
| `set_feature` | `--bus N --noverify setvcp <code> <value>`, codes `0x10`, `0x12`, `0x62` only | above |

A `None` from `get_power` is a parsed `ERR` reply, not a no-reply. On the
pre-read it becomes `UnsupportedFeatureError`; on a post-write read it is a
failed read (indeterminate), not silence (`requirements/features/power.md`).

Preconditions: `monitor` came from this instance in the same process.
Postconditions: the child has exited. Side effects: one child per call, with
`env{LC_ALL=C}` and `--noconfig`.

Context: blocking, bounded by the passed timeout. Not shared between threads.

## Parsing contract

| Call | Accepted shape | Rejected / handled |
| --- | --- | --- |
| `--version` | `^ddcutil (\d+)\.(\d+)\.(\d+)$` | `DdcUnparseableError`; major ≠ 3 → `DdcVersionError` |
| `--terse getvcp <code>` | `^VCP ([0-9A-F]{2}) \S+(?: x([0-9A-Fa-f]{1,4}))?(?: x([0-9A-Fa-f]{1,4}))?$` | `ERR` → `None` |
| `--terse getvcp 60` | `^VCP 60 \S+ x([0-9A-Fa-f]{2,4})$`, low byte taken | `DdcUnparseableError` |
| `--terse getvcp d6` | same shape as `getvcp <code>`; `VCP D6 SNC x04` | `VCP D6 ERR` → `None`; no maximum |
| `--brief detect` | blocks with `I2C bus:` and `Monitor: MFG:MODEL:SERIAL` | a block without `Monitor:` is skipped |
| `--brief detect`, no block | — | `MonitorNotFoundError` |

The 2–4 digit hex tail is deliberate: this panel and its siblings report
duplicated bytes (`x0f0f`, `x1919`), so the low byte is the value. That rule is
stated here and tested (T-1011), not guessed at the call site.

`capabilities` is **not called** by the tool. The advertised value list is
recorded as evidence only (`contracts/protocols.md`): parsing it costs another
subprocess call and would break the call bound (REQ-LIM-002).

Plain-mode `getvcp` is never requested (ADR-0005).

## REQUIRES

| From | What |
| --- | --- |
| `types.InputSource`, `PowerMode`, `MonitorInfo`, `ProcResult`, exceptions | vocabulary |
| `subprocess` (stdlib) | the default runner |

## OWNS

- The argv templates and `_VCP_INPUT = 0x60`, `_VCP_POWER = 0xd6`.
- The error-pattern table.
- The environment pin and the identity constants.

## INVARIANTS

| # | Invariant |
| --- | --- |
| 1 | No subprocess runs outside this module |
| 2 | Every argv contains `--noconfig` |
| 3 | Every device call addresses the bus from `MonitorInfo.bus`, never a literal |
| 4 | `set_input`, `set_feature` and `set_power` are the only methods that pass `setvcp`; each writes one allow-listed feature (`0x60`, `0x10`, `0x12`, `0x62`, `0xd6`) |
| 5 | Raw ddcutil text leaves this module only inside an exception's `raw` field |
| 6 | Every method honours the `timeout_s` it is given |

## ERRORS — mapping, first match wins

| Condition | Maps to |
| --- | --- |
| `FileNotFoundError` from the runner | `DdcMissingError` |
| version major ≠ 3 | `DdcVersionError` |
| stderr matches `flock` (case-insensitive) | `DdcBusyError` |
| stderr matches `permission` (case-insensitive) | `DdcAccessError` |
| `No displays found.` | `MonitorNotFoundError` |
| runner `timed_out` | `DdcTimeoutError` |
| rc 0, output shape unmatched | `DdcUnparseableError` |
| rc 1, nothing matched | `DdcCommandError` |

## CONCURRENCY

Not thread-safe per instance. ddcutil's own per-device flock serialises
children; the tool never locks the device (ADR-0006).

## RESOURCES

One child process at a time; output strings are small (observed under 4 KiB).

## VERIFICATION

| Clause | Method | Test |
| --- | --- | --- |
| argv per call, `--noconfig`, feature 60 | host test over recorded argv | T-1010 |
| terse parse, including `x0f0f` low-byte rule | host test with fixtures | T-1011 |
| detect block parse and junk-block skip | host test | T-1012 |
| identity match, not-found, ambiguous | host test | T-1013 |
| every error mapping row, plus version guard | host test, table-driven | T-1014 |
| no subprocess outside this module | host test patching `subprocess.run` | T-1015 |
| timeout passed through to the runner | host test with a recording runner | T-1016 |
| power argv and `VCP D6 ERR` parse | host test with fixtures | T-6002 |
| real ddcutil behaviour matches fixtures | on target | T-1055 |
