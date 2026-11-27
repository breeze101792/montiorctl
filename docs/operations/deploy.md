# Deploy

OPS-DEPLOY-001. This is a per-user install on host A; there is no service, no
root step, and nothing to flash.

## Usage

```
./tui.sh              # interactive page, no install needed
monitorctl            # same, when installed
monitorctl status     # one line, for scripts
monitorctl switch tb  # one press, no window
monitorctl off        # power the panel off; --standby for standby
```

The TUI needs a real terminal; piping it is exit 2.

## Install

```
cd /mnt/projects/monitor
uv tool install --editable .          # puts monitorctl in ~/.local/bin
monitorctl detect                      # expected: one display, serial 6GBQPF4
```

The executable needs no arguments to be useful; everything has a default.

## Permissions

`ddcutil` needs read/write on `/dev/i2c-*`. On the target machine those nodes are
`crw-rw----+ root i2c` with a `uaccess` ACL for the logged-in user, which is
sufficient at the console. If access fails (exit 6):

| Check | Command |
| --- | --- |
| Node exists | `ls -l /dev/i2c-*` |
| Module loaded | `modprobe i2c-dev` (or a file in `/etc/modules-load.d/`) |
| Group membership | `id -nG \| grep i2c`; `usermod -aG i2c "$USER"` then re-login |
| Driver view | `ddcutil environment` |

The udev rule's own comment warns of transitory EACCES just after resume; the
tool retries once for exactly that reason (REQ-DIA-006).

## Keybinds

Wayland/sway on host A:

```
# the interactive page in a floating terminal
bindsym $mod+Shift+F9 exec foot --title monitorctl monitorctl

# or a one-press switch without a window
bindsym $mod+Shift+F1 exec monitorctl switch tb
bindsym $mod+Shift+F2 exec monitorctl switch dp

# power off at the end of the day; the panel goes dark
bindsym $mod+Shift+F3 exec monitorctl off
```

The panel goes black for about a second as the input changes. That is the
monitor re-training the link, not a failure.

## Status in a bar

```
name=$(monitorctl status --json 2>/dev/null | jq -r '.observed.name // "none"')
```

Each poll runs the version guard, a `detect` and one DDC read: 2–3 s typical,
up to about 8 s under contention. Do not poll faster than every few seconds.

## Operating rules

| Rule | Reason |
| --- | --- |
| Disable `Auto Select` and `TBT Switch when PC Sleep` in the OSD | Both override a scripted input and surface as exit 9 |
| Do not bind a key to both inputs at once | Two invocations serialise on the lock; the last one wins |
| Treat exit 10 as "re-run the same command" for switch, standby and set | The write may have landed; the no-op path makes the re-run safe |
| Treat `off` exit 0 as done even when `power.verified` is false | Silence after an acknowledged Off write is expected (ADR-0008) |
| Do not retry `off` when it exits 3, 6, 7 or 8 after a known off | The panel is already off; no write occurred; wake it with the power button |
| Do not re-run `off` after exit 10 | The first run's single read is the whole evidence; use the monitor's power button |
| Expect exit 8 while the panel is asleep on the other host | The tool cannot wake it over DDC (Q3) |
| Keep `ddcutil` at 3.x | Parsing is pinned; a major bump is exit 5 |

## Rollback

`uv tool uninstall monitorctl`. No state, no config, no service, nothing else is
touched. The lock file lives in `$XDG_RUNTIME_DIR` and disappears with the
session.
