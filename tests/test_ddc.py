"""T-1010..T-1016, T-4012: argv, parsing, identity, and the error map."""

from __future__ import annotations

import unittest
from unittest import mock

from monitorctl.ddc import (
    DEFAULT_MFG,
    DEFAULT_MODEL,
    DEFAULT_SERIAL,
    DdcUtil,
    default_runner,
)
from monitorctl.types import (
    POWER_OFF,
    POWER_STANDBY,
    DdcAccessError,
    DdcBusyError,
    DdcCommandError,
    DdcMissingError,
    DdcTimeoutError,
    DdcUnparseableError,
    DdcVersionError,
    InputSource,
    MonitorInfo,
    MonitorNotFoundError,
    AmbiguousMonitorError,
    PowerMode,
)
from tests.fixtures import (
    ACCESS_ERROR,
    CAPABILITIES,
    CAPABILITY_FEATURE_COUNT,
    DETECT_DUPLICATE,
    DETECT_EMPTY,
    DETECT_JUNK,
    DETECT_NOT_FOUND,
    DETECT_ONE,
    DETECT_SECOND,
    DETECT_WRONG_MODEL,
    FLOCK_ERROR,
    VCP_BRIGHTNESS,
    VCP_CONTRAST,
    VCP_DUPLICATED_DP,
    VCP_DUPLICATED_TB,
    VCP_DP,
    VCP_ERR,
    VCP_FEATURE_ERR,
    VCP_HDMI,
    VCP_POWER,
    VCP_POWER_ERR,
    VCP_POWER_OFF,
    VCP_POWER_OFF_SOFT,
    VCP_POWER_STANDBY,
    VCP_POWER_SUSPEND,
    VCP_POWER_UNKNOWN,
    VCP_TB,
    VCP_UNKNOWN,
    VCP_VOLUME,
    VERSION_4X,
    VERSION_UNPARSEABLE,
    FakeRunner,
    result,
)

MONITOR = MonitorInfo(DEFAULT_MFG, DEFAULT_MODEL, DEFAULT_SERIAL, 5, "card1-DP-1")


class ArgvTest(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = FakeRunner()
        self.ddc = DdcUtil(self.runner)

    def test_version_argv(self) -> None:
        self.ddc.version()
        self.assertEqual(
            self.runner.record[0][0], ("ddcutil", "--noconfig", "--version")
        )

    def test_detect_argv(self) -> None:
        self.ddc.detect()
        self.assertEqual(
            self.runner.record[0][0], ("ddcutil", "--brief", "--noconfig", "detect")
        )

    def test_get_input_argv(self) -> None:
        self.ddc.get_input(MONITOR)
        self.assertEqual(
            self.runner.record[0][0],
            ("ddcutil", "--noconfig", "--bus", "5", "--terse", "getvcp", "60"),
        )

    def test_set_input_argv(self) -> None:
        self.ddc.set_input(MONITOR, InputSource(0x19))
        self.assertEqual(
            self.runner.record[0][0],
            (
                "ddcutil",
                "--noconfig",
                "--bus",
                "5",
                "--noverify",
                "setvcp",
                "60",
                "0x19",
            ),
        )

    def test_every_argv_has_noconfig_and_feature_60_only(self) -> None:
        self.ddc.version()
        self.ddc.detect()
        self.ddc.get_input(MONITOR)
        self.ddc.set_input(MONITOR, InputSource(0x0F))
        for argv, _ in self.runner.record:
            self.assertIn("--noconfig", argv)
        for argv in self.runner.calls("setvcp"):
            self.assertEqual(argv[argv.index("setvcp") + 1], "60")


class TerseParseTest(unittest.TestCase):
    CASES = (
        (VCP_TB, 0x19),
        (VCP_DP, 0x0F),
        (VCP_HDMI, 0x11),
        (VCP_DUPLICATED_DP, 0x0F),
        (VCP_DUPLICATED_TB, 0x19),
        (VCP_UNKNOWN, 0x12),
    )

    def test_low_byte_rule(self) -> None:
        for output, expected in self.CASES:
            runner = FakeRunner()
            runner.script("getvcp", result(stdout=output))
            source = DdcUtil(runner).get_input(MONITOR)
            self.assertEqual(source.vcp, expected, output)

    def test_rejects_unparseable(self) -> None:
        for output in (VCP_ERR, "VCP 60 SNC x1\n", "", "garbage\n"):
            runner = FakeRunner()
            runner.script("getvcp", result(stdout=output))
            with self.assertRaises(DdcUnparseableError):
                DdcUtil(runner).get_input(MONITOR)


class DetectTest(unittest.TestCase):
    def test_two_blocks_and_a_junk_block(self) -> None:
        runner = FakeRunner(detect=DETECT_ONE + "\n" + DETECT_SECOND + "\n" + DETECT_JUNK)
        monitors = DdcUtil(runner).detect()
        self.assertEqual(len(monitors), 2)
        self.assertEqual(monitors[0], MonitorInfo("DEL", "DELL U2725QE", "6GBQPF4", 5, "card1-DP-1"))
        self.assertEqual(monitors[1], MonitorInfo("DEL", "DELL P2419H", "8H2XK33", 9, "card1-HDMI-A-1"))

    def test_empty_output(self) -> None:
        runner = FakeRunner(detect=DETECT_EMPTY)
        with self.assertRaises(MonitorNotFoundError):
            DdcUtil(runner).detect()

    def test_only_junk_blocks(self) -> None:
        runner = FakeRunner(detect=DETECT_JUNK)
        with self.assertRaises(MonitorNotFoundError):
            DdcUtil(runner).detect()


class ResolveTest(unittest.TestCase):
    def test_one_match(self) -> None:
        ddc = DdcUtil(FakeRunner())
        self.assertEqual(ddc.resolve().serial, DEFAULT_SERIAL)

    def test_no_match(self) -> None:
        ddc = DdcUtil(FakeRunner(detect=DETECT_SECOND))
        with self.assertRaises(MonitorNotFoundError):
            ddc.resolve()

    def test_no_blocks(self) -> None:
        ddc = DdcUtil(FakeRunner(detect=DETECT_EMPTY))
        with self.assertRaises(MonitorNotFoundError):
            ddc.resolve()

    def test_ambiguous(self) -> None:
        ddc = DdcUtil(FakeRunner(detect=DETECT_DUPLICATE))
        with self.assertRaises(AmbiguousMonitorError) as caught:
            ddc.resolve()
        self.assertEqual(len(caught.exception.candidates), 2)

    def test_serial_override(self) -> None:
        second = DETECT_ONE.replace("6GBQPF4", "OTHER1").replace("/dev/i2c-5", "/dev/i2c-6")
        ddc = DdcUtil(FakeRunner(detect=DETECT_ONE + "\n" + second))
        monitor = ddc.resolve("OTHER1")
        self.assertEqual(monitor.serial, "OTHER1")

    def test_override_does_not_change_the_model(self) -> None:
        ddc = DdcUtil(FakeRunner(detect=DETECT_SECOND))
        with self.assertRaises(MonitorNotFoundError):
            ddc.resolve("8H2XK33")

    def test_wrong_model_with_right_serial(self) -> None:
        ddc = DdcUtil(FakeRunner(detect=DETECT_WRONG_MODEL))
        with self.assertRaises(MonitorNotFoundError):
            ddc.resolve("6GBQPF4")


class ErrorMapTest(unittest.TestCase):
    def test_missing_binary(self) -> None:
        runner = FakeRunner()
        runner.raises = True
        with self.assertRaises(DdcMissingError):
            DdcUtil(runner).version()

    def test_version_guard(self) -> None:
        ddc = DdcUtil(FakeRunner(version=VERSION_4X))
        with self.assertRaises(DdcVersionError):
            ddc.version()

    def test_version_unparseable(self) -> None:
        ddc = DdcUtil(FakeRunner(version=VERSION_UNPARSEABLE))
        with self.assertRaises(DdcUnparseableError):
            ddc.version()

    def test_version_text(self) -> None:
        self.assertEqual(DdcUtil(FakeRunner()).version(), "3.0.2")

    def test_flock_is_busy(self) -> None:
        runner = FakeRunner()
        runner.script("getvcp", result(rc=1, stdout=DETECT_NOT_FOUND, stderr=FLOCK_ERROR))
        with self.assertRaises(DdcBusyError):
            DdcUtil(runner).get_input(MONITOR)

    def test_permission_is_access(self) -> None:
        runner = FakeRunner()
        runner.script("getvcp", result(rc=1, stderr=ACCESS_ERROR))
        with self.assertRaises(DdcAccessError):
            DdcUtil(runner).get_input(MONITOR)

    def test_no_displays_is_not_found(self) -> None:
        runner = FakeRunner()
        runner.script("getvcp", result(stdout=DETECT_EMPTY))
        with self.assertRaises(MonitorNotFoundError):
            DdcUtil(runner).get_input(MONITOR)

    def test_timeout(self) -> None:
        runner = FakeRunner()
        runner.script("getvcp", result(rc=-1, timed_out=True))
        with self.assertRaises(DdcTimeoutError):
            DdcUtil(runner).get_input(MONITOR)

    def test_command_error_keeps_raw_text(self) -> None:
        runner = FakeRunner()
        runner.script("setvcp", result(rc=1, stderr="Unsupported operation\n"))
        with self.assertRaises(DdcCommandError) as caught:
            DdcUtil(runner).set_input(MONITOR, InputSource(0x19))
        self.assertIn("Unsupported operation", caught.exception.raw)


class SubprocessIsolationTest(unittest.TestCase):
    def test_only_ddc_uses_subprocess(self) -> None:
        with mock.patch("subprocess.run", side_effect=FileNotFoundError("ddcutil")):
            with self.assertRaises(DdcMissingError):
                default_runner(("ddcutil", "--version"), 1.0)
            runner = FakeRunner()
            DdcUtil(runner).detect()
            self.assertEqual(len(runner.record), 1)


class TimeoutPassThroughTest(unittest.TestCase):
    def test_every_method_honours_the_timeout(self) -> None:
        runner = FakeRunner()
        ddc = DdcUtil(runner)
        ddc.version(timeout_s=0.7)
        ddc.detect(timeout_s=0.7)
        ddc.get_input(MONITOR, timeout_s=0.7)
        ddc.set_input(MONITOR, InputSource(0x19), timeout_s=0.7)
        ddc.get_feature(MONITOR, 0x10, timeout_s=0.7)
        ddc.capabilities(MONITOR, timeout_s=0.7)
        self.assertEqual(runner.timeouts(), [0.7] * 6)


class SetFeatureArgvTest(unittest.TestCase):
    """T-4012: the write shape and the settings allow-list."""

    def setUp(self) -> None:
        self.runner = FakeRunner()
        self.ddc = DdcUtil(self.runner)

    def test_set_feature_argv(self) -> None:
        self.ddc.set_feature(MONITOR, 0x10, 40)
        self.assertEqual(
            self.runner.record[0][0],
            ("ddcutil", "--noconfig", "--bus", "5", "--noverify", "setvcp", "10", "40"),
        )

    def test_every_settings_code_has_an_argv(self) -> None:
        for code in (0x10, 0x12, 0x62):
            self.ddc.set_feature(MONITOR, code, 5)
        features = [
            argv[argv.index("setvcp") + 1] for argv in self.runner.calls("setvcp")
        ]
        self.assertEqual(features, ["10", "12", "62"])

    def test_a_code_outside_the_allow_list_is_a_programming_error(self) -> None:
        for code in (0x00, 0x60, 0xD6, 0xFF):
            with self.subTest(code=code):
                with self.assertRaises(ValueError):
                    self.ddc.set_feature(MONITOR, code, 1)
        self.assertEqual(self.runner.record, [])

    def test_the_timeout_is_passed_through(self) -> None:
        self.ddc.set_feature(MONITOR, 0x12, 80, timeout_s=0.7)
        self.assertEqual(self.runner.timeouts(), [0.7])


class FeatureArgvTest(unittest.TestCase):
    def setUp(self) -> None:
        self.runner = FakeRunner()
        self.ddc = DdcUtil(self.runner)

    def test_get_feature_argv(self) -> None:
        self.ddc.get_feature(MONITOR, 0xD6)
        self.assertEqual(
            self.runner.record[0][0],
            ("ddcutil", "--noconfig", "--bus", "5", "--terse", "getvcp", "d6"),
        )

    def test_capabilities_argv_is_plain(self) -> None:
        self.ddc.capabilities(MONITOR)
        self.assertEqual(
            self.runner.record[0][0],
            ("ddcutil", "--noconfig", "--bus", "5", "capabilities"),
        )

    def test_new_calls_keep_the_invariants(self) -> None:
        self.ddc.get_feature(MONITOR, 0x10)
        self.ddc.capabilities(MONITOR)
        for argv, _ in self.runner.record:
            self.assertIn("--noconfig", argv)
            self.assertNotIn("setvcp", argv)
        self.assertEqual(self.runner.calls("setvcp"), [])


class FeatureParseTest(unittest.TestCase):
    def feature(self, output: str, code: int):
        runner = FakeRunner()
        runner.script("getvcp", result(stdout=output))
        return DdcUtil(runner).get_feature(MONITOR, code)

    def test_continuous_values_are_decimal(self) -> None:
        brightness = self.feature(VCP_BRIGHTNESS, 0x10)
        contrast = self.feature(VCP_CONTRAST, 0x12)
        volume = self.feature(VCP_VOLUME, 0x62)
        self.assertEqual((brightness.value, brightness.maximum), (14, 100))
        self.assertEqual((contrast.value, contrast.maximum), (75, 100))
        self.assertEqual((volume.value, volume.maximum), (50, 100))
        self.assertEqual(brightness.code, 0x10)

    def test_simple_values_have_no_maximum(self) -> None:
        power = self.feature(VCP_POWER, 0xD6)
        self.assertEqual((power.code, power.value, power.maximum), (0xD6, 1, None))

    def test_err_is_none(self) -> None:
        self.assertIsNone(self.feature(VCP_FEATURE_ERR, 0x62))

    def test_unparseable_raises(self) -> None:
        for output in ("nonsense\n", "VCP 10 C\n", "VCP 10 C xx 100\n", ""):
            with self.subTest(output=output):
                with self.assertRaises(DdcUnparseableError):
                    self.feature(output, 0x10)

    def test_a_reply_for_another_feature_raises(self) -> None:
        with self.assertRaises(DdcUnparseableError):
            self.feature(VCP_BRIGHTNESS, 0x12)


class PowerArgvTest(unittest.TestCase):
    """T-6002, REQ-PWR-001/002: the power read and the two allowed writes."""

    def setUp(self) -> None:
        self.runner = FakeRunner()
        self.ddc = DdcUtil(self.runner)

    def set_argv(self) -> list[tuple[str, ...]]:
        return self.runner.calls("setvcp")

    def test_get_power_argv(self) -> None:
        self.ddc.get_power(MONITOR)
        self.assertEqual(
            self.runner.record[0][0],
            ("ddcutil", "--noconfig", "--bus", "5", "--terse", "getvcp", "d6"),
        )

    def test_off_write_argv_is_hex(self) -> None:
        self.ddc.set_power(MONITOR, PowerMode(POWER_OFF))
        self.assertEqual(
            self.set_argv(),
            [
                (
                    "ddcutil",
                    "--noconfig",
                    "--bus",
                    "5",
                    "--noverify",
                    "setvcp",
                    "d6",
                    "0x04",
                )
            ],
        )

    def test_standby_write_argv_is_hex(self) -> None:
        self.ddc.set_power(MONITOR, PowerMode(POWER_STANDBY))
        argv = self.set_argv()[0]
        self.assertEqual(argv[argv.index("setvcp") + 1 :], ("d6", "0x02"))

    def test_the_value_is_hex_not_decimal(self) -> None:
        self.ddc.set_power(MONITOR, PowerMode(POWER_OFF))
        self.assertNotEqual(self.set_argv()[0][-1], "4")

    def test_the_allow_list_rejects_every_other_value(self) -> None:
        for value in (0x00, 0x01, 0x03, 0x05, 0x06, 0xFF):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.ddc.set_power(MONITOR, PowerMode(value))
        self.assertEqual(self.runner.record, [])

    def test_the_timeout_is_passed_through(self) -> None:
        self.ddc.get_power(MONITOR, timeout_s=0.7)
        self.ddc.set_power(MONITOR, PowerMode(POWER_OFF), timeout_s=0.7)
        self.assertEqual(self.runner.timeouts(), [0.7, 0.7])

    def test_only_0x02_and_0x04_can_ever_be_written(self) -> None:
        """T-6015, REQ-PWR-012: no value, including 0x01, reaches an argv."""
        for value in range(256):
            if value in (POWER_OFF, POWER_STANDBY):
                continue
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.ddc.set_power(MONITOR, PowerMode(value))
        self.assertEqual(self.runner.record, [])


class PowerParseTest(unittest.TestCase):
    """T-6002: typed power reads and the error map."""

    def read(self, output: str = "", **kwargs) -> PowerMode | None:
        runner = FakeRunner()
        params = {"stdout": output, **kwargs}
        runner.script("getvcp", result(**params))
        return DdcUtil(runner).get_power(MONITOR)

    def test_each_mode_is_named(self) -> None:
        table = {
            VCP_POWER: 0x01,
            VCP_POWER_STANDBY: 0x02,
            VCP_POWER_SUSPEND: 0x03,
            VCP_POWER_OFF: 0x04,
            VCP_POWER_OFF_SOFT: 0x05,
            VCP_POWER_UNKNOWN: 0x07,
        }
        for output, vcp in table.items():
            with self.subTest(output=output):
                mode = self.read(output)
                self.assertIsNotNone(mode)
                self.assertEqual(mode.vcp, vcp)

    def test_err_reply_is_no_value_not_an_exception(self) -> None:
        self.assertIsNone(self.read(VCP_POWER_ERR))

    def test_failure_rcs_keep_their_types(self) -> None:
        cases = (
            (dict(rc=1, stderr="refused\n"), DdcCommandError),
            (dict(rc=1, stderr=ACCESS_ERROR), DdcAccessError),
            (dict(rc=1, stderr=FLOCK_ERROR, stdout=DETECT_NOT_FOUND), DdcBusyError),
            (dict(rc=-1, timed_out=True), DdcTimeoutError),
            (dict(stdout=DETECT_EMPTY), MonitorNotFoundError),
        )
        for kwargs, expected in cases:
            with self.subTest(expected=expected.__name__):
                with self.assertRaises(expected):
                    self.read(**kwargs)


class PowerWriteErrorTest(unittest.TestCase):
    """T-6002, T-6008, REQ-PWR-007: the write error map."""

    def write(self, target: PowerMode, **kwargs) -> None:
        runner = FakeRunner()
        runner.script("setvcp", result(**kwargs))
        DdcUtil(runner).set_power(MONITOR, target)

    def test_write_failures_keep_their_types(self) -> None:
        cases = (
            (dict(rc=1, stderr="refused\n"), DdcCommandError),
            (dict(rc=1, stderr=ACCESS_ERROR), DdcAccessError),
            (dict(rc=1, stderr=FLOCK_ERROR, stdout=DETECT_NOT_FOUND), DdcBusyError),
            (dict(rc=-1, timed_out=True), DdcTimeoutError),
        )
        for kwargs, expected in cases:
            with self.subTest(expected=expected.__name__):
                with self.assertRaises(expected):
                    self.write(PowerMode(POWER_OFF), **kwargs)


class CapabilitiesParseTest(unittest.TestCase):
    def capabilities(self, output: str) -> tuple[str | None, int | None]:
        runner = FakeRunner()
        runner.script("capabilities", result(stdout=output))
        return DdcUtil(runner).capabilities(MONITOR)

    def test_mccs_and_feature_count(self) -> None:
        self.assertEqual(
            self.capabilities(CAPABILITIES), ("2.1", CAPABILITY_FEATURE_COUNT)
        )

    def test_parse_failure_yields_none_none(self) -> None:
        self.assertEqual(self.capabilities("nothing useful\n"), (None, None))

    def test_missing_feature_section_yields_none_count(self) -> None:
        self.assertEqual(self.capabilities("mccs_ver(2.1)\n"), ("2.1", None))


if __name__ == "__main__":
    unittest.main()
