# Build

OPS-BUILD-001.

## Toolchain

| Item | Requirement | Verified on target |
| --- | --- | --- |
| Python | 3.10 or newer, standard library only | 3.14.9 |
| `ddcutil` | 3.x on `PATH` | 3.0.2 |
| `i2c-dev` | loaded, so `/dev/i2c-*` exists | loaded |
| Packager | `uv` (installed) or a plain venv | `uv` at `/usr/bin/uv` |

Arch marks the system Python externally managed
(`/usr/lib/python3.14/EXTERNALLY-MANAGED`), so `pip install` into the system
interpreter fails. Use `uv tool install`, `uv pip`, or a venv.

## Layout

```
/mnt/projects/monitor/
├── pyproject.toml          setuptools, src layout, no dependencies
├── tui.sh                  launcher: PYTHONPATH=src python3 -m monitorctl
├── src/monitorctl/
│   ├── __init__.py         __version__
│   ├── __main__.py         python -m monitorctl
│   ├── types.py            MOD-0001
│   ├── ddc.py              MOD-0002
│   ├── ops.py              MOD-0003
│   ├── sysfs.py            MOD-0007
│   ├── cli.py              MOD-0004
│   ├── view.py             MOD-0005
│   └── tui.py              MOD-0006
└── tests/
```

## Commands

| Task | Command |
| --- | --- |
| Dev environment | `uv venv && uv pip install -e .` |
| Run without installing | `PYTHONPATH=src python3 -m monitorctl status` |
| Launch the TUI uninstalled | `./tui.sh` |
| Test | `PYTHONPATH=src python3 -m unittest discover -s tests -t . -v` |
| Install as a tool | `uv tool install --editable .` |
| Version | `monitorctl --version` |

## Build-time rules

| # | Rule |
| --- | --- |
| 1 | `pyproject.toml` declares `requires-python = ">=3.10"` and an empty dependency list |
| 2 | No 3.12+-only syntax; the installed interpreter is 3.14, and 3.10 is a declared floor with no 3.10 interpreter available to test |
| 3 | No third-party import in `src/` (T-1040) |
| 4 | No subprocess call outside `ddc.py` (T-1015) |
| 5 | No I2C bus literal or `--bus` flag in `src/` (T-1039) |

## Failure modes at build time

| Symptom | Cause | Fix |
| --- | --- | --- |
| `externally-managed-environment` | system `pip` | use `uv` or a venv |
| `No module named monitorctl` | `src` layout without install | prefix `PYTHONPATH=src` |
| Version mismatch on `monitorctl` | an older copy earlier in `PATH` | `command -v monitorctl`, reinstall with `uv tool` |
