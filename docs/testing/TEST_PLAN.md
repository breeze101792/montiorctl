# Test plan

T-PLAN-001. Design-time strategy; `tester` owns this file after implementation.

## Layers

| Layer | Where | Proves | Framework |
| --- | --- | --- | --- |
| Unit + end-to-end over a fake runner | host, no hardware | argv contract, parsing, error map, outcomes, exit/error codes, JSON, lock, deadline, sleep sequence | `unittest` (stdlib) |
| On-target checklist | the real panel on host A | that ddcutil behaves as the fixtures record; real latency; `status` from the inactive host | manual, recorded below |

No third-party test dependency.

## Layout

```
tests/
├── __init__.py
├── fixtures.py        recorded ddcutil outputs + FakeRunner
├── fakes.py           FakeOps, FakeTerminal, FakeClock
├── test_types.py
├── test_ddc.py
├── test_ops.py
├── test_view.py
├── test_tui.py
└── test_cli.py
```

Run: `PYTHONPATH=src python3 -m unittest discover -s tests -t . -v`

## Fake runner

`FakeRunner` implements `Runner = Callable[[Sequence[str], float], ProcResult]`.

| Feature | Purpose |
| --- | --- |
| `script(argv_pattern, results)` | return a sequence of `ProcResult`; the last repeats |
| `record` | every argv seen, in order, with the timeout it was given |
| `raises` | raise `FileNotFoundError` to simulate a missing binary |
| `blocked` | a result marked `timed_out`, to simulate the child being killed |

Fixtures are verbatim recorded text (`contracts/protocols.md`):

- `VCP 60 SNC x0f`, `x11`, `x19`, and `x0f0f` (duplicated-byte case)
- `VCP D6 SNC x04`, `x02`, and `VCP D6 ERR`
- the `--brief detect` block for `DEL:DELL U2725QE:6GBQPF4`
- a second display block, and a junk block without `Monitor:`
- `No displays found.` rc 0; `Display not found` rc 1
- `flock() for /dev/i2c-5 failed` + `Display not found`, rc 1
- an EACCES diagnostic, rc 1
- `ddcutil 3.0.2`, `ddcutil 4.0.0`
- a negative fixture: plain `Invalid value (sl=0x19)` must never be requested

## Rules the suite enforces

1. No test touches `/dev/i2c-*` or spawns a real `ddcutil`.
2. No test waits: `clock` and `sleep` are injected into `Ops`; the fake clock
   records the requested sleep sequence instead of sleeping.
3. Device assertions read `record`, never a mock's internals.
4. `subprocess.run` is patched to raise in one test, proving only `ddc.py` uses
   it.
5. Every exit code 0, 2, 3, 4, 5, 6, 7, 8, 9, 10 appears in at least one test.
6. Lock tests use two descriptors on one temp path inside the same process
   (`flock` is per open-file-description, so they genuinely contend).

## On-target checklist

| # | Check | Pass condition |
| --- | --- | --- |
| 1 | `monitorctl detect` | one display, serial `6GBQPF4`, exit 0 |
| 2 | `switch tb`, then `status` from host A | panel on host B; `status` prints `tb (0x19)` |
| 3 | `switch dp` while host B owns the panel | panel back on host A, exit 0, about 1 s |
| 4 | repeat `switch dp` | `already on dp (0x0f)`, exit 0, no write |
| 5 | `swaymsg -t get_outputs` before and after | identical JSON |
| 6 | 20 alternating switches | all exit 0; none exit 9 or 10 |
| 7 | panel asleep (Q3) | record the result; no hang, no wrong exit code |
| 8 | fixture comparison | `ddcutil --version`, `--brief detect`, `--terse getvcp 60` match the recorded fixtures byte for byte |
| 9 | `monitorctl off` | exit 0 if the read is `x04` or genuine silence; a readable non-target is exit 10; record which no-reply form ddcutil printed; power on with the button |
| 10 | `monitorctl off --standby` | exit 0 if the read-back is `x02`; record 9 if two reads show another mode and 10 if indeterminate; record DDC liveness in standby |

## Not covered by code

| Item | Why |
| --- | --- |
| Real DPMS/suspend behaviour | Needs a physical sleep cycle (Q3) |
| The panel's reply after Off or Standby | Needs the real panel; the contract is fixed, the observation is recorded by T-6016 |
| OSD override (`Auto Select`, `TBT Switch when PC Sleep`) | A hardware setting; exercised manually as exit 9 |
| Behaviour on host B | Out of scope in v0.1 (Q1) |
| NVRAM write wear | Not measurable without vendor tooling; mitigated by the no-op path |
