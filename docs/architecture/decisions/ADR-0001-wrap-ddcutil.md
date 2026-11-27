# ADR-0001 — Wrap the `ddcutil` CLI; do not reimplement DDC/CI

Status: accepted.

## Context

The tool needs two device operations — read VCP 0x60 and write VCP 0x60 — plus
a version probe. `ddcutil` 3.0.2 is installed and already handles the hard
parts: per-device locking, retry timing, DPMS wake, the MCCS checksum, and
display discovery.

## Decision

Shell out to `ddcutil` through one injectable runner. Pin parsing to the
observed 3.0.2 output (`ADR-0005`).

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| Raw `I2C_RDWR` ioctls over `/dev/i2c-N` | Reimplements checksums, retry timing, DPMS wake and error classification for two commands. Also bypasses ddcutil's device flock, so it would race desktop daemons |
| `libddcutil` through `ctypes` | A real machine interface, but adds a shared-library ABI dependency and a C error model; not worth it at this size |
| A shell one-liner | No discovery, no error taxonomy, no tests; the bus number is unstable (`ADR-0002`) |

## Consequences

- One external runtime dependency: `ddcutil` 3.x. Missing or major-version drift
  is exit 5, checked once per invocation for 0.003 s.
- Text parsing is version-sensitive; confined to one module and pinned by
  fixtures.
- The tool inherits ddcutil's per-device lock, which is what makes retry-on-busy
  safe.
