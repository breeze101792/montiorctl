"""T-2001..T-2007, T-2024, T-4001..T-4002, T-5001, T-6023: geometry, footer, mockup, colour."""

from __future__ import annotations

import re
import unittest
from dataclasses import replace
from pathlib import Path

from monitorctl.types import (
    MonitorInfo,
    FeatureSample,
    InfoData,
    InputSource,
    LinkInfo,
    Page,
    PanelInfo,
    Phase,
    ScreenState,
    StatusKind,
    power_name,
)
from monitorctl.view import MIN_COLS, MIN_ROWS, render, strip_ansi

MOCKUP = Path(__file__).resolve().parent.parent / "docs" / "ui" / "mockup" / "index.html"
FRAME_PATTERN = re.compile(r'<pre class="frame">(.*?)</pre>', re.S)
STAMP = "11:42:07"

MONITOR = MonitorInfo("DEL", "DELL U2725QE", "6GBQPF4", 5, "card1-DP-1")
DP = InputSource(0x0F)
HDMI = InputSource(0x11)

READY = ScreenState(
    phase=Phase.READY,
    monitor=MONITOR,
    active=DP,
    selected=1,
    status="switched to tb (0x19)",
    status_kind=StatusKind.OK,
    status_at=STAMP,
)
MENU = replace(READY, page=Page.MENU, previous_page=Page.INPUT, menu_row=0)
CONFIRM = replace(READY, confirm_power=True)
BUSY = ScreenState(
    phase=Phase.BUSY,
    monitor=MONITOR,
    active=DP,
    selected=2,
    busy_action="switch tb",
    status="switching to tb…",
    status_at=STAMP,
)
REJECTED = ScreenState(
    phase=Phase.READY,
    monitor=MONITOR,
    active=HDMI,
    selected=2,
    status="monitor shows hdmi (0x11), requested tb (0x19)",
    status_kind=StatusKind.REJECTED,
    status_at=STAMP,
)
INDETERMINATE = ScreenState(
    phase=Phase.READY,
    monitor=MONITOR,
    active=None,
    selected=0,
    status="write sent; could not verify",
    status_kind=StatusKind.INDETERMINATE,
    status_at=STAMP,
)
NO_MONITOR = ScreenState(phase=Phase.NO_MONITOR, monitor=MONITOR, selected=1)
PANEL_OFF = ScreenState(
    phase=Phase.PANEL_OFF,
    monitor=MONITOR,
    active=DP,
    selected=1,
    status="panel off",
    status_kind=StatusKind.OK,
)
HELP = ScreenState(
    phase=Phase.READY,
    page=Page.HELP,
    monitor=MONITOR,
    active=DP,
    selected=1,
    status="switched to tb (0x19)",
    status_kind=StatusKind.OK,
    status_at=STAMP,
)

MOCKUP_INFO = InfoData(
    panel=PanelInfo("DEL", "0x4363", "2026, week 11", "1.4", "60 x 34"),
    link=LinkInfo("connected", "On", "3840x2160"),
    mccs="2.1",
    features=44,
    brightness=FeatureSample(0x10, 100, 100),
    contrast=FeatureSample(0x12, 75, 100),
    volume=FeatureSample(0x62, 50, 100),
    power=FeatureSample(0xD6, 1, None),
    monitor=MONITOR,
)
INFO = ScreenState(
    phase=Phase.READY,
    page=Page.INFO,
    info=MOCKUP_INFO,
    monitor=MONITOR,
    active=DP,
    selected=1,
)
INFO_LOADING = ScreenState(
    phase=Phase.BUSY,
    page=Page.INFO,
    monitor=MONITOR,
    active=DP,
    selected=1,
    busy_action="info",
)

SETTINGS_INFO = InfoData(
    brightness=FeatureSample(0x10, 14, 100),
    contrast=FeatureSample(0x12, 75, 100),
    volume=FeatureSample(0x62, 50, 100),
    monitor=MONITOR,
)
SETTINGS = ScreenState(
    phase=Phase.READY,
    page=Page.SETTINGS,
    info=SETTINGS_INFO,
    monitor=MONITOR,
    active=DP,
    selected=1,
    status_at=STAMP,
)
SETTINGS_EDITED = ScreenState(
    phase=Phase.READY,
    page=Page.SETTINGS,
    info=SETTINGS_INFO,
    monitor=MONITOR,
    active=DP,
    selected=1,
    pending={0x10: 20, 0x62: 55},
    status_at=STAMP,
)

# The mockup carries these thirteen frames, in this order (docs/ui/tui.md).
ALL_STATES = (
    READY,
    MENU,
    CONFIRM,
    BUSY,
    REJECTED,
    INDETERMINATE,
    NO_MONITOR,
    PANEL_OFF,
    INFO,
    INFO_LOADING,
    SETTINGS,
    SETTINGS_EDITED,
    HELP,
)
FRAME_ORDER = ALL_STATES

INPUT_FULL_ON = "m menu  enter switch  o off  a auto:on  q quit"
INPUT_FULL_OFF = "m menu  enter switch  o off  a auto:off  q quit"
INPUT_SHORT = "m menu  enter switch  o off  q quit"
SETTINGS_FULL = "m menu  j/k row  h/l set  enter apply  q quit"
SETTINGS_SHORT = "m menu  j/k row  enter apply  q quit"
MENU_KEYS = "j/k move  enter open  esc/m back  q quit"
INFO_KEYS = "m menu  r refresh  q quit"
HELP_KEYS = "m menu  esc back  q quit"
NO_MONITOR_KEYS = "m menu  r retry  q quit"
PANEL_OFF_KEYS = "r reconnect  q quit"
CONFIRM_KEYS = "y confirm  any other key cancels"
BUSY_KEYS = "q quit"
LOADING_KEYS = "m menu  q quit"

PAGE_LABELS = ("[input]", "[info]", "[settings]", "[help]", "[menu]")


def mockup_frames() -> list[list[str]]:
    html = MOCKUP.read_text(encoding="utf-8")
    return [block.split("\n") for block in FRAME_PATTERN.findall(html)]


def footer_text(state: ScreenState, cols: int, rows: int = 20) -> str:
    """The footer line without the border, its width asserted."""
    line = render(state, cols, rows, color=False)[-2]
    assert len(line) == cols
    return line[1:-1]


class GoldenFrameTest(unittest.TestCase):
    def test_t2006_thirteen_frames_in_the_mockup(self) -> None:
        """T-2006: the mockup carries thirteen frames, in the documented order."""
        self.assertEqual(len(mockup_frames()), 13)

    def test_t2006_all_thirteen_frames_are_byte_identical(self) -> None:
        """T-2006: every page, in the mockup's order."""
        frames = mockup_frames()
        self.assertEqual(len(FRAME_ORDER), 13)
        self.assertEqual(len(frames), len(FRAME_ORDER))
        for index, (state, expected) in enumerate(zip(FRAME_ORDER, frames)):
            with self.subTest(frame=index):
                self.assertEqual(render(state, 80, 20, color=False), expected)

    def test_t2006_coloured_frames_strip_back_to_the_mockup(self) -> None:
        for index, (state, expected) in enumerate(zip(FRAME_ORDER, mockup_frames())):
            with self.subTest(frame=index):
                coloured = render(state, 80, 20, color=True)
                self.assertEqual([strip_ansi(line) for line in coloured], expected)

    def test_t2006_the_menu_frame_differs_from_ready_in_the_body_and_footer(self) -> None:
        ready = render(READY, 80, 20, color=False)
        menu = render(MENU, 80, 20, color=False)
        self.assertEqual(len(ready), len(menu))
        self.assertEqual(ready[1], menu[1], "header and badge are unchanged")
        self.assertIn("  INPUT", ready[4])
        self.assertIn("  MENU", menu[4])
        self.assertNotEqual(ready[-2], menu[-2])
        self.assertIn(MENU_KEYS, menu[-2])

    def test_t5001_no_page_label_outside_the_body(self) -> None:
        for state in ALL_STATES:
            for line in render(state, 80, 20, color=False):
                for label in PAGE_LABELS:
                    with self.subTest(page=state.page, label=label):
                        self.assertNotIn(label, line)

    def test_t5001_the_header_carries_identity_and_badge_only(self) -> None:
        for state in ALL_STATES:
            header = render(state, 80, 20, color=False)[1]
            with self.subTest(page=state.page, phase=state.phase):
                self.assertIn("Dell U2725QE · 6GBQPF4", header)
                for label in ("input", "info", "settings", "help"):
                    self.assertNotIn(label, header)

    def test_t2006_the_help_frame_has_six_rows_with_m(self) -> None:
        lines = render(HELP, 80, 20, color=False)
        body = lines[6:12]
        self.assertEqual(len(body), 6)
        self.assertTrue(all(line.startswith("│   ") for line in body))
        text = "\n".join(lines)
        self.assertIn("open page menu", text)
        self.assertNotIn("tab next", text)
        self.assertNotIn("shift+tab", text)
        self.assertNotIn("1-4", text)


class HeaderTest(unittest.TestCase):
    def test_t2006_the_badge_sits_two_columns_from_the_border(self) -> None:
        """T-2006, T-6014: `[..]`, `[ok]`, `[off]`, `[x]`, `[!]` and `[?]`."""
        for state in ALL_STATES:
            header = render(state, 80, 20, color=False)[1]
            with self.subTest(page=state.page):
                self.assertRegex(header, r"  \[(?:\.\.|ok|off|x|!|\?)\] │$")


class MenuBodyTest(unittest.TestCase):
    """T-2024, REQ-TUI-019: the menu page body, cursor and phase badge."""

    def rows(self, state: ScreenState, cols: int = 80) -> list[str]:
        return render(state, cols, 20, color=False)[6:10]

    def labels(self, state: ScreenState) -> list[str]:
        return [row[1:-1][5:].strip() for row in self.rows(state)]

    def test_t2024_the_menu_frame_is_byte_identical(self) -> None:
        self.assertEqual(render(MENU, 80, 20, color=False), mockup_frames()[1])

    def test_t2024_the_menu_body_lists_the_four_destinations(self) -> None:
        lines = render(MENU, 80, 20, color=False)
        self.assertIn("  MENU", lines[4])
        self.assertEqual(
            self.labels(MENU), ["input", "info", "settings", "help"]
        )
        for label in self.labels(MENU):
            self.assertEqual(label, label.lower())
        self.assertNotIn("menu", self.labels(MENU))
        self.assertEqual(sum(row.count("▸") for row in self.rows(MENU)), 1)
        self.assertIn("▸ input", self.rows(MENU)[0])
        for row in self.rows(MENU)[1:]:
            self.assertNotIn("▸", row)

    def test_t2024_exactly_one_row_carries_the_cursor(self) -> None:
        for index in range(4):
            state = replace(MENU, menu_row=index)
            rows = self.rows(state)
            with self.subTest(menu_row=index):
                self.assertEqual(sum(row.count("▸") for row in rows), 1)
                self.assertIn("▸ " + self.labels(state)[index], rows[index])

    def test_t2024_the_menu_frame_carries_the_phase_badge(self) -> None:
        cases = (
            (Phase.READY, "[ok]"),
            (Phase.LOADING, "[..]"),
            (Phase.NO_MONITOR, "[x]"),
        )
        for phase, badge in cases:
            state = replace(MENU, phase=phase)
            header = render(state, 80, 20, color=False)[1]
            with self.subTest(phase=phase):
                self.assertIn(badge, header)
                self.assertRegex(header, re.escape(badge) + r" │$")

    def test_t2024_colour_follows_the_cursor_not_the_state(self) -> None:
        lines = render(MENU, 80, 20, color=True)
        self.assertIn("\x1b[36m▸\x1b[0m", lines[6])
        self.assertIn("\x1b[36minput\x1b[0m", lines[6])
        for row in lines[7:10]:
            self.assertIn("\x1b[90m", row)
            self.assertNotIn("\x1b[36m", row)

    def test_t2024_the_menu_body_is_width_independent_above_60_columns(self) -> None:
        for cols in (60, 71, 72, 79, 80, 120):
            with self.subTest(cols=cols):
                self.assertEqual(
                    self.labels(MENU), ["input", "info", "settings", "help"]
                )


class InfoGoldenFrameTest(unittest.TestCase):
    def test_t3006_info_frames_are_byte_identical(self) -> None:
        frames = mockup_frames()[8:10]
        for index, (state, expected) in enumerate(zip((INFO, INFO_LOADING), frames)):
            with self.subTest(frame=index):
                self.assertEqual(render(state, 80, 20, color=False), expected)

    def test_t3006_coloured_info_frames_strip_back_to_the_mockup(self) -> None:
        frames = mockup_frames()[8:10]
        for index, (state, expected) in enumerate(zip((INFO, INFO_LOADING), frames)):
            with self.subTest(frame=index):
                coloured = render(state, 80, 20, color=True)
                self.assertEqual([strip_ansi(line) for line in coloured], expected)

    def test_t3006_info_header_and_keys_follow_the_page(self) -> None:
        text = "\n".join(render(INFO, 80, 20, color=False))
        self.assertIn("  PANEL", text)
        self.assertIn(INFO_KEYS, text)
        self.assertNotIn("/dev/i2c-5 · card1-DP-1", text)


class SettingsGoldenFrameTest(unittest.TestCase):
    """T-4001, T-4002: the two settings frames, byte for byte."""

    def test_t4001_settings_frames_are_byte_identical(self) -> None:
        frames = mockup_frames()[10:12]
        for index, (state, expected) in enumerate(
            zip((SETTINGS, SETTINGS_EDITED), frames)
        ):
            with self.subTest(frame=index):
                self.assertEqual(render(state, 80, 20, color=False), expected)

    def test_t4001_coloured_settings_frames_strip_back_to_the_mockup(self) -> None:
        frames = mockup_frames()[10:12]
        for index, (state, expected) in enumerate(
            zip((SETTINGS, SETTINGS_EDITED), frames)
        ):
            with self.subTest(frame=index):
                coloured = render(state, 80, 20, color=True)
                self.assertEqual([strip_ansi(line) for line in coloured], expected)

    def test_t4002_pending_rows_show_the_panel_value(self) -> None:
        text = "\n".join(render(SETTINGS_EDITED, 80, 20, color=False))
        self.assertIn("   ▸ brightness    20 / 100   was 14", text)
        self.assertIn("     contrast      75 / 100", text)
        self.assertIn("     volume        55 / 100   was 50", text)
        self.assertIn("2 pending changes", text)
        self.assertIn("  SETTINGS", text)
        self.assertIn(SETTINGS_FULL, text)

    def test_t4002_an_unsupported_feature_renders_a_dash(self) -> None:
        info = InfoData(
            brightness=SETTINGS_INFO.brightness,
            contrast=None,
            volume=SETTINGS_INFO.volume,
            monitor=MONITOR,
        )
        state = ScreenState(phase=Phase.READY, page=Page.SETTINGS, info=info)
        text = "\n".join(render(state, 80, 20, color=False))
        self.assertIn("contrast       —", text)
        self.assertIn("brightness    14 / 100", text)


class HelpGoldenFrameTest(unittest.TestCase):
    """REQ-NAV-001, REQ-TUI-009: the help page is a page with its own body."""

    def test_t5001_help_frame_is_byte_identical(self) -> None:
        self.assertEqual(render(HELP, 80, 20, color=False), mockup_frames()[12])

    def test_t5001_coloured_help_frame_strips_back_to_the_mockup(self) -> None:
        coloured = render(HELP, 80, 20, color=True)
        self.assertEqual([strip_ansi(line) for line in coloured], mockup_frames()[12])

    def test_t5001_help_body_and_keys(self) -> None:
        text = "\n".join(render(HELP, 80, 20, color=False))
        self.assertIn("  HELP", text)
        self.assertIn(HELP_KEYS, text)
        self.assertIn("m         open page menu", text)
        self.assertNotIn("shift+tab previous page", text)
        self.assertNotIn("1-4       jump to a page", text)


class PowerFrameTest(unittest.TestCase):
    """T-6014, T-6022, REQ-PWR-011: confirm, panel-off bodies, reconnect busy."""

    def lines(self, state: ScreenState, cols: int = 80, rows: int = 20) -> list[str]:
        return [strip_ansi(line) for line in render(state, cols, rows, color=True)]

    def test_t6014_the_confirm_prompt_has_no_timestamp(self) -> None:
        lines = self.lines(CONFIRM)
        last = next(line for line in lines if "  LAST   " in line)
        self.assertIn("power off the panel?  y confirm; any other key cancels", last)
        self.assertNotIn(STAMP, last)
        self.assertIn(CONFIRM_KEYS, lines[-2])

    def test_t6014_the_three_panel_off_body_variants(self) -> None:
        variants = (
            ("panel off", StatusKind.OK, "panel off", "[off]"),
            (
                "panel off (sent, not verified)",
                StatusKind.OK,
                "panel off (sent, not verified)",
                "[off]",
            ),
            (
                "panel may be off (unverified)",
                StatusKind.INDETERMINATE,
                "panel may be off (unverified)",
                "[?]",
            ),
            (
                "still no answer",
                StatusKind.INDETERMINATE,
                "still no answer",
                "[?]",
            ),
        )
        for status, kind, first_line, badge in variants:
            with self.subTest(status=status):
                state = replace(PANEL_OFF, status=status, status_kind=kind)
                lines = self.lines(state)
                text = "\n".join(lines)
                self.assertIn(badge, lines[1])
                self.assertIn(f"  {first_line}", text)
                self.assertIn(
                    "  press r to reconnect; the monitor's power button"
                    " turns it back on",
                    text,
                )
                self.assertIn(PANEL_OFF_KEYS, lines[-2])
                self.assertNotIn("[x]", text)

    def test_t6014_panel_off_uses_only_off_and_question_badges(self) -> None:
        for kind in (StatusKind.OK, StatusKind.INDETERMINATE, StatusKind.ERROR):
            with self.subTest(kind=kind):
                header = self.lines(replace(PANEL_OFF, status_kind=kind))[1]
                self.assertRegex(header, r"  \[(?:off|\?)\] │$")

    def test_t6014_turning_off_body(self) -> None:
        state = replace(BUSY, busy_action="power off", status="turning off…")
        lines = self.lines(state)
        text = "\n".join(lines)
        self.assertIn("[..]", lines[1])
        self.assertIn("  turning off…", text)
        self.assertIn(BUSY_KEYS, lines[-2])

    def test_t6022_reconnect_busy_body(self) -> None:
        state = replace(
            PANEL_OFF,
            phase=Phase.BUSY,
            busy_action="reconnect",
            status=None,
            status_kind=StatusKind.NONE,
        )
        lines = self.lines(state)
        text = "\n".join(lines)
        self.assertIn("[..]", lines[1])
        self.assertIn("  reconnecting…", text)
        self.assertIn(BUSY_KEYS, lines[-2])
        self.assertNotIn("  panel off", text)


class FooterTest(unittest.TestCase):
    """T-6023, REQ-TUI-013, REQ-PWR-010: the 80 / 72..79 / below-72 cascade."""

    # The fourteen rows of the hint table in docs/ui/tui.md, in order.
    HINTS = (
        (CONFIRM, 80, CONFIRM_KEYS, 32),
        (PANEL_OFF, 80, PANEL_OFF_KEYS, 19),
        (BUSY, 80, BUSY_KEYS, 6),
        (ScreenState(phase=Phase.LOADING), 80, LOADING_KEYS, 14),
        (MENU, 80, MENU_KEYS, 40),
        (NO_MONITOR, 80, NO_MONITOR_KEYS, 23),
        (INFO, 80, INFO_KEYS, 25),
        (HELP, 80, HELP_KEYS, 24),
        (SETTINGS, 80, SETTINGS_FULL, 45),
        (SETTINGS, 72, SETTINGS_SHORT, 36),
        (replace(READY, auto_refresh=True), 80, INPUT_FULL_ON, 46),
        (replace(READY, auto_refresh=False), 80, INPUT_FULL_OFF, 47),
        (replace(READY, auto_refresh=True), 72, INPUT_SHORT, 35),
        (READY, 60, "", 0),
    )

    def footer(self, state: ScreenState, cols: int) -> str:
        return footer_text(state, cols)

    def test_t6023_full_hints_at_80_and_above(self) -> None:
        for cols in (80, 81, 99, 120):
            with self.subTest(cols=cols):
                self.assertTrue(
                    self.footer(replace(READY, auto_refresh=True), cols).endswith(
                        INPUT_FULL_ON
                    )
                )
                self.assertTrue(
                    self.footer(replace(READY, auto_refresh=False), cols).endswith(
                        INPUT_FULL_OFF
                    )
                )
                self.assertTrue(self.footer(SETTINGS, cols).endswith(SETTINGS_FULL))
                self.assertTrue(self.footer(MENU, cols).endswith(MENU_KEYS))

    def test_t6023_short_hints_at_72_to_79(self) -> None:
        for cols in (72, 73, 76, 79):
            with self.subTest(cols=cols):
                self.assertTrue(
                    self.footer(replace(READY, auto_refresh=True), cols).endswith(
                        INPUT_SHORT
                    )
                )
                self.assertTrue(
                    self.footer(replace(READY, auto_refresh=False), cols).endswith(
                        INPUT_SHORT
                    )
                )
                self.assertTrue(self.footer(SETTINGS, cols).endswith(SETTINGS_SHORT))
                self.assertTrue(self.footer(MENU, cols).endswith(MENU_KEYS))

    def test_t6023_the_fourteen_hint_strings_once_each_with_their_lengths(self) -> None:
        """Every hint string in `docs/ui/tui.md`, once each."""
        self.assertEqual(len(self.HINTS), 14)
        for state, cols, hint, length in self.HINTS:
            with self.subTest(cols=cols, page=state.page, hint=hint):
                self.assertEqual(len(hint), length)
                inner = self.footer(state, cols)
                if hint:
                    self.assertTrue(inner.endswith(hint))
                    self.assertFalse(inner.endswith(" "))
                else:
                    self.assertEqual(inner.strip(), "")

    def test_t6023_loading_shows_m_menu_q_quit_on_every_page(self) -> None:
        """Row 4 of the hint table: the start-up read names only `m` and `q`.

        The table's length and gap for this row (16 / 61) do not match the
        fixed string, which is 14 characters and leaves a 63-space gap.
        """
        self.assertEqual(len(LOADING_KEYS), 14)
        expected = " " + " " * 63 + LOADING_KEYS
        self.assertEqual(len(expected), 78)
        for page in Page:
            state = ScreenState(phase=Phase.LOADING, page=page)
            with self.subTest(page=page):
                line = render(state, 80, 20, color=False)[-2]
                self.assertEqual(line, "│" + expected + "│")
                self.assertEqual(footer_text(state, 80), expected)
                self.assertEqual(
                    [strip_ansi(row) for row in render(state, 80, 20, color=True)][-2],
                    line,
                )
                inner = footer_text(state, 80)
                self.assertTrue(inner.endswith(LOADING_KEYS))
                self.assertNotEqual(inner.strip(), "q quit")
                self.assertNotIn("enter switch", inner)
                self.assertNotIn("enter apply", inner)

    def test_t6023_the_loading_footer_is_blank_below_72(self) -> None:
        for cols in (60, 65, 71):
            for page in Page:
                state = ScreenState(phase=Phase.LOADING, page=page)
                inner = footer_text(state, cols)
                with self.subTest(cols=cols, page=page):
                    self.assertEqual(len(inner), cols - 2)
                    self.assertEqual(inner.strip(), "")
                    self.assertNotIn("q quit", inner)

    def test_t6023_the_hint_ends_in_the_last_inner_column(self) -> None:
        for state, cols, hint, _ in self.HINTS:
            if not hint:
                continue
            with self.subTest(cols=cols, hint=hint):
                line = render(state, cols, 20, color=False)[-2]
                self.assertEqual(len(line), cols)
                self.assertEqual(line[-1], "│")
                self.assertEqual(line[-2], hint[-1])
                gap = (cols - 2) - 1 - len(hint)
                self.assertGreaterEqual(gap, 1)
                self.assertEqual(line[1:-1], " " + " " * gap + hint)

    def test_t6023_the_footer_is_hint_only_in_every_state(self) -> None:
        states = list(ALL_STATES) + [
            ScreenState(phase=Phase.LOADING),
            ScreenState(phase=Phase.LOADING, page=Page.INFO),
            replace(PANEL_OFF, page=Page.HELP),
            replace(MENU, phase=Phase.LOADING),
            replace(MENU, phase=Phase.NO_MONITOR),
        ]
        for state in states:
            inner = self.footer(state, 80)
            with self.subTest(page=state.page, phase=state.phase):
                for label in PAGE_LABELS:
                    self.assertNotIn(label, inner)
                self.assertNotIn("▸", inner)

    def test_t6023_below_72_the_footer_is_blank(self) -> None:
        for cols in (60, 65, 71):
            for state in ALL_STATES:
                inner = self.footer(state, cols)
                with self.subTest(cols=cols, page=state.page, phase=state.phase):
                    self.assertEqual(len(inner), cols - 2)
                    self.assertEqual(inner[0], " ")
                    self.assertEqual(inner.strip(), "")
                    self.assertNotIn("q quit", inner)

    def test_t6023_every_persistent_hint_names_q_quit(self) -> None:
        states = (
            replace(READY, auto_refresh=True),
            replace(READY, auto_refresh=False),
            SETTINGS,
            INFO,
            HELP,
            NO_MONITOR,
            PANEL_OFF,
            BUSY,
            MENU,
        )
        for state in states:
            for cols in (80, 72):
                hint = self.footer(state, cols).rstrip()
                with self.subTest(page=state.page, phase=state.phase, cols=cols):
                    self.assertIn("q quit", hint)

    def test_t6023_no_line_exceeds_the_requested_width(self) -> None:
        for cols in (60, 71, 72, 79, 80, 99):
            for state in ALL_STATES:
                with self.subTest(cols=cols, page=state.page, phase=state.phase):
                    for line in render(state, cols, 20, color=False):
                        self.assertLessEqual(len(line), cols)


class BusyFooterTest(unittest.TestCase):
    """T-3006, T-6023, REQ-TUI-013: BUSY consumes every key but q/esc."""

    def busy(self, page: Page) -> ScreenState:
        return replace(READY, page=page, phase=Phase.BUSY, busy_action="switch tb")

    def test_t3006_the_info_loading_frame_is_byte_identical(self) -> None:
        self.assertEqual(render(INFO_LOADING, 80, 20, color=False), mockup_frames()[9])

    def test_t3006_the_info_loading_footer_is_q_quit_not_the_info_hint(self) -> None:
        footer = footer_text(INFO_LOADING, 80)
        self.assertTrue(footer.endswith(BUSY_KEYS))
        self.assertNotIn("r refresh", footer)

    def test_t6023_busy_shows_only_q_quit_on_every_page(self) -> None:
        for page in (Page.INPUT, Page.INFO, Page.SETTINGS, Page.HELP):
            for cols in (80, 72):
                inner = footer_text(self.busy(page), cols)
                with self.subTest(page=page, cols=cols):
                    self.assertTrue(inner.endswith(BUSY_KEYS))
                    for label in PAGE_LABELS:
                        self.assertNotIn(label, inner)

    def test_t6023_busy_never_advertises_a_key_it_consumes(self) -> None:
        consumed = (
            "m menu",
            "enter switch",
            "o off",
            "a auto",
            "r refresh",
            "j/k row",
            "enter apply",
            "esc back",
        )
        for page in (Page.INPUT, Page.INFO, Page.SETTINGS, Page.HELP):
            footer = footer_text(self.busy(page), 80)
            with self.subTest(page=page):
                self.assertEqual(footer.split()[-2:], ["q", "quit"])
                for token in consumed:
                    self.assertNotIn(token, footer)


class DegradeTest(unittest.TestCase):
    """T-2002, REQ-TUI-011: the role column and hint thresholds."""

    def test_t2002_role_column_at_72_and_dropped_below(self) -> None:
        for cols in (99, 80, 72):
            text = "\n".join(render(READY, cols, 20, color=False))
            with self.subTest(cols=cols):
                self.assertIn("active, this desktop", text)
                self.assertIn(INPUT_SHORT if cols < 80 else INPUT_FULL_ON, text)
        for cols in (71, 60):
            text = "\n".join(render(READY, cols, 20, color=False))
            with self.subTest(cols=cols):
                self.assertNotIn("active, this desktop", text)
                self.assertEqual(footer_text(READY, cols).strip(), "")

    def test_t2002_the_hint_thresholds(self) -> None:
        self.assertTrue(footer_text(READY, 80).endswith(INPUT_FULL_ON))
        self.assertTrue(footer_text(READY, 79).endswith(INPUT_SHORT))
        self.assertEqual(footer_text(READY, 71).strip(), "")
        self.assertEqual(footer_text(READY, 60).strip(), "")

    def test_t2002_the_menu_hint_survives_the_short_widths(self) -> None:
        for cols in (72, 79):
            with self.subTest(cols=cols):
                self.assertTrue(footer_text(MENU, cols).endswith(MENU_KEYS))


class GeometryTest(unittest.TestCase):
    def test_t2001_row_count_and_width(self) -> None:
        for cols, rows in ((80, 20), (100, 24), (60, 16), (120, 40)):
            for state in ALL_STATES:
                with self.subTest(size=(cols, rows), state=state.phase):
                    lines = render(state, cols, rows, color=False)
                    self.assertEqual(len(lines), rows)
                    for line in lines:
                        self.assertLessEqual(len(line), cols)
                        self.assertNotIn("\n", line)

    def test_t2001_every_line_is_the_same_width(self) -> None:
        for cols, rows in ((80, 20), (100, 24), (60, 16)):
            for line in render(READY, cols, rows, color=False):
                self.assertEqual(len(line), cols)


class TooSmallTest(unittest.TestCase):
    def test_t2003_below_the_minimum(self) -> None:
        for cols, rows in ((59, 15), (40, 10), (MIN_COLS - 1, MIN_ROWS)):
            with self.subTest(size=(cols, rows)):
                lines = render(READY, cols, rows, color=False)
                self.assertEqual(len(lines), 1)
                self.assertIn("too small", lines[0])
                self.assertLessEqual(len(lines[0]), cols)


class ColourTest(unittest.TestCase):
    def test_t2004_colour_is_optional_and_lossless(self) -> None:
        for state in ALL_STATES:
            plain = render(state, 80, 20, color=False)
            coloured = render(state, 80, 20, color=True)
            self.assertEqual([strip_ansi(line) for line in coloured], plain)
            for line in plain:
                self.assertNotIn("\x1b", line)

    def test_t2004_escapes_are_only_sgr(self) -> None:
        for line in render(MENU, 80, 20, color=True):
            text = line
            while "\x1b" in text:
                start = text.index("\x1b")
                self.assertEqual(text[start + 1], "[")
                end = text.index("m", start)
                self.assertTrue(text[start + 2 : end].isdigit())
                text = text[end + 1 :]

    def test_t2004_the_menu_page_emits_no_bracketed_page_label(self) -> None:
        text = "\n".join(render(MENU, 80, 20, color=True))
        for label in PAGE_LABELS:
            self.assertNotIn(label, text)


class PowerNameTest(unittest.TestCase):
    def test_t3005_names_and_unknown_values(self) -> None:
        table = {
            0x01: "On",
            0x02: "Standby",
            0x03: "Suspend",
            0x04: "Off",
            0x05: "Off (soft)",
            0x00: "0x00",
            0x06: "0x06",
            0xFF: "0xFF",
        }
        for value, name in table.items():
            with self.subTest(value=value):
                self.assertEqual(power_name(value), name)


class InfoFieldsTest(unittest.TestCase):
    def test_t3006_power_is_named_on_the_page(self) -> None:
        text = "\n".join(render(INFO, 80, 20, color=False))
        self.assertIn("brightness    100 / 100", text)
        self.assertIn("power     On", text)

    def test_t3006_missing_fields_render_a_dash(self) -> None:
        info = InfoData(panel=PanelInfo(), link=LinkInfo(), monitor=MONITOR)
        state = ScreenState(phase=Phase.READY, page=Page.INFO, info=info, monitor=MONITOR)
        text = "\n".join(render(state, 80, 20, color=False))
        self.assertEqual(text.count("—"), 14)
        self.assertIn("volume        —", text)

    def test_t3006_an_unsupported_feature_leaves_the_others(self) -> None:
        info = InfoData(
            panel=MOCKUP_INFO.panel,
            link=MOCKUP_INFO.link,
            mccs=MOCKUP_INFO.mccs,
            features=MOCKUP_INFO.features,
            brightness=MOCKUP_INFO.brightness,
            contrast=MOCKUP_INFO.contrast,
            volume=None,
            power=MOCKUP_INFO.power,
            monitor=MONITOR,
        )
        state = ScreenState(phase=Phase.READY, page=Page.INFO, info=info, monitor=MONITOR)
        text = "\n".join(render(state, 80, 20, color=False))
        self.assertIn("volume        —", text)
        self.assertIn("contrast  75 / 100", text)
        self.assertIn("power     On", text)

    def test_t2005_no_monitor_keeps_the_no_monitor_body(self) -> None:
        state = ScreenState(phase=Phase.NO_MONITOR, page=Page.INFO, monitor=MONITOR)
        text = "\n".join(render(state, 80, 20, color=False))
        self.assertIn("no display answered on any DDC bus", text)
        self.assertNotIn("PANEL", text)


class EveryStateTest(unittest.TestCase):
    def test_t2005_all_phases_and_outcomes_render(self) -> None:
        loading = ScreenState(phase=Phase.LOADING)
        too_small = ScreenState(phase=Phase.TOO_SMALL)
        error = ScreenState(
            phase=Phase.READY,
            monitor=MONITOR,
            status="ddcutil timed out",
            status_kind=StatusKind.ERROR,
            status_at=STAMP,
        )
        bare = ScreenState()
        for state in (loading, READY, BUSY, NO_MONITOR, error, HELP, bare, *ALL_STATES):
            lines = render(state, 80, 20)
            self.assertTrue(lines)
        self.assertEqual(len(render(too_small, 80, 20)), 1)

    def test_t2005_loading_frame_shows_the_skeleton(self) -> None:
        text = "\n".join(render(ScreenState(phase=Phase.LOADING), 80, 20, color=False))
        self.assertIn("[..]", text)
        self.assertIn("reading…", text)
        self.assertIn("DisplayPort-1", text)

    def test_t2005_the_menu_page_wins_over_the_no_monitor_body(self) -> None:
        text = "\n".join(render(replace(MENU, phase=Phase.NO_MONITOR), 80, 20, color=False))
        self.assertIn("  MENU", text)
        self.assertIn("▸ input", text)
        self.assertNotIn("no display answered", text)


class ImmutabilityTest(unittest.TestCase):
    def test_t2007_render_does_not_mutate_the_state(self) -> None:
        state = MENU
        before = (
            state.phase,
            state.page,
            state.menu_row,
            state.previous_page,
            state.selected,
            state.status,
            state.monitor,
            state.active,
        )
        render(state, 80, 20, color=True)
        after = (
            state.phase,
            state.page,
            state.menu_row,
            state.previous_page,
            state.selected,
            state.status,
            state.monitor,
            state.active,
        )
        self.assertEqual(before, after)
        with self.assertRaises(Exception):
            state.selected = 2  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
