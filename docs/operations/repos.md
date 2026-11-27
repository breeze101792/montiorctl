# Repositories and dependencies

OPS-REPOS-001.

## Runtime dependencies

| Dependency | Version | Source | Why | Failure if absent |
| --- | --- | --- | --- | --- |
| `ddcutil` | 3.x (tested 3.0.2) | Arch package `ddcutil` | The only DDC/CI transport (`ADR-0001`) | exit 5, `ddcutil_missing` |
| `i2c-dev` kernel module | in-tree | kernel | Creates `/dev/i2c-*` | no displays found, exit 3 |
| `udev` uaccess rule for I2C | shipped by `ddcutil` | package | Grants the console user access | exit 6, `permission_denied` |

## Python dependencies

None. `pyproject.toml` keeps an empty dependency list (REQ-CLI-004) so the tool
runs on a bare Arch install.

## Build dependencies

| Dependency | Version | Purpose |
| --- | --- | --- |
| `setuptools` | ≥ 61 | PEP 621 metadata, `src` layout |
| `uv` or `venv` + `pip` | current | Isolated install, because the system Python is externally managed |

## Vendor / reference material

None. Unlike `smartusbhub`, there is no vendor SDK: the device protocol is the
public MCCS/DDC-CI standard and its implementation is the system `ddcutil`.

## Repositories

| Repo | Role |
| --- | --- |
| `/mnt/projects/monitor` | This project |
| `/mnt/projects/smartusbhub` | Design and layout reference only; no code is shared |

## Upgrade policy

| Change | Action |
| --- | --- |
| `ddcutil` 3.x minor/patch | Re-run the fixture-based suite, then the on-target checklist |
| `ddcutil` 4.x | Treat as a new contract: update `contracts/protocols.md`, re-record fixtures, raise the accepted major |
| A second monitor | `--serial`; no code change unless a second backend appears |
