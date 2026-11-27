# Scope

## Purpose

The user shares one Dell U2725QE between two computers: an Arch Linux desktop on
DisplayPort (host A) and a second PC on Thunderbolt 4 (host B). Switching means
reaching for the OSD joystick. `monitorctl` replaces that with either an
interactive terminal app or a single scriptable command.

The monitor answered DDC/CI on the non-selected input for minutes during design
(`research/panel-facts.md` F-03), so host A can drive both directions. No
software is required on host B in v0.1. The same path powers the panel off at
the end of the day.

## Must-have — the v0.1 line

| Area | Items |
| --- | --- |
| Interactive TUI | one window, four pages plus a menu page, key driven, live input state, switch from the list, busy/error states, auto refresh (`features/tui.md`) |
| Scriptable CLI | `switch {dp\|hdmi\|tb}`, `status`, `detect`, `off [--standby]`, `--json` (`features/switch.md`, `features/query.md`, `features/power.md`) |
| Power | `monitorctl off` writes VCP `0xd6` = `0x04`; `--standby` writes `0x02`; TUI `o` (`features/power.md`) |
| Shared core | one `ops` layer behind both front ends, one lock, one deadline, one outcome vocabulary |
| Targeting | EDID serial `6GBQPF4`; refuse when ambiguous |
| Bounds | one write per `switch`/`off`, one per changed feature for `set`; up to two verify reads for switch/standby, one for off; ≤ 12 calls, ≤ 6 s sleeping, no hang |

**MVP line:** the TUI opens on host A, shows which input is active, switches the
panel with `Enter`, and powers it off with `o`; `monitorctl switch tb`,
`monitorctl off` and `monitorctl status --json` keep working for scripts.
Neither front end ever writes to another monitor, reports failure for a switch
that landed, or hangs.

## Should-have — only if it costs nothing

| Item | Judgement |
| --- | --- |
| Help page inside the TUI | Yes — one pure frame, no state |
| `--poll-interval` flag | Yes — one constant |
| Shell completion | No — not worth a file |
| Keybind snippets in the README | Yes — documentation only |

## Out of scope for v0.1

| Item | Why |
| --- | --- |
| GUI (X11/Wayland window) | The user asked for a TUI; a toolkit is a new dependency and a new failure surface |
| Mouse support | Keyboard-only keeps the renderer pure and testable |
| Daemon or background service | Two switches a day; a daemon adds a socket, a supervisor and stale state |
| Hotkey **binding** | The window manager owns keys; the design ships a `bindsym` example |
| `--dry-run` | It never makes the target active, so exit 0 would be a lie |
| Network listener on host A | The obvious answer to Q1, but a new attack surface; deferred |
| USB/KVM upstream switching | Not requested; the OSD pairing owns it (F-08) |
| Toggle or "next input" | Named targets are deterministic; HDMI is unused |
| Brightness, and any VCP other than `0x60`, `0x10`, `0x12`, `0x62`, `0xd6` | Not requested; `0xd6` is limited to Off and Standby |
| Wake or `on` over DDC | A panel that is off stops answering; waking over DDC needs DDC/CI disabled in the OSD, which removes the control path |
| Multiple monitors in one view | One target; `detect` lists the rest |
| Config file | One monitor, three fixed values; constants with cited sources (ADR-0002) |
| Windows/macOS port | `ddcutil` is the chosen backend (ADR-0001) |

## Assumptions

| # | Assumption | Consequence if wrong |
| --- | --- | --- |
| A1 | The three VCP 0x60 values stay valid for this panel | Read-back catches it; exit 9 |
| A2 | `ddcutil` stays the only transport | Reopen ADR-0001 |
| A3 | Only host A runs the tool in v0.1 | Q1 stays open |
| A4 | One user owns host A's session | Lock is per-user; state file is per-user |
| A5 | DDC/CI keeps answering on the inactive input for the duration of a switch | Verified for minutes; the OSD is the fallback if it expires (RISK-0001) |
| A6 | Switching to a powered-off host shows no signal and is a success | With `TBT Switch when PC Sleep` the panel may override → exit 9 |
| A7 | The TUI runs on a real TTY | Non-TTY exits 2; the CLI is the non-interactive path |
| A8 | This panel accepts VCP `0xd6` values `0x04` (Off) and `0x02` (Standby), and an Off write is followed by silence | Unsupported feature → exit 8; a readable different mode after Off → indeterminate exit 10; silence after Off → success unverified (ADR-0008) |
