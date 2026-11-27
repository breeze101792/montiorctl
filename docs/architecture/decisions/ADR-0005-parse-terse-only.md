# ADR-0005 — Parse only structured output; pin the locale; never guess an error

Status: accepted.

## Context

`ddcutil` has no machine-readable mode and returns 0 or 1. Its plain
`getvcp 60` output is actively misleading on this panel: it prints
`Invalid value (sl=0x19)` for a value its own capabilities string advertises.
Its stderr carries lock diagnostics mixed with English prose.

## Decision

1. Use `--terse` for `getvcp` and `--brief` for `detect`; parse only the
   structured tokens (`VCP 60 SNC xNN`, `I2C bus:`, `Monitor: MFG:MODEL:SERIAL`).
2. Never request plain-mode `getvcp` for a value that decides an outcome.
3. Force `LC_ALL=C` in the child environment so prose patterns stay stable.
4. Pass `--noconfig` so a user `ddcutilrc` cannot change sleeps or output.
5. Map text to a small set of typed errors with an explicit ordered table; an
   unmatched failure becomes the residual `DdcCommandError` carrying the raw
   text, never a confident wrong classification.
6. Pin the accepted major version (3.x). Anything else is exit 5, because the
   parser is text-based.

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| Parse plain output and the names it provides | Names disagree with capabilities and with reality (0x19) |
| Version-agnostic parsing with fuzzy matching | A wrong-specific error is worse than a generic one |
| Localised parsing | Breaks on any non-English locale |
| Vendoring a fixed ddcutil binary | An Arch system package is the supported path; the tool degrades loudly instead |

## Consequences

- Version drift surfaces as exit 5 or an unparseable error carrying raw text.
- Updating the parser is localised to `ddc.py` and its fixtures.
- Two documented exceptions to terse-only parsing: `--version` (one regex) and
  plain `capabilities`, which the tool reads only as design evidence and never
  during a command.
