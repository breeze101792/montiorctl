# UI docs

Two front ends, one design language: an interactive TUI page and a one-shot
CLI. Both are documented as rendered text, because that is what the user sees.

| Doc | ID | Contents |
| --- | --- | --- |
| `tui.md` | UI-TUI-001 | the interactive page: geometry, input rows, badges, sizing, colour, keys |
| `cli.md` | UI-CLI-001 | `--help` text, human messages, formatting, per-state rendering |
| `mockup/index.html` | — | reference rendering of every CLI state and thirteen TUI frames, in `tui.md` order with the menu page second; `pre.frame` blocks are the golden-test source |

The mockup is one self-contained HTML file with inline CSS. It is reference
material for the implementer, not source; no code links to it.

## Principles

| # | Principle |
| --- | --- |
| 1 | The TUI shows state and takes one action; the CLI prints one line and exits |
| 2 | The active input is always visible, and the cursor is always separate from it |
| 3 | Uncertainty is its own visual state — `[?]` — never dressed as success or failure |
| 4 | Busy never hides the list or the selection, and never accepts a second action |
| 5 | The CLI emits no escapes; only the TUI uses colour, and only on a TTY |
| 6 | Errors name the next action, not the failure alone |
| 7 | A destructive action that blanks the only display asks once before it writes |
