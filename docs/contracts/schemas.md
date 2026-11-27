# IF-0002 — JSON output schema

`--json` writes exactly one JSON object to stdout, followed by a newline, for
every command and for exit codes 0 and 3–10. Exit 2 (usage) writes nothing to
stdout; argparse-style usage goes to stderr.

## Top-level object

| Field | Type | Always present | Notes |
| --- | --- | --- | --- |
| `ok` | bool | yes | `true` only for exit 0 |
| `command` | string | yes | `status` \| `switch` \| `detect` \| `info` \| `set` \| `off` |
| `outcome` | string | yes | `success` \| `noop` \| `rejected` \| `indeterminate` \| `error` |
| `monitor` | object \| null | yes | resolved target |
| `requested` | object \| null | yes | `switch` only; null for `off` |
| `previous` | object \| null | yes | input before the write; null for `off` |
| `observed` | object \| null | yes | last successful input read-back; `status` reports here; null for `off` |
| `changed` | bool | yes | `set`: true when at least one feature was written. `switch` and `off`: true only on success. False for no-op, rejected `switch`/standby, indeterminate and error |
| `displays` | array | yes | `detect` and exit 4; empty otherwise |
| `info` | object \| null | yes | `info` command and the info page; null elsewhere |
| `power` | object \| null | yes | `off` only; null elsewhere |
| `error` | object \| null | yes | null on exit 0 |

## Nested objects

`monitor`:

| Field | Type | Example |
| --- | --- | --- |
| `mfg` | string | `DEL` |
| `model` | string | `DELL U2725QE` |
| `serial` | string | `6GBQPF4` |
| `bus` | string | `/dev/i2c-5` |
| `connector` | string | `card1-DP-1` |

`requested`, `previous`, `observed`:

| Field | Type | Notes |
| --- | --- | --- |
| `name` | string | `dp` \| `hdmi` \| `tb` \| `unknown` |
| `vcp` | integer | 0..255, the raw byte |

`power` (present only for `command:"off"`):

| Field | Type | Notes |
| --- | --- | --- |
| `requested` | power-mode object | `off` or `standby` |
| `previous` | power-mode object \| null | last read before the write; null if no pre-read; for a no-op, the pre-read |
| `observed` | power-mode object \| null | last successful read-back after the write; **no-op exception:** the pre-read, because no post-write read happens |
| `verified` | bool | true when `observed.vcp` equals `requested.vcp`, including a no-op |

A no-op is the one power result whose `observed` is not a post-write read. When
the pre-read equals the target, there is no write and no post-write read:
`previous` and `observed` are both that pre-read, `verified:true`, `changed:false`,
`outcome:"noop"`, exit 0. The general definition above is not silently broken;
this is its named exception (`requirements/features/power.md`,
`architecture/data-model.md`).

Power-mode object:

| Field | Type | Values |
| --- | --- | --- |
| `name` | string | `on` \| `standby` \| `suspend` \| `off` \| `off_soft` \| `unknown` |
| `vcp` | integer | 0..255, the raw VCP `0xd6` byte |

`info.power` keeps its display names (`On`, `Standby`, `Suspend`, `Off`,
`Off (soft)`, `0xNN`); the `power` object is the machine form. `verified:false`
with `outcome:"success"` is the acknowledged-and-silent Off case (ADR-0008).

`displays[]` carries the `monitor` fields plus `target` (bool). On exit 4 every
candidate is listed with `target:false`. `bus` is a path string in every object;
the integer behind it never appears in JSON.

`info`:

| Field | Type | Notes |
| --- | --- | --- |
| `manufacturer` | string | `DEL` |
| `product` | string | `0x4363` |
| `made` | string | `2026, week 11` |
| `edid` | string | `1.4` |
| `size_cm` | string | `60 x 34` |
| `mccs` | string | `2.1` |
| `status` | string | `connected` |
| `dpms` | string | `On` |
| `preferred` | string | `3840x2160` |
| `features` | integer | 44 |
| `brightness` | object \| null | `{"value":100,"max":100}` |
| `contrast` | object \| null | same |
| `volume` | object \| null | same |
| `power` | string \| null | `On`, `Standby`, `Suspend`, `Off`, `Off (soft)`, `0xNN` |

A field that cannot be read is `null`; the CLI renders it as `—`. `monitorctl
info` fills it from reads; `monitorctl set` fills it from the post-write reads
and sets `changed` true when a write happened.

`error`:

| Field | Type | Notes |
| --- | --- | --- |
| `code` | string | closed set below |
| `message` | string | one sentence, no newline |

| `code` | Exit | Cause |
| --- | --- | --- |
| `monitor_not_found` | 3 | nothing matched, or no display answered |
| `ambiguous` | 4 | more than one identity match |
| `ddcutil_missing` | 5 | binary not on `PATH` |
| `ddcutil_version` | 5 | major version outside 3.x |
| `permission_denied` | 6 | EACCES on the device |
| `busy` | 7 | lock timeout or DDC contention |
| `ddc_timeout` | 8 | a call timed out before any write |
| `unresponsive` | 8 | output unparseable before any write |
| `ddc_failed` | 8 | unclassified ddcutil failure; nothing was applied |
| `internal` | 8 | unexpected exception |
| `unsupported` | 8 | the panel reports the requested feature as `ERR` |
| `rejected` | 9 | two read-backs show a different value (switch and standby), or one for `set`; never `off` |
| `verify_failed` | 10 | write sent, no conclusive evidence that the target was reached; includes one readable non-target Off reply |

## Examples

```
$ monitorctl switch tb --json
{"ok":true,"command":"switch","outcome":"success",
 "monitor":{"mfg":"DEL","model":"DELL U2725QE","serial":"6GBQPF4",
            "bus":"/dev/i2c-5","connector":"card1-DP-1"},
 "requested":{"name":"tb","vcp":25},"previous":{"name":"dp","vcp":15},
 "observed":{"name":"tb","vcp":25},"changed":true,
 "displays":[],"info":null,"power":null,"error":null}
```

```
$ monitorctl switch dp --json          # exit 10
{"ok":false,"command":"switch","outcome":"indeterminate",
 "monitor":{"mfg":"DEL","model":"DELL U2725QE","serial":"6GBQPF4",
            "bus":"/dev/i2c-5","connector":"card1-DP-1"},
 "requested":{"name":"dp","vcp":15},"previous":null,"observed":null,
 "changed":false,"displays":[],"info":null,"power":null,
 "error":{"code":"verify_failed","message":"no readable reply after the write"}}
```

```
$ monitorctl off --json               # exit 0, acknowledged and silent
{"ok":true,"command":"off","outcome":"success",
 "monitor":{"mfg":"DEL","model":"DELL U2725QE","serial":"6GBQPF4",
            "bus":"/dev/i2c-5","connector":"card1-DP-1"},
 "requested":null,"previous":null,"observed":null,"changed":true,
 "displays":[],"info":null,
 "power":{"requested":{"name":"off","vcp":4},
          "previous":{"name":"on","vcp":1},
          "observed":null,"verified":false},
 "error":null}
```

A verified `off` differs only in `power.observed` (`{"name":"off","vcp":4}`)
and `power.verified:true`. An `off` whose read shows another mode is
indeterminate: exit 10, `power.observed` carries the observed mode (for example
`{"name":"on","vcp":1}`), `power.verified:false`, and `error.code:"verify_failed"`
with a message that names the mode. `off` never carries
`error.code:"rejected"`.

A no-op `off` or `--standby` emits `outcome:"noop"`, exit 0,
`power.previous` and `power.observed` both equal to the pre-read,
`power.verified:true`, and `changed:false`.

## Compatibility rules

| # | Rule |
| --- | --- |
| 1 | Names and types are frozen for the 0.x series; fields may be added, never removed or retyped |
| 2 | Consumers ignore unknown fields |
| 3 | `outcome` is always present, so a consumer never infers it from the exit code |
| 4 | `error.code` is the closed set above; an unclassified failure is `ddc_failed` or `internal` |
| 5 | `bus` is always the device path string |
| 6 | Exit 2 carries no JSON; every other code does |

Revision for `off`: `command` gains `off`, the top-level `power` field is new,
and `error.code` gains `unsupported`. All three are additive; no field is
removed or retyped.
