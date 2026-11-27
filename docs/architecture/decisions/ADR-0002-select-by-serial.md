# ADR-0002 — Identify the monitor by EDID serial, never by bus number

Status: accepted.

## Context

`/dev/i2c-5` was the monitor's DDC bus on the day of design. The machine has two
GPUs (RTX 4060 Ti and RTX 2070), so adapter enumeration order — and therefore the
bus number — can change across boots, driver updates and suspend cycles. A
script that hardcodes `--bus 5` will eventually write to another device or fail
confusingly.

## Decision

Every invocation runs `ddcutil --brief detect` once and selects the display whose
`(manufacturer, model, serial)` equals `(DEL, DELL U2725QE, 6GBQPF4)`. The bus
number is used only inside `ddc.py` for the calls that follow, and is never
persisted or exposed as a flag.

- Zero matches → exit 3.
- More than one match → exit 4, no write.
- `--serial` overrides the configured serial for testing and panel swaps.

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| Hardcode `--bus N` | Breaks after a reboot; may hit a different device |
| Match on model only | A second Dell monitor would be a candidate |
| Match on DRM connector (`card1-DP-1`) | Also boot-dependent, and meaningless in a dock setup |
| Store the bus in a config file | Adds staleness to a problem that has a correct discovery step |
| A `--bus` flag | A footgun that invites the failure mode above; the debug path is `detect` |

## Consequences

- One extra `detect` call (1.5–2.6 s) per invocation, inside the budget.
- Identity is data, not configuration; a panel swap of the same model is handled
  by `--serial`, and a different model needs a code change (the guard tuple).
- Ambiguity is a hard error, never a guess.
- The bus is assumed stable for the few seconds of one invocation. It can move
  on suspend or driver reload; the read-back is what catches that (RISK-0002).
