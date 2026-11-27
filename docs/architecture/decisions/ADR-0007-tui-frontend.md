# ADR-0007 — TUI and CLI share one core; the TUI is the interactive default

Status: accepted.

## Context

The first design produced only a one-shot CLI. The user wants an interactive
terminal app like `hubctl` in `smartusbhub`: a live view of the panel state and a
keypress to switch. Scripts still need a non-interactive path, and the switch
logic must not exist twice.

## Decision

1. Add two modules: `view` (pure renderer) and `tui` (session loop).
2. `ops` stays the single implementation of lock, deadline, retries, write,
   verification and outcomes. Both front ends call it.
3. `monitorctl` with no arguments on a TUI starts the TUI; `monitorctl tui` is
   explicit; subcommands remain the script interface; a non-TTY without a
   subcommand exits 2.
4. The renderer is pure and golden-frame tested by parsing the mockup HTML,
   the same technique `smartusbhub` uses.
5. DDC work runs on one worker thread so the UI never freezes; no operation is
   cancelled.

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| TUI only, no CLI | Loses keybind scripting and the status bar; both already exist |
| CLI only | The user's actual request: he wants to see and drive the state |
| A GUI toolkit (GTK/Qt) | A large dependency, a display-server dependency, and a second design language for one switch |
| `curses` | Available, but the frame is a fixed box; raw ANSI keeps the renderer pure and testable against golden frames, and matches `smartusbhub` |
| Run `ops` inline in the loop | A 2–4 s switch would freeze input and the spinner |
| Cancel an in-flight switch on quit | The write may be mid-flight; leaving it to complete is safer and it is only seconds |

## Consequences

- Two front ends, one policy layer; a change to the switch algorithm lands once.
- The TUI is untestable without a pure renderer, so `view` is a hard boundary.
- A non-TTY run is a usage error, which keeps cron and status-bar usage on the
  CLI.
