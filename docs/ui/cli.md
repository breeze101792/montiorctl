# CLI interface

UI-CLI-001. The terminal is the only interface; a rendered reference of every
state is in `mockup/index.html`.

## Help text (target)

```
monitorctl — control the Dell U2725QE over DDC/CI

usage:
  monitorctl status                     report the active input
  monitorctl info                       panel, link and feature details
  monitorctl set <feature> <value>      write one feature
  monitorctl switch <input>             activate an input
  monitorctl off [--standby]            power the panel off, or set standby
  monitorctl detect                     list DDC displays, mark the target

inputs:  dp (0x0f)   hdmi (0x11)   tb (0x19)
aliases: displayport, dp1 | hdmi1 | thunderbolt, tb4
features: brightness (0x10)   contrast (0x12)   volume (0x62), value 0..100

options:
  --json                machine-readable output (one object)
  --serial SERIAL       target this EDID serial (default 6GBQPF4)
  --budget SECS         total deadline (default 25)
  --lock-timeout SECS   wait for another instance (default 10, 0 = fail fast)
  --standby             with off only: write 0x02 (standby) instead of 0x04 (off)
  --version             print version
  -h, --help            this text

exit codes:
  0 ok · 2 usage · 3 no monitor · 4 ambiguous · 5 ddcutil missing/unsupported
  6 permission · 7 busy · 8 not read or refused before the change · 9 rejected
  10 indeterminate

notes:
  Already on the target is success with no write.
  10 means the write may have landed: re-run the same command, it is safe.
  Exception: after an off exit 10, do not re-run; use the monitor's power button.
  After off the panel stops answering DDC/CI; a silent acknowledged write is
  still exit 0. The monitor's power button is the wake path.
  A monitor asleep on, or showing, the other host may need the OSD.
  --standby is accepted only with off; bare --standby is a usage error.
```

## Human messages

| Situation | stdout |
| --- | --- |
| status | `dp (0x0f)` |
| status, unmapped byte | `unknown (0x12)` |
| switch | `switched to tb (0x19)` |
| no-op | `already on tb (0x19)` |
| rejected | `monitor shows hdmi (0x11), requested tb (0x19)` |
| indeterminate | `write sent; could not verify: no reply to VCP 0x60` |
| off verified | `powered off (0x04)` |
| off no-op | `already off (0x04)` |
| off unverified | `powered off (0x04); sent, not verified` |
| off indeterminate, readable reply | `write sent; monitor shows On (0x01), could not verify Off (0x04)` |
| off indeterminate, no readable reply | `write sent; could not verify power mode` |
| standby verified | `on standby (0x02)` |
| standby no-op | `already on standby (0x02)` |
| standby rejected | `monitor shows On (0x01), requested Standby (0x02)` |
| standby indeterminate | `write sent; could not verify power mode` |
| info | four aligned lines, below |
| detect | `* 1  DEL:DELL U2725QE:6GBQPF4  bus /dev/i2c-5  card1-DP-1` |

`monitorctl info` prints the same bundle as the TUI page, one line per block:

```
monitor  DEL:DELL U2725QE:6GBQPF4   bus /dev/i2c-5  card1-DP-1
panel    product 0x4363  made 2026, week 11  EDID 1.4  size 60 x 34 cm  MCCS 2.1
link     connected  dpms On  preferred 3840x2160  features 44
features brightness 100/100  contrast 75/100  volume 50/100  power On
```

A field that could not be read prints `—`.

`off` never prints a refusal line or exits 9: one readable non-target reply is
indeterminate and names the observed mode. Only switch, set and standby can exit
9.

Error shape on stderr: `monitorctl: <message>`, plus one remedy line for exit
codes 5, 6 and 8. Exit 2 prints the usage block instead.

## Formatting rules

| Rule | Reason |
| --- | --- |
| One line per command (one per display for `detect`) | Fits a status bar and a keybind toast |
| No colour, no box drawing, no spinner | Must work when piped |
| Input names lowercase; power names title case; hex lowercase with `0x` | Matches the fixtures (`0x0f`, `0x19`, `0x04`) |
| Errors name the next action, not the failure alone | The user is mid-switch; the fix must be obvious |
| `unknown` is not an error | The panel may report a byte the tool does not name |
| `off` unverified says so on stdout | Exit 0 alone hides that no read came back |

## States

One state per invocation; the tool holds no view.

| State | Render | Exit |
| --- | --- | --- |
| Idle result | one line | 0 |
| No-op | one line, `already on …` | 0 |
| Power unverified | one line, `powered off (0x04); sent, not verified` | 0 |
| Refusal (switch, set, standby) | one line, observed vs requested | 9 |
| Uncertainty | one line, `write sent; could not verify: …` | 10 |
| Error | stderr only, stdout empty | 2–8 |
