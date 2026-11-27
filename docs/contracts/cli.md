# IF-0001 — CLI contract

The machine-facing contract: grammar and exit codes. Human phrasing is in
`docs/ui/cli.md`; the JSON object is in `docs/contracts/schemas.md`.

## Grammar

```
monitorctl                             start the TUI (TTY required)
monitorctl [GLOBAL] tui                start the TUI explicitly
monitorctl [GLOBAL] status            [--json] [--serial S]
monitorctl [GLOBAL] info              [--json] [--serial S]
monitorctl [GLOBAL] set <feature> <value> [--json] [--serial S]
monitorctl [GLOBAL] switch <input>    [--json] [--serial S]
monitorctl [GLOBAL] off               [--standby] [--json] [--serial S]
monitorctl [GLOBAL] detect            [--json]
monitorctl --version
monitorctl --help

GLOBAL := --json --serial S --budget SECS --lock-timeout SECS
TUI only: --poll-interval SECS --no-color
off only: --standby
```

| Item | Rule |
| --- | --- |
| `<input>` | `dp`, `hdmi`, `tb`; aliases `displayport`, `dp1`, `hdmi1`, `thunderbolt`, `tb4`; case-insensitive |
| Unknown input | exit 2, no device access, valid names on stderr |
| Unknown command | exit 2, usage on stderr |
| No command on a TTY (and no `--standby`) | starts the TUI |
| No command on a pipe or file | exit 2, usage on stderr |
| `tui` on a pipe | exit 2, no alternate screen |
| `--json` | global; valid with every command |
| `--serial` | overrides the configured serial `6GBQPF4`; manufacturer and model stay fixed |
| `<feature>` | `brightness` (0x10), `contrast` (0x12), `volume` (0x62) |
| `<value>` | integer 0..max, where max is the panel's advertised maximum (100 here); out of range or non-numeric → exit 2, no device access |
| `off` | writes VCP `0xd6` = `0x04` (Off); takes no positional argument |
| `off --standby` | writes VCP `0xd6` = `0x02` (Standby) instead |
| `--standby` with no subcommand | exit 2, no device access, before the TUI branch; `monitorctl --standby` on a TTY never opens the TUI |
| `--standby` outside `off` | exit 2, no device access; it is not a global flag; includes `tui --standby` |
| Extra positional after `off` | exit 2, no device access |
| `--budget` | total deadline in seconds; default 25; must be > 0 |
| `--lock-timeout` | seconds to wait for the lock; default 10; `0` = fail immediately; must be ≥ 0 |
| Bad numeric value | exit 2, no device access |
| `--bus`, `--dry-run` | **do not exist** |

## Exit codes

| Code | Meaning | stdout |
| --- | --- | --- |
| 0 | target reached: input active, or power mode set; an acknowledged `off` may be unverified | one line |
| 2 | usage error | empty |
| 3 | no matching monitor | empty |
| 4 | ambiguous target | empty (identities on stderr) |
| 5 | ddcutil missing or unsupported version | empty |
| 6 | permission denied | empty |
| 7 | busy | empty |
| 8 | failed before the target changed: read failed, write refused, or feature unsupported | empty |
| 9 | rejected: two read-backs show a different value for switch/standby, or one for `set`; never `off` | one line: observed vs requested |
| 10 | indeterminate: write sent, no conclusive evidence | one line: why verification failed, or the observed mode for `off` |

`off` is the only command that can exit 0 without a read-back equal to the
target. After an acknowledged Off write, genuine silence is the expected answer
and the run is success with `power.verified:false`
(`requirements/features/power.md`, ADR-0008). Silence means a no-reply only: a
read timeout, `Display not found`, or `No displays found.` A `VCP D6 ERR` reply,
an unparseable reply, `DdcBusyError`, `DdcAccessError`, or a budget-skipped read
is indeterminate (10). A post-write read-back never yields 6 or 7; a 6 or 7 on a
write means the write call itself failed.

`off` never exits 9: one read is not two (ADR-0004), so a single readable
non-target reply is indeterminate (10) and names the observed mode. Standby
keeps the panel answering: two reads showing another mode are exit 9, and
silence after `--standby` is exit 10.

After an Off exit 10, do not re-run; the first run's single read is the whole
evidence and a re-run repeats it. Use the monitor's power button (ADR-0008).

## Guarantees

| # | Guarantee |
| --- | --- |
| 1 | stdout is either one JSON object or human lines, never both; exit 2 writes no stdout |
| 2 | diagnostics, remedies and raw ddcutil text go to stderr |
| 3 | no ANSI escapes in either stream |
| 4 | no write occurs for `status`, `detect`, or a no-op switch, `set` or `off` |
| 5 | a re-run of `switch X` is safe: no-op when X already landed |
| 6 | the process exits within `--budget`; no child outlives it |
| 7 | the exit code identifies the outcome; `error.code` narrows it when `--json` is used |
| 8 | the TUI is the only mode that writes escape sequences, and only to a TTY |
| 9 | the only VCP features ever written are `0x60`, `0x10`, `0x12`, `0x62` and `0xd6`; each code is written at most once per invocation, and `off` writes `0xd6` only values `0x04` and `0x02` |
| 10 | a re-run of `off` writes nothing when the panel answers and is already off; when the panel is off it exits 3, 6, 7 or 8 with no write |

## Environment

| Variable | Effect |
| --- | --- |
| `XDG_RUNTIME_DIR` | Lock directory; if unset, `~/.cache/monitorctl` (mode 0700) |
| `MONITORCTL_DEBUG=1` | Traceback on unexpected exceptions |
| `PATH` | Must contain `ddcutil` (exit 5 otherwise) |
| `LC_ALL` | Forced to `C` for the child |
