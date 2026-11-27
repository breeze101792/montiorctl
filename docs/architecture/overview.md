# Architecture Overview

ARCH-001. Companion module contracts: `modules/types.md`, `modules/ddc.md`,
`modules/ops.md`, `modules/cli.md`, `modules/view.md`, `modules/tui.md`.

## Shape

One process. Two front ends — an interactive TUI and a scriptable CLI — over one
policy core. No daemon, no cache, no configuration file (ADR-0003, ADR-0007).

```
              ┌──────────┐        ┌──────────┐
   keys ─────▶│   tui    │        │   cli    │◀───── argv
              │ 100ms    │        │ argparse │
              │ tick     │        └────┬─────┘
              │ worker   │             │
              └───┬──┬───┘             │
        ScreenState│  │ ops            │ ops
              ┌────▼┐ │                 │
              │ view│ │                 │
              └─────┘ │                 │
                    ┌─▼─────────────────▼─┐
                    │        ops          │  lock, deadline, retries,
                    │                     │  one write, verification,
                    └──────────┬──────────┘  outcomes
                               │
                    ┌──────────▼──────────┐
                    │        ddc          │  subprocess + parsing
                    └──────────┬──────────┘
                               │
                        ddcutil ─▶ /dev/i2c-N ─▶ panel
```

Dependency direction, acyclic:

| Module | May import | Must not import |
| --- | --- | --- |
| `types.py` | stdlib | any project module |
| `view.py` | `types` | `ops`, `ddc`, `cli`, `tui` |
| `ddc.py` | `types` | `ops`, `view`, `cli`, `tui` |
| `sysfs.py` | `types` | `ddc`, `ops`, `view`, `cli`, `tui` |
| `ops.py` | `types`, `ddc`, `sysfs` | `view`, `cli`, `tui` |
| `tui.py` | `types`, `ops`, `view`, `ddc` (construct) | `cli` |
| `cli.py` | `types`, `ops`, `ddc` (construct), `tui` | — |

## Modularisation decision

Six modules. Each has a trigger; nothing else in the draft shape survives.

| Module | Trigger | Rejected alternative |
| --- | --- | --- |
| `types.py` (MOD-0001) | The vocabulary crosses every boundary; putting it in `ddc` would create a cycle | An `hal/` package with an ABC: the seam is an injected callable |
| `ddc.py` (MOD-0002) | Must be the only place that runs a subprocess or parses ddcutil text (ADR-0005) | Parsing in the front ends |
| `ops.py` (MOD-0003) | Lock, deadline, retries and outcomes must be testable without wall-clock time, and shared by both front ends | Duplicating policy in `tui` — the failure mode this ADR exists to prevent |
| `sysfs.py` (MOD-0007) | EDID and connector facts come from files with a fixed layout; they need their own parser and a fake tree to test | Reading `/sys` inline in `view` or `ops` |
| `view.py` (MOD-0005) | A pure renderer is the only way to golden-test a TUI | Rendering inside the loop; untestable frames |
| `tui.py` (MOD-0006) | Terminal modes, keys, threading and tick are their own concern | Merging into `cli`; a 700-line module with two personalities |
| `cli.py` (MOD-0004) | argv grammar, rendering and the exit-code map are the public script contract | A `__main__.py` with everything |

Cut on purpose: `hal/` and `app/` packages, `constants.py`, a driver registry,
an ABC over the backend, a config file, a `Monitor` domain object, a separate
`menu.py` (one page), a separate worker module (one thread).

## Data flow of one switch

1. The front end selects a target `InputSource` (argv or cursor).
2. `ops.switch()` takes the lock, then calls `ddc.resolve()`.
3. `ddc.resolve()` runs `ddcutil --brief detect` once, returning `MonitorInfo`.
4. `ops` pre-reads via `ddc.get_input()`. Equal to target → no-op, return.
5. `ops` writes once via `ddc.set_input()`, sleeps 1.5 s, reads back, and sleeps
   1.5 s before a second read if needed (ADR-0004).
6. The front end renders the outcome: one line on stdout, or the TUI status
   line plus badge.

## Data flow of one power-off

1. The front end selects `off` or `--standby` (`PowerMode`).
2. `ops.set_power()` takes the lock, then calls `ddc.resolve()`.
3. `ops` pre-reads `0xd6`; equal to the target → no-op, return.
4. `ops` writes once via `ddc.set_power()`, sleeps 1.5 s, and reads back.
   Off uses one read; standby uses up to two (ADR-0008).
5. The front end renders the outcome: `powered off (0x04)`, the unverified
   suffix, or an indeterminate status that names a readable non-target mode.
   Off has no rejected outcome.

## Front ends

| | TUI (`tui`) | CLI (`cli`) |
| --- | --- | --- |
| Entry | `monitorctl` on a TTY, or `monitorctl tui` | `monitorctl <command>` |
| Loop | 100 ms tick, one worker thread | none, one shot |
| Blocking | never; DDC work is off-thread | by design |
| Output | ANSI frame on the alternate screen | one line, no escapes |
| Contract | none (human) | exit codes + JSON (IF-0001, IF-0002) |
| Tests | golden frames from the mockup | end-to-end over a fake runner |

## Test seams

| Seam | Injected at | Proves |
| --- | --- | --- |
| `runner(argv, timeout) -> ProcResult` | `DdcUtil` | argv, parsing, error map, outcomes, exit codes |
| `clock()` / `sleep()` | `Ops`, `tui.run` | deadline, settle sequence, refresh timing, without waiting |
| `lock_path` | `Ops` | contention in a temp directory |
| `stdin`/`stdout` streams | `tui.run` | key routing, frames, terminal restore |

## Invariants

| # | Invariant |
| --- | --- |
| INV-001 | All `ddcutil` execution and parsing lives in `ddc.py` |
| INV-002 | No bus number is hardcoded, persisted, or exposed as a flag (ADR-0002) |
| INV-003 | `switch` and `off` issue at most one `setvcp` per invocation; `set` issues one per changed feature. Every write is one of `0x60`, `0x10`, `0x12`, `0x62` or `0xd6`; none when the pre-read matches |
| INV-004 | An unverifiable write is success only for an acknowledged Off write (ADR-0008); a timed-out power write is never rejected |
| INV-005 | Every outcome maps to one exit code; `--json` always carries `outcome` |
| INV-006 | Any invocation ends within the budget; no child outlives the parent |
| INV-007 | After a write is sent, a read failure on the CLI path is indeterminate (10), except an acknowledged Off write followed by silence (0, `verified:false`) |
| INV-008 | Both front ends go through `ops`; neither re-implements policy |
| INV-009 | The TUI takes the lock per action, never for the session |
