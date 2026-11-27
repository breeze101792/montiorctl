# Data model

No database and no persisted state. The entities below are in-process values;
the only file the tool owns is a lock file.

## Entity — Input Source

| Field | Type | Values | Notes |
| --- | --- | --- | --- |
| `vcp` | int (0..255) | 0x0f, 0x11, 0x19, any readable byte | raw VCP 0x60; source of truth |
| `name` | str | `dp`, `hdmi`, `tb`, `unknown` | derived from `vcp` |

Aliases resolve before any device access:
`displayport`/`dp1`→`dp`, `hdmi1`→`hdmi`, `thunderbolt`/`tb4`→`tb`.

## Entity — Monitor Info

| Field | Type | Example | Lifetime |
| --- | --- | --- | --- |
| `mfg` | str (3 chars) | `DEL` | one invocation |
| `model` | str | `DELL U2725QE` | one invocation |
| `serial` | str | `6GBQPF4` | one invocation |
| `bus` | int | `5` | one invocation; never persisted |
| `connector` | str | `card1-DP-1` | one invocation; display only |

Identity is `(mfg, model, serial)`; `--serial` replaces only the serial. `bus`
is an int inside the process and is rendered as `/dev/i2c-5` only when printed
or serialised as JSON.

## Entity — Proc Result

| Field | Type | Notes |
| --- | --- | --- |
| `argv` | tuple[str, ...] | exactly as executed; tests assert on it |
| `rc` | int | ddcutil returns 0 or 1 only |
| `stdout` | str | decoded UTF-8, `LC_ALL=C` |
| `stderr` | str | decoded; may be verbose |
| `timed_out` | bool | true when the child was killed at its timeout |

## Entity — Outcome

| Enum | JSON | Meaning | Exit |
| --- | --- | --- | --- |
| `SUCCESS` | `success` | target reached; for `off`, an acknowledged write may be unverified | 0 |
| `NOOP` | `noop` | target already set before any write | 0 |
| `REJECTED` | `rejected` | a read-back shows a different value: two reads for switch and standby, one for `set`; `off` never reaches this outcome | 9 |
| `INDETERMINATE` | `indeterminate` | write sent, no conclusive evidence; includes one readable non-target Off reply | 10 |
| `ERROR` | `error` | nothing written, or the operation failed before the target changed | 3–8 |

JSON uses `outcome.name.lower()`. `SUCCESS` with `verified:false` exists only for
`off` (ADR-0008).

## Entity — Power Mode

| Field | Type | Values | Notes |
| --- | --- | --- | --- |
| `vcp` | int (0..255) | 0x01, 0x02, 0x03, 0x04, 0x05, any readable byte | raw VCP `0xd6` |
| `name` | str | `on`, `standby`, `suspend`, `off`, `off_soft`, `unknown` | machine form for JSON |

Targets are `off` (`0x04`) and `standby` (`0x02`). `0x01` On is read-only in this
tool: there is no wake path. The display form (`On`, `Off (soft)`) stays
`power_name()` for `info.power`.

## Entity — Power Result

| Field | Type | Notes |
| --- | --- | --- |
| `monitor` | `MonitorInfo` | resolved target |
| `requested` | `PowerMode` | off or standby |
| `previous` | `PowerMode \| None` | pre-read; null if no read; for a no-op, the pre-read |
| `observed` | `PowerMode \| None` | last successful read after the write; **no-op exception:** the pre-read, because no post-write read happens |
| `changed` | bool | true for success (verified or unverified); false for no-op, rejected and indeterminate |
| `verified` | bool | true when `observed` equals `requested`, including a no-op |
| `outcome` | `Outcome` | success, noop, rejected (standby only) or indeterminate |

A no-op (`previous` equals the target) sets `observed` to that same pre-read,
`verified:true` and `changed:false`. It is the only power result whose
`observed` is not a post-write read; the exception is stated in
`contracts/schemas.md` and `requirements/features/power.md`.

## Entity — Screen State

The TUI's whole view model. Immutable; `view.render` reads it, `tui` replaces it.

| Field | Type | Notes |
| --- | --- | --- |
| `phase` | enum | `LOADING`, `READY`, `BUSY`, `NO_MONITOR`, `PANEL_OFF`, `TOO_SMALL` |
| `page` | enum | `INPUT`, `INFO`, `SETTINGS`, `HELP`, `MENU` |
| `previous_page` | enum | the page `esc` returns to; never `MENU` |
| `info` | `InfoData \| None` | cached bundle for the info page |
| `monitor` | `MonitorInfo \| None` | null before the first successful detect |
| `active` | `InputSource \| None` | the input actually on screen |
| `selected` | int | 0..2, index into the three inputs |
| `busy_action` | str \| None | e.g. `switch tb`, `refresh`, `reconnect`, `power off` |
| `status` | str \| None | last outcome line |
| `status_kind` | enum | `ok`, `warn`, `error`, none |
| `status_at` | str \| None | `HH:MM:SS` of the last outcome |
| `auto_refresh` | bool | default true |
| `pending` | dict[int, int] | unsaved settings edits, keyed by VCP code |
| `confirm_power` | bool | the power-off confirm is open; no DDC call yet |
| `menu_row` | int | `0 .. len(MENU_PAGES) - 1`, index into `MENU_PAGES`; the menu page cursor, default 0 |

`info` is cleared when an Off result enters `PANEL_OFF` and when a reconnect
succeeds, so a cached `power: On` cannot survive a power-off or a reconnect.
While `r` reconnects, `phase` is `BUSY`, `busy_action` is `reconnect`, and the
loop remembers the phase the reconnect started from (`NO_MONITOR` or
`PANEL_OFF`) as the return phase, and restores it on failure.

`Page.MENU` is a page like the other four: it has its own body, its own cursor
and its own footer hint. `MENU_PAGES` is the fixed tuple
`(INPUT, INFO, SETTINGS, HELP)`; `MENU` is deliberately not in it, so the menu
never lists itself. `menu_row` is read only while `page is MENU`.

`m` on page P sets `page = MENU`, `previous_page = P` and
`menu_row = MENU_PAGES.index(P)`. `esc` and `m` on the menu page set
`page = previous_page` and leave `previous_page` alone; `enter` sets
`page = MENU_PAGES[menu_row]` and leaves `previous_page` at the origin. So
`previous_page` never holds `MENU`, and after `esc` or `m` the origin page has
`previous_page` equal to itself — one menu round trip consumes one back step.
The menu page starts no action, queues no `ops` call and triggers no fetch;
automatic refresh requires `page is INPUT`.

## Entity — Input Row (constant)

| Name | Label | VCP | Role text |
| --- | --- | --- | --- |
| `dp` | DisplayPort-1 | 0x0f | this desktop |
| `hdmi` | HDMI-1 | 0x11 | no host |
| `tb` | Thunderbolt 4 | 0x19 | the other PC |

Defined once in `types.INPUT_ROWS`; the renderer never hardcodes a label.

## Entity — Info Data

| Field | Type | Notes |
| --- | --- | --- |
| `panel` | `PanelInfo \| None` | EDID-derived: manufacturer, product, made, edid, size |
| `link` | `LinkInfo \| None` | sysfs-derived: status, dpms, preferred |
| `mccs` | str \| None | `2.1` from capabilities |
| `features` | int \| None | count of advertised VCP features (44 here) |
| `brightness` | `FeatureSample \| None` | VCP 0x10 |
| `contrast` | `FeatureSample \| None` | VCP 0x12 |
| `volume` | `FeatureSample \| None` | VCP 0x62 |
| `power` | `FeatureSample \| None` | VCP `0xd6` |

A `FeatureSample` carries `code`, `value` and `maximum` (None when the panel
reports a single value, as it does for `0xd6`). Every field is optional; the
renderer turns a missing field into `—`.

## Storage

| Item | Location | Content | Lifetime |
| --- | --- | --- | --- |
| Lock file | `$XDG_RUNTIME_DIR/monitorctl.lock`, else `~/.cache/monitorctl/lock` (dir 0700) | none (flock only) | process lifetime; tmpfs or the cache dir is user-owned |

There is **no** `/tmp` fallback: a predictable name in a world-writable
directory is a denial-of-service and symlink target (ADR-0006). No cache, no
config, no history; every invocation rediscovers the monitor (ADR-0002).
