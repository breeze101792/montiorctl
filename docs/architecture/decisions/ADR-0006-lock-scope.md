# ADR-0006 — One tool lock in the runtime dir; never lock the I2C device

Status: accepted.

## Context

Two things can touch the bus at once: a second `monitorctl` (double keypress,
keybind plus script) and a bare `ddcutil` run or a desktop daemon. ddcutil takes
an exclusive `flock` on the device, but its contention message is
`flock() for /dev/i2c-5 failed` followed by `Display not found`, rc 1 — which
looks like a missing monitor.

## Decision

Take an exclusive `flock` on `$XDG_RUNTIME_DIR/monitorctl.lock`; if that variable
is unset, use `~/.cache/monitorctl/lock` with the directory created mode 0700.
Hold it for the whole operation, including sleeps and retries. Poll `LOCK_NB`
every 0.1 s until `--lock-timeout` (default 10 s), then exit 7.

The file is opened `O_CREAT|O_NOFOLLOW|O_CLOEXEC`, mode 0600, and the tool
refuses to use a lock it cannot verify as a regular file owned by the current
uid.

There is **no `/tmp` fallback**: `/tmp/monitorctl-<uid>.lock` is a predictable
name in a world-writable directory, so any local user could pre-create it, hold
the flock forever (a permanent exit 7), or plant a symlink.

Never lock the I2C device ourselves: `flock` is per open-file-description, so
holding it while spawning a child that flocks the same inode deadlocks parent
against child.

Treat `flock` in a child's stderr as `DdcBusyError` — proof the child never
acquired the device, so nothing was written and a retry is safe (two retries,
0.5 s apart).

## Alternatives rejected

| Alternative | Why not |
| --- | --- |
| Lock the device node | Deadlock against the child's own lock |
| PID file | Stale after a crash; `flock` already handles process death |
| No tool lock | Interleaved set/verify pairs give non-deterministic outcomes |
| `/tmp` fallback | Symlink and denial-of-service surface; the cache dir costs nothing |

## Consequences

- A killed process leaves nothing behind; the kernel drops the lock.
- A slow `detect` inside the lock makes a concurrent call wait, which is why
  the default timeout is 10 s.
- Two invocations never interleave a set and a verify.
