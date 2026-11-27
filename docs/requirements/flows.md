# Flows

## FLOW-01 — Switch to the other PC (sitting at host A)

- **Trigger:** keybind or shell on host A: `monitorctl switch tb`.
- **Steps:** version guard → resolve by serial → pre-read → one write →
  settle 1.5 s → verify read → settle 1.5 s → second verify read if needed.
- **Happy path:** exit 0, `switched to tb (0x19)`, panel changes in about 1 s.
- **Branches:** already on tb → `already on tb (0x19)`, exit 0, no write; bad
  name → exit 2, no device access.
- **Failure:** second read shows another known input → exit 9. No usable
  read after the write → exit 10. Nothing readable before the write → exit 8.
- **Note:** host B being off is not a failure. The panel switches and shows no
  signal; if the OSD's `TBT Switch when PC Sleep` then moves it back, the tool
  reports exit 9 rather than lying.

## FLOW-02 — Switch back (panel shows host B)

- **Trigger:** unresolved — see Q1. The command must run on host A somehow
  (terminal, keybind, SSH, or a later network trigger).
- **Happy path:** identical to FLOW-01 with `dp` (0x0f). Verified from host A
  while host B owned the panel.
- **Branch:** the monitor's KVM may route the keyboard and mouse to host B, so
  host A may have no input device. Hardware routing, not a tool failure; the
  fallback is the OSD.
- **Risk:** the design proves DDC on the inactive input for minutes, not hours.
  If it expires, exit 8/3 and the OSD is the only path (RISK-0001).
- **Recovery:** exit 7 or 8 → wait, retry. Exit 10 → re-run the same command;
  idempotence makes that safe (REQ-IDM-003). This is switch guidance only; after
  an Off exit 10, do not re-run (ADR-0008).

## FLOW-03 — Status from a script

- **Trigger:** `monitorctl status --json` in a status bar or a pre-switch guard.
- **Happy path:** exit 0, one JSON object, `observed.name` is `dp`, `hdmi`,
  `tb`, or `unknown`.
- **Cost:** version guard + `detect` + one read = 2–3 s typical, up to about
  8 s when the bus is contended. Not suitable for polling faster than every few
  seconds.
- **Lock:** `status` takes the lock like every command, so a concurrent switch
  makes it wait, then exit 7 if the wait exceeds `--lock-timeout`.
- **Branches:** unmapped value → exit 0, `name:"unknown"`; scripts must not
  treat that as failure.
- **Failure:** exit 3 absent, exit 8 unreadable; JSON is still emitted.

## FLOW-04 — First run on a fresh host

- **Happy:** `monitorctl detect` lists one display, exit 0.
- **No `ddcutil`:** exit 5, install hint.
- **Wrong `ddcutil` major:** exit 5, version shown.
- **No permission on `/dev/i2c-*`:** exit 6, remedy: add the user to `i2c`,
  check the packaged udev rule, re-login, run `ddcutil environment`.
- **`i2c-dev` not loaded:** no displays found, exit 3; remedy names
  `modprobe i2c-dev`.

## FLOW-05 — Monitor asleep, off, or on the other host

- **Observed:** the panel answered DDC/CI while displaying the other host,
  minutes after the switch (F-03). Sleep and standby behaviour is **unverified**
  (Q3, F-09).
- **If it answers:** normal switch, exit 0.
- **If it does not:** read attempts are bounded → exit 8 with "wake the monitor
  and retry". A panel asleep on the other host cannot be woken over DDC by this
  tool. The exit-3 and exit-8 messages say so explicitly, because "check the
  cable" is the wrong advice in that case.
- **After `off`:** silence is the expected result, not an error. A `switch` or
  `status` then exits 3, 6, 7 or 8; the OSD power button is the wake path.

## FLOW-06 — Two rapid invocations

- **Trigger:** double keypress, or a keybind plus a script.
- **Happy:** the first takes the lock and switches; the second waits, then finds
  the target active → `already on tb (0x19)`, exit 0.
- **Opposite targets queued:** the last requested input wins; each invocation
  reports its own `previous` and `changed`.
- **Lock timeout:** the second exits 7 and makes no DDC call.

## FLOW-07 — Two monitors attached

- **Trigger:** a second DDC display appears.
- **Happy:** serial plus model picks one; the other is untouched.
- **Ambiguous:** two displays report the same identity → exit 4, zero writes,
  both identities named on stderr, candidates in JSON.
- **Wrong model, right serial:** not a match.

## FLOW-08 — Interactive session (TUI)

- **Trigger:** `monitorctl` from a terminal, or a keybind that opens a terminal.
- **Steps:** alternate screen → read the input → show the list with the active
  row marked → `j`/`k` to select → `Enter` to switch, or `o` then `y` to power
  off.
- **Pages:** four destinations — input, info, settings, help — plus a menu page.
  `m` opens the menu page from any destination page; `j`/`k` or the up/down
  arrows move the cursor, `enter` opens the destination under the cursor, and
  `esc` or `m` returns to the page the menu was opened from. `tab`, `shift+tab`
  and `1`..`4` do nothing. Neither the header nor the footer carries a page
  label; the menu page is the only place the four names are listed. Opening it
  starts no action and pauses auto refresh, and the frame is the menu page's own
  body with the phase badge.
- **Happy path:** the status line shows `switched to dp (0x0f)`; the list marks
  the new input; auto refresh resumes.
- **Power-off:** `o` opens a confirm on the status line; `y` writes Off. Success,
  a no-op, or an indeterminate with no observed value enters `PANEL_OFF`; an indeterminate
  whose read showed a live panel stays `READY`. Auto refresh stops; `r`
  reconnects after the panel is powered back on, showing `reconnecting…` while
  the reconnect runs.
- **Busy:** the badge shows `[..]` and the action name; other actions are
  ignored; `q` sets quit-when-idle.
- **Failure:** rejected and indeterminate have their own status lines; a
  no-monitor state replaces the list with the remedy and stops auto refresh.
- **Quit:** `q` restores the terminal from every page, the menu page included;
  `esc` returns from the menu to the origin page, goes back from info, settings
  and help, and quits from input; `Ctrl-C` exits immediately. No operation is
  left half-sent: an in-flight switch always completes.
- **Note:** the TUI shares `ops` with the CLI, so every rule above (lock,
  deadline, one write, outcomes) applies unchanged.

## FLOW-09 — Power off at the end of the day

- **Trigger:** `monitorctl off` from a keybind or timer, or `o` then `y` in the
  TUI.
- **Steps:** version guard → resolve → pre-read `0xd6` → one write of `0x04` →
  settle 1.5 s → one read-back.
- **Happy path:** the panel turns off. If the read-back returned `0x04`, exit 0
  with `power.verified:true`; if the panel went silent, exit 0 with
  `power.verified:false` and `powered off (0x04); sent, not verified`.
- **Branches:** already `0x04` → `already off (0x04)`, exit 0, no write.
  `--standby` writes `0x02` and is verified by up to two reads.
- **Failure:** a readable non-target reply after an acknowledged write is
  indeterminate (10) and names the observed mode; `off` never exits 9. Genuine
  silence after an acknowledged Off write is success unverified. A timeout on the
  write with no target read, standby silence, or any Off read failure that is not
  silence is exit 10. A refused write or an unsupported feature is exit 8.
- **Re-run:** a second `off` may exit 3, 6, 7 or 8 because the panel is already
  off. It writes nothing. That is not evidence the first `off` failed. After an
  Off exit 10, do not re-run: the first run's single read is the whole evidence;
  use the monitor's power button.
- **Wake:** turn the panel back on with its power button. There is no DDC wake.

## Open questions

| # | Question | Owner |
| --- | --- | --- |
| Q1 | How is a switch triggered while sitting at host B? Options: `ddcutil` installed on B, SSH from B to A, a network trigger on A, or the OSD. | User |
| Q2 | Does the monitor's KVM move the USB keyboard/mouse with the input? | User (hardware test) |
| Q3 | Does DDC/CI answer in DPMS sleep, standby, or soft-off? | User (hardware test) |
| Q4 | Is `hdmi` kept in the name map although unused? | User |
