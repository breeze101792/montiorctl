"""T-1001..T-1005: the typed vocabulary."""

from __future__ import annotations

import unittest

from monitorctl import types
from monitorctl.types import (
    MENU_PAGES,
    POWER_OFF,
    POWER_OFF_SOFT,
    POWER_ON,
    POWER_STANDBY,
    POWER_SUSPEND,
    VCP_POWER,
    AmbiguousMonitorError,
    DdcAccessError,
    DdcBusyError,
    DdcCommandError,
    DdcMissingError,
    DdcTimeoutError,
    DdcUnparseableError,
    DdcVersionError,
    InputSource,
    MonitorCtlError,
    MonitorNotFoundError,
    Outcome,
    Page,
    PowerMode,
    ScreenState,
    UsageError,
    parse_power_name,
    power_name,
)

EXCEPTIONS = (
    MonitorCtlError,
    UsageError,
    MonitorNotFoundError,
    AmbiguousMonitorError,
    DdcMissingError,
    DdcVersionError,
    DdcAccessError,
    DdcBusyError,
    DdcTimeoutError,
    DdcUnparseableError,
    DdcCommandError,
)


class InputSourceTest(unittest.TestCase):
    def test_names(self) -> None:
        expected = {
            0x0F: "dp",
            0x11: "hdmi",
            0x19: "tb",
            0x00: "unknown",
            0x12: "unknown",
            0xFF: "unknown",
        }
        for vcp, name in expected.items():
            self.assertEqual(InputSource(vcp).name, name)

    def test_every_byte_has_a_name(self) -> None:
        for vcp in range(256):
            self.assertTrue(InputSource(vcp).name)

    def test_aliases(self) -> None:
        table = {
            "dp": 0x0F,
            "displayport": 0x0F,
            "dp1": 0x0F,
            "DP": 0x0F,
            "DisplayPort": 0x0F,
            "hdmi": 0x11,
            "hdmi1": 0x11,
            "HDMI1": 0x11,
            "tb": 0x19,
            "thunderbolt": 0x19,
            "tb4": 0x19,
            "Thunderbolt": 0x19,
        }
        for text, vcp in table.items():
            source = types.parse_input_name(text)
            self.assertIsNotNone(source, text)
            self.assertEqual(source.vcp, vcp)

    def test_unknown_names(self) -> None:
        for text in ("display", "", "dp2", "tb5", "vga", "  "):
            self.assertIsNone(types.parse_input_name(text))

    def test_input_rows(self) -> None:
        self.assertEqual([row.name for row in types.INPUT_ROWS], ["dp", "hdmi", "tb"])
        self.assertEqual([row.vcp for row in types.INPUT_ROWS], [0x0F, 0x11, 0x19])


class PageTest(unittest.TestCase):
    """REQ-TUI-014/019: `menu` is a page, never a menu row."""

    def test_five_page_values(self) -> None:
        self.assertEqual(
            [page.value for page in Page],
            ["input", "info", "settings", "help", "menu"],
        )

    def test_menu_pages_are_the_four_destinations_in_order(self) -> None:
        self.assertEqual(
            MENU_PAGES, (Page.INPUT, Page.INFO, Page.SETTINGS, Page.HELP)
        )
        self.assertNotIn(Page.MENU, MENU_PAGES)

    def test_menu_row_defaults_to_zero(self) -> None:
        state = ScreenState()
        self.assertEqual(state.menu_row, 0)
        self.assertIs(state.page, Page.INPUT)
        self.assertIs(state.previous_page, Page.INPUT)


class PowerTypeTest(unittest.TestCase):
    """T-6001, REQ-PWR-001/002: the power vocabulary."""

    def test_power_constants(self) -> None:
        self.assertEqual(
            (
                VCP_POWER,
                POWER_ON,
                POWER_STANDBY,
                POWER_SUSPEND,
                POWER_OFF,
                POWER_OFF_SOFT,
            ),
            (0xD6, 0x01, 0x02, 0x03, 0x04, 0x05),
        )

    def test_power_mode_names(self) -> None:
        expected = {
            0x01: "on",
            0x02: "standby",
            0x03: "suspend",
            0x04: "off",
            0x05: "off_soft",
            0x00: "unknown",
            0x06: "unknown",
            0xFF: "unknown",
        }
        for vcp, name in expected.items():
            with self.subTest(vcp=vcp):
                self.assertEqual(PowerMode(vcp).name, name)

    def test_every_power_byte_has_a_name(self) -> None:
        for vcp in range(256):
            self.assertTrue(PowerMode(vcp).name)

    def test_only_off_and_standby_are_targets(self) -> None:
        self.assertEqual(parse_power_name("off"), PowerMode(POWER_OFF))
        self.assertEqual(parse_power_name("standby"), PowerMode(POWER_STANDBY))
        for text in ("OFF", "Standby", " standby "):
            with self.subTest(text=text):
                target = parse_power_name(text)
                self.assertIsNotNone(target)
                self.assertIn(target.vcp, (POWER_OFF, POWER_STANDBY))

    def test_every_other_power_name_is_not_a_target(self) -> None:
        for text in ("on", "wake", "suspend", "off_soft", "0x04", "", "  "):
            with self.subTest(text=text):
                self.assertIsNone(parse_power_name(text))

    def test_display_names(self) -> None:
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


class OutcomeTest(unittest.TestCase):
    def test_lowercase_serialisation(self) -> None:
        expected = {
            Outcome.SUCCESS: "success",
            Outcome.NOOP: "noop",
            Outcome.REJECTED: "rejected",
            Outcome.INDETERMINATE: "indeterminate",
            Outcome.ERROR: "error",
        }
        for outcome, text in expected.items():
            self.assertEqual(outcome.name.lower(), text)


class ExceptionTest(unittest.TestCase):
    def test_every_exception_has_a_message(self) -> None:
        for exception in EXCEPTIONS:
            self.assertTrue(str(exception()).strip(), exception.__name__)

    def test_raw_text_is_kept(self) -> None:
        self.assertEqual(DdcCommandError(raw="boom").raw, "boom")
        self.assertEqual(DdcUnparseableError(raw="odd").raw, "odd")

    def test_candidates_are_kept(self) -> None:
        error = AmbiguousMonitorError("two", candidates=())
        self.assertEqual(error.candidates, ())
        self.assertIn("two", str(error))


if __name__ == "__main__":
    unittest.main()
