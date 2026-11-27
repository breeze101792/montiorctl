# ADR-0003 — No daemon, no listener; one shot per action

Status: accepted; amended by ADR-0007, which adds an interactive TUI as a second
front end.

## Context

The job is two switches a day. The monitor's DDC/CI answers on the inactive
input, so a host can drive both directions without any helper on the other side.

## Decision

No background process and no network interface. Each action is one process that
takes the lock, does the work and exits. The interactive page added later
(`ADR-0007`) is a foreground process with the same lifetime rule: it holds no
lock between actions, and quitting ends it.

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| Daemon with a socket or HTTP API | Adds supervision, stale-socket handling and an attack surface; nothing needs to be persistent |
| TUI like `smartusbhub` | One boolean state, no browsing |
| Built-in hotkey handling (evdev listen) | Needs a privileged device, duplicates the WM |
| Polling auto-switch | Requires a policy the user has not stated, and writes NVRAM on every change |

## Consequences

- No state to get stale; every call rediscovers the monitor (ADR-0002).
- Latency per call is 1.5–3 s, which is fine for a deliberate keypress and too
  slow for a status bar that polls faster than once every few seconds.
- A "switch while at host B" trigger remains an open question, not a silent gap.
