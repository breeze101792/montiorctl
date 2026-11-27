# MOD-0004 — cli

**Purpose.** Parse argv, construct the dependency chain, render the result, and
return the process exit code.
**Must not:** parse ddcutil text, sleep, retry, or take locks.

- Dependencies: `types`, `ops`, `ddc` (construction only), `argparse`.
- State: locals only.
- Visibility: public entry point (`monitorctl = monitorctl.cli:main`).

## PROVIDES

```
def main(argv: Sequence[str] | None = None, *,
         runner: Runner | None = None,
         clock: Callable[[], float] | None = None,
         sleep: Callable[[float], None] | None = None,
         lock_path: Path | None = None) -> int
```

| Field | Content |
| --- | --- |
| Purpose | Run one command and return its exit code |
| Parameters | `argv` (default `sys.argv[1:]`) plus injection points used only by tests |
| Returns | one of 0, 2–10 (`contracts/cli.md`) |
| Preconditions | none; safe with any argv |
| Postconditions | one human line or one JSON object on stdout (exit 2: neither), diagnostics on stderr |
| Side effects | one VCP write for `switch` or `off`; one per changed feature for `set`; a lock file |
| Context | single process, single thread |
| Timing | bounded by `--budget` |

## Commands

| Command | Flags | DDC calls |
| --- | --- | --- |
| *(none, TTY)* | `--json` and `--standby` invalid here | delegated to `tui.run` |
| `tui` | `--poll-interval`, `--no-color` | delegated to `tui.run` |
| `status` | `--json`, `--serial` | version + detect + read |
| `info` | `--json`, `--serial` | version + detect + capabilities + 4 feature reads |
| `set <feature> <value>` | `--json`, `--serial` | version + detect + 1 read + 1 write + 1 read |
| `switch <input>` | `--json`, `--serial` | version + detect + read + write + ≤2 verifies |
| `off` | `--standby`, `--json`, `--serial` | version + detect + 1 pre-read + 1 write + (1 verify for off, ≤2 for standby) |
| `detect` | `--json` | version + detect |

Global: `--json`, `--serial SERIAL`, `--budget SECS`, `--lock-timeout SECS`,
`--poll-interval SECS`, `--no-color`, `--version`, `--help`. There is no
`--bus` (ADR-0002) and no `--dry-run` (`scope.md`). `--standby` is an `off`
option, not a global flag; with any other command, or with no subcommand, it is
a usage error (exit 2, no device access). The check runs before the TUI branch,
so `monitorctl --standby` on a TTY never opens the TUI.

A non-TTY without a subcommand is exit 2, so the interactive path never hangs a
pipe or a cron job.

## Rendering

| Command | Human stdout |
| --- | --- |
| `status` | `dp (0x0f)` / `unknown (0x12)` |
| `switch` success | `switched to tb (0x19)` |
| `switch` no-op | `already on tb (0x19)` |
| `switch` rejected | `monitor shows hdmi (0x11), requested tb (0x19)` |
| `switch` indeterminate | `write sent; could not verify: <cause>` |
| `info` | aligned field/value block, one screen (see `ui/cli.md`) |
| `set` | `brightness 40 / 100` — the feature and its post-write value |
| `off` verified | `powered off (0x04)` |
| `off` no-op | `already off (0x04)` |
| `off` unverified | `powered off (0x04); sent, not verified` |
| `off` indeterminate, readable reply | `write sent; monitor shows On (0x01), could not verify Off (0x04)` |
| `off` indeterminate, no readable reply | `write sent; could not verify power mode` |
| `off --standby` verified | `on standby (0x02)` |
| `off --standby` no-op | `already on standby (0x02)` |
| `off --standby` rejected | `monitor shows On (0x01), requested Standby (0x02)` |
| standby indeterminate | `write sent; could not verify power mode` |
| `detect` | one line per display, `*` marking the target |

Errors go to stderr as `monitorctl: <message>`, plus one remedy line for exits
5, 6 and 8. Exit 2 prints the usage, nothing on stdout.

## Exit-code and error-code map

`error.code` narrows the exit code for scripts that need the detail
(`contracts/schemas.md`).

| Raised / outcome | Exit | `error.code` |
| --- | --- | --- |
| argparse failure, `UsageError`, bad numeric flag | 2 | — (no JSON) |
| `MonitorNotFoundError` | 3 | `monitor_not_found` |
| `AmbiguousMonitorError` | 4 | `ambiguous` |
| `DdcMissingError` | 5 | `ddcutil_missing` |
| `DdcVersionError` | 5 | `ddcutil_version` |
| `DdcAccessError` | 6 | `permission_denied` |
| `DdcBusyError` from the lock or after retries | 7 | `busy` |
| `DdcTimeoutError` before a write | 8 | `ddc_timeout` |
| `DdcUnparseableError` before a write | 8 | `unresponsive` |
| `DdcCommandError` | 8 | `ddc_failed` |
| `UnsupportedFeatureError` | 8 | `unsupported` |
| unexpected exception | 8 | `internal` |
| `SwitchResult` REJECTED | 9 | `rejected` |
| `SwitchResult` INDETERMINATE | 10 | `verify_failed` |
| `PowerResult` REJECTED (standby only) | 9 | `rejected` |
| `PowerResult` INDETERMINATE | 10 | `verify_failed` |

`_classify` dispatches on the exception class, not on the command or phase, so
the exit code and remedy are the same for a pre-read failure in any command.
After a write, read failures do not reach this table; they become an
INDETERMINATE result (10), except an acknowledged Off write followed by genuine
silence.

A timeout **on the write** never reaches this table: `ops` classifies it as
INDETERMINATE (10) unless a post-write read equals the target. An acknowledged
Off write followed by silence is `PowerResult` SUCCESS with `verified:false`; it
exits 0 and carries no error.

## `main` must not rely on argparse exiting

`parse_args` raises `SystemExit(2)` and prints its own usage. `main` parses with
a parser that raises instead (`exit_on_error=False` plus an explicit `error()`
override, or a pre-scan of `argv` for `--json`), so that:

- exit 2 always produces usage on stderr and empty stdout;
- no JSON is attempted for exit 2, because the flags may not have been parsed;
- `--help` and `--version` return 0 before any device access.

`main` wraps everything in `try/except Exception`, so it never raises.

## REQUIRES

| From | What |
| --- | --- |
| `ops.Ops` | `status`, `switch`, `set_power`, `set_features`, `info`, `detect` |
| `ddc.DdcUtil` | construction with the default runner |
| `types` | `parse_input_name`, `parse_power_name`, results, exceptions |
| `argparse` | grammar |

## OWNS

- The argv grammar and `--help` text (`ui/cli.md`).
- The exit-code map, the `error.code` map, and all rendering.
- The int-bus to `/dev/i2c-N` formatting for JSON and human output.

## INVARIANTS

| # | Invariant |
| --- | --- |
| 1 | stdout carries one JSON object or human lines, never both |
| 2 | `--json` emits an object for every exit code except 2 |
| 3 | No ANSI escapes |
| 4 | Every path returns an int; `main` never raises |
| 5 | `outcome` is serialised lowercase |
| 6 | A TTY with no subcommand delegates to `tui.run`; the CLI never draws a frame |
| 7 | `--standby` is accepted only with the literal `off`; every other command, and a bare `--standby` with no subcommand, rejects it with exit 2 before any device access and before the TUI branch |
| 8 | `off` rejects an extra positional (`input` or `value`) with exit 2 before any device access |

## ERRORS

Converts exceptions to exit and error codes; never lets one escape.

## CONCURRENCY

One invocation per process; `ops` owns cross-process behaviour.

## RESOURCES

`argparse` construction only.

## VERIFICATION

| Clause | Method | Test |
| --- | --- | --- |
| Human output per command | end-to-end over fake runner | T-1030 |
| JSON shape for codes 0, 3–10 | end-to-end | T-1031 |
| Exit and error code map, every row | table-driven | T-1032 |
| `--help`/`--version` touch no device | runner that raises on use | T-1033 |
| Usage errors: exit 2, empty stdout, no calls | end-to-end | T-1034 |
| Bad numeric flags | end-to-end | T-1041 |
| Power human lines and JSON | end-to-end over fake runner | T-6009, T-6010 |
| `off` grammar and `--standby` scope | end-to-end | T-6011, T-6020 |
| On-target power off and standby | on target | T-6016 |
| No ANSI escapes | all cases | T-1035 |
| Real end-to-end on the panel | on target | T-1052 |
