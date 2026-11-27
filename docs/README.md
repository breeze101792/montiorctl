# monitorctl — Design Docs

Entry point for the design of `monitorctl`: a single-shot CLI that moves the
Dell U2725QE video input between two hosts over DDC/CI.

Target machine: Arch Linux (wayland/sway), `ddcutil` 3.0.2, Nvidia RTX 4060 Ti on
DisplayPort. Monitor: Dell U2725QE, EDID serial `6GBQPF4`. Second host on
Thunderbolt 4.

Status: **Draft — ready for implementation. Four open questions remain in
`requirements/flows.md`; none blocks the MVP.**

## Reading order

1. `requirements/scope.md` — what v0.1 is and is not.
2. `requirements/requirements.md` — the numbered, testable requirements.
3. `requirements/flows.md` — workflows and failure paths.
4. `contracts/cli.md` and `contracts/schemas.md` — the script-facing contract.
5. `architecture/overview.md` and `architecture/risks.md`.
6. `testing/trace.md` — how every requirement is proven.

## Index

### Requirements

| Doc | ID | Status |
| --- | --- | --- |
| `requirements/requirements.md` | REQ-* | Draft |
| `requirements/scope.md` | — | Draft |
| `requirements/flows.md` | FLOW-* | Draft |
| `requirements/features/switch.md` | REQ-SWT, REQ-IDM, REQ-ERR | Draft |
| `requirements/features/query.md` | REQ-STA, REQ-DET | Draft |
| `requirements/features/tui.md` | REQ-TUI | Draft |
| `requirements/features/info.md` | REQ-INFO | Draft |
| `requirements/features/settings.md` | REQ-SET | Draft |
| `requirements/features/power.md` | REQ-PWR | Draft |

### Architecture

| Doc | ID | Status |
| --- | --- | --- |
| `architecture/overview.md` | ARCH-001 | Draft |
| `architecture/modules/types.md` | MOD-0001 | Draft |
| `architecture/modules/ddc.md` | MOD-0002 | Draft |
| `architecture/modules/ops.md` | MOD-0003 | Draft |
| `architecture/modules/sysfs.md` | MOD-0007 | Draft |
| `architecture/modules/cli.md` | MOD-0004 | Draft |
| `architecture/modules/view.md` | MOD-0005 | Draft |
| `architecture/modules/tui.md` | MOD-0006 | Draft |
| `architecture/data-model.md` | — | Draft |
| `architecture/risks.md` | RISK-* | Draft |
| `architecture/decisions/ADR-0001-wrap-ddcutil.md` | ADR-0001 | Accepted |
| `architecture/decisions/ADR-0002-select-by-serial.md` | ADR-0002 | Accepted |
| `architecture/decisions/ADR-0003-cli-only.md` | ADR-0003 | Accepted |
| `architecture/decisions/ADR-0004-verify-by-readback.md` | ADR-0004 | Accepted |
| `architecture/decisions/ADR-0005-parse-terse-only.md` | ADR-0005 | Accepted |
| `architecture/decisions/ADR-0006-lock-scope.md` | ADR-0006 | Accepted |
| `architecture/decisions/ADR-0007-tui-frontend.md` | ADR-0007 | Accepted |
| `architecture/decisions/ADR-0008-power-off-verification.md` | ADR-0008 | Accepted |

### Contracts

| Doc | ID | Status |
| --- | --- | --- |
| `contracts/cli.md` | IF-0001 | Draft |
| `contracts/schemas.md` | IF-0002 | Draft |
| `contracts/protocols.md` | IF-0003 | Draft |
| `contracts/api.md` | — | Not applicable — no network API |
| `contracts/registers.md` | — | Not applicable — no register map |

### Testing

| Doc | ID | Status |
| --- | --- | --- |
| `testing/TEST_PLAN.md` | T-PLAN-001 | Draft |
| `testing/cases.md` | T-* | Draft |
| `testing/trace.md` | — | Draft |

### Operations

| Doc | ID | Status |
| --- | --- | --- |
| `operations/build.md` | OPS-BUILD-001 | Draft |
| `operations/deploy.md` | OPS-DEPLOY-001 | Draft |
| `operations/repos.md` | OPS-REPOS-001 | Draft |
| `operations/calibration.md` | — | Not applicable — no NVM |

### UI, research

| Doc | ID | Status |
| --- | --- | --- |
| `ui/README.md` | — | Draft |
| `ui/cli.md` | UI-CLI-001 | Draft |
| `ui/tui.md` | UI-TUI-001 | Draft |
| `ui/mockup/index.html` | — | Draft |
| `research/panel-facts.md` | RES-0001 | Draft |

## Settled decisions

| Decision | Where |
| --- | --- |
| Wrap `ddcutil` 3.0.2; do not reimplement DDC/CI | ADR-0001 |
| Identify the monitor by EDID serial; never persist a bus number | ADR-0002 |
| TUI and CLI over one core; no daemon or listener | ADR-0003, ADR-0007 |
| One write per invocation, confirmed by two read-backs; indeterminate ≠ failed | ADR-0004 |
| An acknowledged Off write is believed on silence; Standby is verified by read-back | ADR-0008 |
| Parse only terse/brief output, `LC_ALL=C`, residual error class over guessing | ADR-0005 |
| Per-user lock in the runtime dir, `O_NOFOLLOW`, no `/tmp` fallback | ADR-0006 |

## Open questions

| # | Question | Blocks |
| --- | --- | --- |
| Q1 | How is a switch triggered while sitting at the Thunderbolt host? | A later trigger feature, not the MVP |
| Q2 | Does the monitor's KVM move the USB keyboard/mouse with the input? | Usability of the daily loop (RISK-0006) |
| Q3 | Does DDC/CI answer in DPMS sleep, standby, or soft-off? | Exit-8 behaviour (RISK-0007); the standby verification rule (ADR-0008) |
| Q4 | Is `hdmi` kept in the v0.1 name map although no host uses it? | Name map only |
