# Risks

RISK-* are design risks that survive into v0.1; each names its detection and
its fallback.

| ID | Risk | Likelihood | Impact | Detection | Mitigation / fallback |
| --- | --- | --- | --- | --- | --- |
| RISK-0001 | The panel stops answering DDC/CI on the inactive input after hours, so `switch dp` cannot run from host A | Medium — verified for minutes only (F-03) | The daily loop needs the OSD | Exit 3 or 8 while host B owns the panel | OSD joystick; a later version can add a trigger on host B (Q1) |
| RISK-0002 | The bus number changes between `detect` and the write (suspend, driver reload), so the write reaches a different adapter | Low | A write to an unrelated DDC device. A stray `0xd6` Off write would power off an unrelated display. | Read-back mismatch → exit 10 | Writes are allow-listed to `0x60`, `0x10`, `0x12`, `0x62`, `0xd6`; no `on` value and no other feature (REQ-SWT-004, REQ-PWR-012) |
| RISK-0003 | `Auto Select` or `TBT Switch when PC Sleep` overrides the input right after a verified switch | Medium while those settings are on | The panel ends on the wrong input | A later `status` disagrees | Documented: disable both (deploy.md); exit 9 exists for it |
| RISK-0004 | `ddcutil` 4.x changes output text | Medium over a year | Exit 5 until updated | Version guard | One parsing module and one fixture file to update (ADR-0005) |
| RISK-0005 | A read races the input change and reports the old value, producing a false exit 9 | Low — two reads are required | A wrong "rejected" report | Exit 9 on a switch that visually worked | Re-run; `status` confirms; two reads with 1.5 s settles bound the window |
| RISK-0006 | The keyboard and mouse are routed to host B by the monitor's KVM, so host A has no input | Unknown (Q2) | The tool cannot be invoked from A | Observed during the first real switch | OSD; or move the input device to A |
| RISK-0007 | The panel is asleep when host A tries to switch, and does not answer DDC | Unknown (Q3) | Exit 8 with no automatic recovery | Documented exit 8 | Wake the panel with the active host, or the OSD |
| RISK-0008 | A panel that is already off cannot be distinguished from a missing or unplugged panel | High after every `off` | A re-run of `off` exits 3, 6, 7 or 8, which a script may read as a failure | Exit 3/6/7/8 after a known `off` | Documented: no write occurred; the panel is off; wake it with the power button. Do not retry in a loop. |
| RISK-0009 | An acknowledged Off write is unverified; the panel could stay on | Low | A script stops while the panel is still lit | No read-back; the user sees the panel | Accepted: silence is the expected answer, and the alternative is a retry loop that can never verify (ADR-0008) |
