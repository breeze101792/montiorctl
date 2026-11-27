# Feature — status and discovery

Covers REQ-STA, REQ-DET, REQ-OUT.

## status

`monitorctl status` resolves the display, reads VCP 0x60, prints one line.

| Observed byte | stdout | JSON `observed` | Exit |
| --- | --- | --- | --- |
| 0x0f | `dp (0x0f)` | `{"name":"dp","vcp":15}` | 0 |
| 0x11 | `hdmi (0x11)` | `{"name":"hdmi","vcp":17}` | 0 |
| 0x19 | `tb (0x19)` | `{"name":"tb","vcp":25}` | 0 |
| anything else | `unknown (0x12)` | `{"name":"unknown","vcp":18}` | 0 |
| unreadable | — (stdout empty) | `"observed":null`, `error.code="unresponsive"` | 8 |

An unknown but readable byte is a normal result. The panel's plain output and
its capabilities string disagree about 0x19, so the tool reports the byte and
never invents a name.

After `monitorctl off`, the panel may not answer at all. `status` then exits 3 or
8 with no line on stdout. That is not evidence the `off` failed; the panel is
off and the power button is the wake path.

Cost: version guard + `detect` + one read. `detect` alone measured 1.5–2.6 s and
the read 0.25–0.33 s, so expect 2–3 s, up to about 8 s under contention. It
takes the lock, so a concurrent switch delays it (exit 7 past the lock timeout).

## detect

`monitorctl detect` lists every parsed DDC display and marks the configured
target.

```
$ monitorctl detect
* 1  DEL:DELL U2725QE:6GBQPF4  bus /dev/i2c-5  card1-DP-1
- 2  DEL:DELL P2419H:8H2XK33  bus /dev/i2c-9  card1-HDMI-A-1
```

- `*` marks the target, `-` marks the rest.
- Identity is manufacturer `DEL`, model `DELL U2725QE`, serial `6GBQPF4`;
  `--serial` changes only the serial.
- A display block without a `Monitor:` line is skipped, not fatal.
- An empty result is exit 3; a duplicate identity is exit 4, with both
  candidates named on stderr and listed in JSON.
- `detect` never writes.

## `--json`

Every command accepts `--json` and emits one object (`contracts/schemas.md`),
except a usage error, which is human text on stderr with exit 2. The exit code
still carries the outcome, so a status bar can do:

```
name=$(monitorctl status --json 2>/dev/null | jq -r '.observed.name // "none"')
```

`observed` is the field to read for the current input; `requested` and
`previous` belong to `switch`.
