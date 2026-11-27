"""T-1020..T-1028, T-4006..T-4012: lock, retries, one write, verification, budget."""

from __future__ import annotations

import fcntl
import os
import tempfile
import unittest
from pathlib import Path

from monitorctl.ddc import DdcUtil
from monitorctl.ops import Ops
from monitorctl.types import (
    POWER_OFF,
    POWER_OFF_SOFT,
    POWER_ON,
    POWER_STANDBY,
    POWER_SUSPEND,
    DdcAccessError,
    DdcBusyError,
    DdcCommandError,
    DdcTimeoutError,
    DdcUnparseableError,
    InputSource,
    MonitorNotFoundError,
    Outcome,
    PowerMode,
    ProcResult,
    UnsupportedFeatureError,
)
from tests.fakes import FakeClock
from tests.fixtures import (
    ACCESS_ERROR,
    DETECT_EMPTY,
    DETECT_NOT_FOUND,
    FLOCK_ERROR,
    VCP_BRIGHTNESS,
    VCP_CONTRAST,
    VCP_DP,
    VCP_HDMI,
    VCP_POWER,
    VCP_POWER_ERR,
    VCP_POWER_OFF,
    VCP_POWER_ON,
    VCP_POWER_OFF_SOFT,
    VCP_POWER_STANDBY,
    VCP_POWER_SUSPEND,
    VCP_POWER_UNKNOWN,
    VCP_TB,
    VCP_VOLUME,
    FakeRunner,
    result,
)

TARGET = InputSource(0x19)


class OpsTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.lock_path = Path(directory.name) / "lock"
        self.clock = FakeClock()
        self.runner = FakeRunner()
        self.ops = self.build()

    def build(self, **kwargs) -> Ops:
        options = {
            "clock": self.clock.time,
            "sleep": self.clock.sleep,
            "lock_path": self.lock_path,
            "budget_s": 25.0,
            "lock_timeout_s": 1.0,
        }
        options.update(kwargs)
        return Ops(DdcUtil(self.runner), **options)

    def reads(self) -> int:
        return len(self.runner.calls("getvcp"))

    def writes(self) -> int:
        return len(self.runner.calls("setvcp"))


class IdempotenceTest(OpsTest):
    def test_noop_when_already_on_target(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_TB))
        result_ = self.ops.switch(None, TARGET)
        self.assertIs(result_.outcome, Outcome.NOOP)
        self.assertFalse(result_.changed)
        self.assertEqual(self.writes(), 0)

    def test_five_repeats_write_once_at_most(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_TB))
        for _ in range(5):
            self.assertEqual(self.ops.switch(None, TARGET).outcome, Outcome.NOOP)
        self.assertEqual(self.writes(), 0)


class SwitchTest(OpsTest):
    def test_success_needs_a_matching_read(self) -> None:
        self.runner.script(
            "getvcp", result(stdout=VCP_DP), result(stdout=VCP_TB)
        )
        outcome = self.ops.switch(None, TARGET)
        self.assertIs(outcome.outcome, Outcome.SUCCESS)
        self.assertTrue(outcome.changed)
        self.assertEqual(outcome.previous.vcp, 0x0F)
        self.assertEqual(outcome.observed.vcp, 0x19)
        self.assertEqual(self.writes(), 1)
        self.assertEqual(self.reads(), 2)

    def test_pre_read_precedes_the_write(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_DP), result(stdout=VCP_TB))
        self.ops.switch(None, TARGET)
        names = [
            "setvcp" if "setvcp" in words else "getvcp" if "getvcp" in words else "other"
            for words, _ in self.runner.record
        ]
        self.assertLess(names.index("getvcp"), names.index("setvcp"))

    def test_rejected_after_two_known_reads(self) -> None:
        self.runner.script(
            "getvcp", result(stdout=VCP_DP), result(stdout=VCP_HDMI)
        )
        outcome = self.ops.switch(None, TARGET)
        self.assertIs(outcome.outcome, Outcome.REJECTED)
        self.assertEqual(self.writes(), 1)
        self.assertEqual(self.reads(), 3)
        self.assertEqual(outcome.observed.vcp, 0x11)

    def test_post_write_read_failures_are_indeterminate(self) -> None:
        self.runner.script(
            "getvcp",
            result(stdout=VCP_DP),
            result(stdout=DETECT_EMPTY),
            result(rc=1, stdout=DETECT_NOT_FOUND),
        )
        outcome = self.ops.switch(None, TARGET)
        self.assertIs(outcome.outcome, Outcome.INDETERMINATE)
        self.assertIsNone(outcome.observed)
        self.assertEqual(self.writes(), 1)

    def test_write_timeout_is_never_rewritten(self) -> None:
        self.runner.script("setvcp", result(rc=-1, timed_out=True))
        self.runner.script(
            "getvcp",
            result(stdout=VCP_DP),
            result(stdout=DETECT_EMPTY),
            result(rc=1, stdout=DETECT_NOT_FOUND),
        )
        outcome = self.ops.switch(None, TARGET)
        self.assertIs(outcome.outcome, Outcome.INDETERMINATE)
        self.assertEqual(self.writes(), 1)

    def test_one_unknown_read_still_allows_rejected(self) -> None:
        self.runner.script(
            "getvcp",
            result(stdout=VCP_DP),
            result(stdout="VCP 60 SNC x12\n"),
            result(stdout=VCP_HDMI),
        )
        outcome = self.ops.switch(None, TARGET)
        self.assertIs(outcome.outcome, Outcome.INDETERMINATE)

    def test_only_feature_60_is_written(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_DP), result(stdout=VCP_TB))
        self.ops.switch(None, TARGET)
        for argv in self.runner.calls("setvcp"):
            self.assertEqual(argv[argv.index("setvcp") + 1], "60")


class RetryTest(OpsTest):
    def test_detect_busy_twice_then_ok(self) -> None:
        self.runner.script(
            "detect",
            result(rc=1, stderr=FLOCK_ERROR, stdout=DETECT_NOT_FOUND),
            result(rc=1, stderr=FLOCK_ERROR, stdout=DETECT_NOT_FOUND),
            result(stdout=self.runner.detect_text),
        )
        self.runner.script("getvcp", result(stdout=VCP_TB))
        self.assertEqual(self.ops.status().outcome, Outcome.SUCCESS)
        self.assertEqual(len(self.runner.calls("detect")), 3)
        self.assertEqual(self.clock.sleeps, [0.5, 0.5])

    def test_access_once_then_ok(self) -> None:
        self.runner.script(
            "getvcp",
            result(rc=1, stderr=ACCESS_ERROR),
            result(stdout=VCP_DP),
        )
        self.assertEqual(self.ops.status().input.vcp, 0x0F)
        self.assertEqual(self.reads(), 2)
        self.assertEqual(self.clock.sleeps, [1.0])

    def test_busy_is_bounded(self) -> None:
        self.runner.script(
            "detect", result(rc=1, stderr=FLOCK_ERROR, stdout=DETECT_NOT_FOUND)
        )
        with self.assertRaises(DdcBusyError):
            self.ops.status()
        self.assertEqual(len(self.runner.calls("detect")), 3)


class BudgetTest(OpsTest):
    def test_stops_before_the_write(self) -> None:
        slow = FakeClock()

        def call(argv, timeout):
            slow.advance(9.0)
            return FakeRunner()(argv, timeout)

        ops = Ops(
            DdcUtil(call),
            clock=slow.time,
            sleep=slow.sleep,
            lock_path=self.lock_path,
        )
        with self.assertRaises(DdcTimeoutError):
            ops.switch(None, TARGET)
        self.assertEqual(len(self.runner.calls("setvcp")), 0)

    def test_call_read_write_and_sleep_bounds(self) -> None:
        slow = FakeClock()

        def call(argv, timeout):
            slow.advance(3.0)
            return self.runner(argv, timeout)

        self.runner.script(
            "getvcp",
            result(stdout=VCP_DP),
            result(stdout=VCP_HDMI),
            result(stdout=VCP_HDMI),
        )
        ops = Ops(
            DdcUtil(call),
            clock=slow.time,
            sleep=slow.sleep,
            lock_path=self.lock_path,
        )
        outcome = ops.switch(None, TARGET)
        self.assertIs(outcome.outcome, Outcome.REJECTED)
        self.assertLessEqual(len(self.runner.record), 12)
        self.assertLessEqual(self.reads(), 3)
        self.assertEqual(self.writes(), 1)
        self.assertLessEqual(sum(slow.sleeps), 6.0)


class LockTest(OpsTest):
    def hold(self) -> int:
        descriptor = os.open(
            str(self.lock_path), os.O_CREAT | os.O_RDWR, 0o600
        )
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return descriptor

    def test_second_holder_waits_then_fails(self) -> None:
        holder = self.hold()
        try:
            self.ops = self.build(lock_timeout_s=0.3)
            with self.assertRaises(DdcBusyError):
                self.ops.status()
            self.assertEqual(self.runner.record, [])
        finally:
            os.close(holder)
        self.assertEqual(self.ops.status().outcome, Outcome.SUCCESS)

    def test_zero_timeout_fails_immediately(self) -> None:
        holder = self.hold()
        try:
            self.ops = self.build(lock_timeout_s=0.0)
            with self.assertRaises(DdcBusyError):
                self.ops.status()
            self.assertEqual(self.runner.record, [])
        finally:
            os.close(holder)


class SleepSequenceTest(OpsTest):
    def test_success_settles_once(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_DP), result(stdout=VCP_TB))
        self.ops.switch(None, TARGET)
        self.assertEqual(self.clock.sleeps, [1.5])

    def test_rejected_settles_twice(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_DP), result(stdout=VCP_HDMI))
        self.ops.switch(None, TARGET)
        self.assertEqual(self.clock.sleeps, [1.5, 1.5])


class StatusTest(OpsTest):
    def test_status_reads_without_writing(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_TB))
        status = self.ops.status()
        self.assertEqual(status.input.vcp, 0x19)
        self.assertEqual(self.writes(), 0)


class SettingsWriteTest(OpsTest):
    """T-4006..T-4012: one write per changed code, read back, classify."""

    def features(self) -> list[str]:
        return [argv[argv.index("setvcp") + 1] for argv in self.runner.calls("setvcp")]

    def script_bundle(self, *extra) -> None:
        self.runner.script(
            "getvcp",
            result(stdout=VCP_BRIGHTNESS),
            result(stdout=VCP_CONTRAST),
            result(stdout=VCP_VOLUME),
            result(stdout=VCP_POWER),
            *extra,
        )

    def test_one_row_changed_writes_once_and_reads_back(self) -> None:
        self.script_bundle(result(stdout="VCP 10 C 40 100\n"))
        outcome = self.ops.set_features(None, {0x10: 40})
        self.assertIs(outcome.outcome, Outcome.SUCCESS)
        self.assertTrue(outcome.changed)
        self.assertEqual(self.features(), ["10"])
        self.assertEqual(
            (outcome.info.brightness.value, outcome.info.brightness.maximum), (40, 100)
        )
        self.assertEqual(outcome.info.contrast.value, 75)
        self.assertEqual(self.reads(), 5)

    def test_an_equal_value_writes_nothing(self) -> None:
        self.script_bundle()
        outcome = self.ops.set_features(None, {0x10: 14})
        self.assertIs(outcome.outcome, Outcome.SUCCESS)
        self.assertFalse(outcome.changed)
        self.assertEqual(self.writes(), 0)
        self.assertEqual(self.reads(), 4)

    def test_three_rows_with_one_unchanged(self) -> None:
        self.script_bundle(
            result(stdout="VCP 10 C 40 100\n"), result(stdout="VCP 62 C 55 100\n")
        )
        outcome = self.ops.set_features(None, {0x10: 40, 0x12: 75, 0x62: 55})
        self.assertIs(outcome.outcome, Outcome.SUCCESS)
        self.assertEqual(self.features(), ["10", "62"])
        self.assertEqual(outcome.info.contrast.value, 75)
        self.assertEqual(outcome.info.volume.value, 55)

    def test_a_read_back_of_the_old_value_is_rejected(self) -> None:
        self.script_bundle(result(stdout=VCP_BRIGHTNESS))
        outcome = self.ops.set_features(None, {0x10: 40})
        self.assertIs(outcome.outcome, Outcome.REJECTED)
        self.assertTrue(outcome.changed)
        self.assertEqual(self.writes(), 1)
        self.assertEqual(outcome.info.brightness.value, 14)

    def test_an_unreadable_read_back_is_indeterminate(self) -> None:
        self.script_bundle(result(rc=1, stdout=DETECT_NOT_FOUND))
        outcome = self.ops.set_features(None, {0x10: 40})
        self.assertIs(outcome.outcome, Outcome.INDETERMINATE)
        self.assertEqual(self.writes(), 1)

    def test_a_write_timeout_stops_without_a_rewrite(self) -> None:
        self.script_bundle(result(rc=1, stdout=DETECT_NOT_FOUND))
        self.runner.script("setvcp", result(rc=-1, timed_out=True))
        outcome = self.ops.set_features(None, {0x10: 40})
        self.assertIs(outcome.outcome, Outcome.INDETERMINATE)
        self.assertEqual(self.writes(), 1)

    def test_only_settings_codes_are_ever_written(self) -> None:
        self.script_bundle(
            result(stdout="VCP 10 C 40 100\n"),
            result(stdout="VCP 12 C 80 100\n"),
            result(stdout="VCP 62 C 55 100\n"),
        )
        self.ops.set_features(None, {0x10: 40, 0x12: 80, 0x62: 55})
        self.assertEqual(sorted(self.features()), ["10", "12", "62"])

    def test_a_code_outside_the_allow_list_is_refused_before_any_call(self) -> None:
        with self.assertRaises(ValueError):
            self.ops.set_features(None, {0x60: 25})
        self.assertEqual(self.runner.record, [])

    def test_a_missing_monitor_propagates(self) -> None:
        self.runner.script("detect", result(stdout=DETECT_EMPTY))
        with self.assertRaises(MonitorNotFoundError):
            self.ops.set_features(None, {0x10: 40})
        self.assertEqual(self.writes(), 0)


class PowerOpsTest(OpsTest):
    """Shared scripting for the power cases; every case asserts the write count."""

    def script_reads(self, *reads) -> None:
        results = [
            item if isinstance(item, ProcResult) else result(stdout=item)
            for item in reads
        ]
        self.runner.script("getvcp", *results)

    def script_write(self, **kwargs) -> None:
        self.runner.script("setvcp", result(**kwargs))

    def power(self, target: int = POWER_OFF):
        return self.ops.set_power(None, PowerMode(target))

    def writes(self) -> list[tuple[str, ...]]:
        return [
            argv[argv.index("setvcp") + 1 :]
            for argv in self.runner.calls("setvcp")
        ]

    def assert_one_write(self, value: str) -> None:
        self.assertEqual(self.writes(), [("d6", value)])

    def assert_no_write(self) -> None:
        self.assertEqual(self.writes(), [])


class PowerNoopTest(PowerOpsTest):
    """T-6003, T-6019, REQ-PWR-001/002: a pre-read equal to the target writes nothing."""

    def test_off_pre_read_is_a_noop(self) -> None:
        self.script_reads(VCP_POWER_OFF)
        result_ = self.power(POWER_OFF)
        self.assertIs(result_.outcome, Outcome.NOOP)
        self.assertTrue(result_.verified)
        self.assertFalse(result_.changed)
        self.assertEqual(result_.previous, PowerMode(POWER_OFF))
        self.assertEqual(result_.observed, PowerMode(POWER_OFF))
        self.assert_no_write()

    def test_standby_pre_read_is_a_noop(self) -> None:
        self.script_reads(VCP_POWER_STANDBY)
        result_ = self.power(POWER_STANDBY)
        self.assertIs(result_.outcome, Outcome.NOOP)
        self.assertTrue(result_.verified)
        self.assertFalse(result_.changed)
        self.assertEqual(result_.previous, PowerMode(POWER_STANDBY))
        self.assertEqual(result_.observed, PowerMode(POWER_STANDBY))
        self.assert_no_write()

    def test_repeated_off_is_a_noop_every_time(self) -> None:
        self.script_reads(VCP_POWER_OFF)
        for _ in range(4):
            self.assertIs(self.power(POWER_OFF).outcome, Outcome.NOOP)
        self.assert_no_write()

    def test_pre_read_err_is_unsupported_with_zero_writes(self) -> None:
        self.script_reads(VCP_POWER_ERR)
        with self.assertRaises(UnsupportedFeatureError):
            self.power(POWER_OFF)
        self.assert_no_write()

    def test_pre_read_failure_propagates_with_zero_writes(self) -> None:
        self.script_reads(result(rc=-1, timed_out=True))
        with self.assertRaises(DdcTimeoutError):
            self.power(POWER_OFF)
        self.assert_no_write()

    def test_an_exhausted_budget_stops_before_the_write(self) -> None:
        """REQ-PWR-007: a budget exhausted before the write is exit 8, no write."""
        self.ops = self.build(budget_s=0.4)
        self.script_reads(VCP_POWER_ON)
        with self.assertRaises(DdcTimeoutError):
            self.power(POWER_OFF)
        self.assert_no_write()


class PowerOffTest(PowerOpsTest):
    """T-6004..T-6006, T-6018, REQ-PWR-004: one post-write read classifies Off."""

    def test_target_read_is_success_verified(self) -> None:
        self.script_reads(VCP_POWER_ON, VCP_POWER_OFF)
        result_ = self.power(POWER_OFF)
        self.assertIs(result_.outcome, Outcome.SUCCESS)
        self.assertTrue(result_.verified)
        self.assertTrue(result_.changed)
        self.assertEqual(result_.previous, PowerMode(POWER_ON))
        self.assertEqual(result_.observed, PowerMode(POWER_OFF))
        self.assert_one_write("0x04")
        self.assertEqual(self.reads(), 2)

    def test_one_readable_non_target_reply_is_indeterminate(self) -> None:
        for output in (
            VCP_POWER_ON,
            VCP_POWER_STANDBY,
            VCP_POWER_SUSPEND,
            VCP_POWER_OFF_SOFT,
            VCP_POWER_UNKNOWN,
        ):
            with self.subTest(output=output):
                self.setUp()
                self.script_reads(VCP_POWER_ON, output)
                result_ = self.power(POWER_OFF)
                self.assertIs(result_.outcome, Outcome.INDETERMINATE)
                self.assertFalse(result_.verified)
                self.assertFalse(result_.changed)
                self.assertIsNotNone(result_.observed)
                self.assertNotEqual(result_.observed.vcp, POWER_OFF)
                self.assert_one_write("0x04")
                self.assertEqual(self.reads(), 2, "Off uses one read-back")

    def test_off_never_rejects(self) -> None:
        self.script_reads(VCP_POWER_ON, VCP_POWER_ON)
        self.assertIs(self.power(POWER_OFF).outcome, Outcome.INDETERMINATE)

    def test_silence_after_an_acknowledged_write_is_unverified_success(self) -> None:
        forms = {
            "timeout": result(rc=-1, timed_out=True),
            "no displays": result(stdout=DETECT_EMPTY),
            "display not found": result(rc=1, stdout=DETECT_NOT_FOUND),
        }
        for name, read in forms.items():
            with self.subTest(form=name):
                self.setUp()
                self.script_reads(VCP_POWER_ON, read)
                result_ = self.power(POWER_OFF)
                self.assertIs(result_.outcome, Outcome.SUCCESS)
                self.assertFalse(result_.verified)
                self.assertTrue(result_.changed)
                self.assertIsNone(result_.observed)
                self.assert_one_write("0x04")
                self.assertEqual(self.reads(), 2)

    def test_a_failed_read_is_indeterminate_not_success(self) -> None:
        forms = {
            "VCP D6 ERR": VCP_POWER_ERR,
            "unparseable": "nonsense\n",
            "busy": result(rc=1, stderr=FLOCK_ERROR, stdout=DETECT_NOT_FOUND),
            "access": result(rc=1, stderr=ACCESS_ERROR),
            "other command error": result(rc=1, stderr="Unsupported operation\n"),
            "unparseable exception": result(stdout="VCP D6 SNC\n"),
        }
        for name, read in forms.items():
            with self.subTest(form=name):
                self.setUp()
                self.script_reads(VCP_POWER_ON, read)
                result_ = self.power(POWER_OFF)
                self.assertIs(result_.outcome, Outcome.INDETERMINATE)
                self.assertFalse(result_.verified)
                self.assertFalse(result_.changed)
                self.assertIsNone(result_.observed)
                self.assert_one_write("0x04")
                self.assertEqual(self.reads(), 2)

    def test_a_read_skipped_by_the_budget_is_indeterminate(self) -> None:
        self.ops = self.build(budget_s=1.0)
        self.script_reads(VCP_POWER_ON)
        result_ = self.power(POWER_OFF)
        self.assertIs(result_.outcome, Outcome.INDETERMINATE)
        self.assertIsNone(result_.observed)
        self.assert_one_write("0x04")
        self.assertEqual(self.reads(), 1, "no post-write read was attempted")

    def test_a_later_standby_read_is_indeterminate(self) -> None:
        self.script_reads(VCP_POWER_STANDBY, VCP_POWER_STANDBY)
        result_ = self.power(POWER_OFF)
        self.assertIs(result_.outcome, Outcome.INDETERMINATE)
        self.assertEqual(result_.observed, PowerMode(POWER_STANDBY))
        self.assert_one_write("0x04")

    def test_off_never_reads_or_writes_the_input(self) -> None:
        """power.md edge row: off still applies on the other input."""
        self.script_reads(VCP_POWER_ON, VCP_POWER_OFF)
        self.power(POWER_OFF)
        for argv in self.runner.calls("getvcp"):
            self.assertEqual(argv[-1], "d6")
        self.assert_one_write("0x04")

    def test_a_soft_off_pre_read_still_writes_0x04(self) -> None:
        self.script_reads(VCP_POWER_OFF_SOFT, VCP_POWER_OFF_SOFT)
        result_ = self.power(POWER_OFF)
        self.assertIs(result_.outcome, Outcome.INDETERMINATE)
        self.assert_one_write("0x04")


class PowerWriteFailureTest(PowerOpsTest):
    """T-6008, REQ-PWR-006/007: a timed-out write is never rewritten."""

    def test_write_timeout_then_target_read_is_success(self) -> None:
        self.script_write(rc=-1, timed_out=True)
        self.script_reads(VCP_POWER_ON, VCP_POWER_OFF)
        result_ = self.power(POWER_OFF)
        self.assertIs(result_.outcome, Outcome.SUCCESS)
        self.assertTrue(result_.verified)
        self.assertTrue(result_.changed)
        self.assert_one_write("0x04")

    def test_write_timeout_then_another_mode_is_indeterminate(self) -> None:
        self.script_write(rc=-1, timed_out=True)
        self.script_reads(VCP_POWER_ON, VCP_POWER_ON)
        result_ = self.power(POWER_OFF)
        self.assertIs(result_.outcome, Outcome.INDETERMINATE)
        self.assertFalse(result_.verified)
        self.assertFalse(result_.changed)
        self.assertEqual(result_.observed, PowerMode(POWER_ON))
        self.assert_one_write("0x04")

    def test_write_timeout_then_silence_is_indeterminate(self) -> None:
        self.script_write(rc=-1, timed_out=True)
        self.script_reads(VCP_POWER_ON, result(rc=-1, timed_out=True))
        result_ = self.power(POWER_OFF)
        self.assertIs(result_.outcome, Outcome.INDETERMINATE)
        self.assertIsNone(result_.observed)
        self.assert_one_write("0x04")

    def test_write_timeout_then_failed_read_is_indeterminate(self) -> None:
        self.script_write(rc=-1, timed_out=True)
        self.script_reads(VCP_POWER_ON, VCP_POWER_ERR)
        result_ = self.power(POWER_OFF)
        self.assertIs(result_.outcome, Outcome.INDETERMINATE)
        self.assertIsNone(result_.observed)
        self.assert_one_write("0x04")

    def test_a_refused_off_write_skips_the_read_back(self) -> None:
        self.script_write(rc=1, stderr="Unsupported operation\n")
        self.script_reads(VCP_POWER_ON)
        with self.assertRaises(DdcCommandError):
            self.power(POWER_OFF)
        self.assert_one_write("0x04")
        self.assertEqual(self.reads(), 1, "only the pre-read ran")

    def test_a_refused_standby_write_skips_the_read_back(self) -> None:
        self.script_write(rc=1, stderr="Unsupported operation\n")
        self.script_reads(VCP_POWER_ON)
        with self.assertRaises(DdcCommandError):
            self.power(POWER_STANDBY)
        self.assert_one_write("0x02")
        self.assertEqual(self.reads(), 1)


class PowerStandbyTest(PowerOpsTest):
    """T-6007, REQ-PWR-005: standby verifies like a switch."""

    def test_target_read_is_success(self) -> None:
        self.script_reads(VCP_POWER_ON, VCP_POWER_STANDBY)
        result_ = self.power(POWER_STANDBY)
        self.assertIs(result_.outcome, Outcome.SUCCESS)
        self.assertTrue(result_.verified)
        self.assertTrue(result_.changed)
        self.assertEqual(result_.observed, PowerMode(POWER_STANDBY))
        self.assert_one_write("0x02")
        self.assertEqual(self.reads(), 2)

    def test_second_read_target_is_success(self) -> None:
        self.script_reads(VCP_POWER_ON, VCP_POWER_ON, VCP_POWER_STANDBY)
        result_ = self.power(POWER_STANDBY)
        self.assertIs(result_.outcome, Outcome.SUCCESS)
        self.assert_one_write("0x02")
        self.assertEqual(self.reads(), 3)

    def test_two_non_target_reads_are_rejected(self) -> None:
        self.script_reads(VCP_POWER_ON, VCP_POWER_ON, VCP_POWER_ON)
        result_ = self.power(POWER_STANDBY)
        self.assertIs(result_.outcome, Outcome.REJECTED)
        self.assertFalse(result_.verified)
        self.assertFalse(result_.changed)
        self.assertEqual(result_.observed, PowerMode(POWER_ON))
        self.assert_one_write("0x02")
        self.assertEqual(self.reads(), 3)

    def test_one_non_target_read_is_not_enough_to_reject(self) -> None:
        self.script_reads(
            VCP_POWER_ON, VCP_POWER_ON, result(rc=-1, timed_out=True)
        )
        result_ = self.power(POWER_STANDBY)
        self.assertIs(result_.outcome, Outcome.INDETERMINATE)
        self.assertEqual(result_.observed, PowerMode(POWER_ON))
        self.assert_one_write("0x02")

    def test_a_failed_second_read_is_indeterminate(self) -> None:
        self.script_reads(VCP_POWER_ON, VCP_POWER_ON, VCP_POWER_ERR)
        result_ = self.power(POWER_STANDBY)
        self.assertIs(result_.outcome, Outcome.INDETERMINATE)
        self.assertEqual(result_.observed, PowerMode(POWER_ON))

    def test_silence_is_indeterminate(self) -> None:
        self.script_reads(
            VCP_POWER_ON,
            result(rc=-1, timed_out=True),
            result(rc=-1, timed_out=True),
        )
        result_ = self.power(POWER_STANDBY)
        self.assertIs(result_.outcome, Outcome.INDETERMINATE)
        self.assertIsNone(result_.observed)
        self.assert_one_write("0x02")

    def test_write_timeout_then_target_is_success(self) -> None:
        self.script_write(rc=-1, timed_out=True)
        self.script_reads(VCP_POWER_ON, VCP_POWER_STANDBY)
        result_ = self.power(POWER_STANDBY)
        self.assertIs(result_.outcome, Outcome.SUCCESS)
        self.assert_one_write("0x02")

    def test_write_timeout_then_non_target_is_indeterminate(self) -> None:
        self.script_write(rc=-1, timed_out=True)
        self.script_reads(VCP_POWER_ON, VCP_POWER_ON, VCP_POWER_ON)
        result_ = self.power(POWER_STANDBY)
        self.assertIs(result_.outcome, Outcome.INDETERMINATE)
        self.assert_one_write("0x02")

    def test_soft_off_is_rejected_only_after_two_reads(self) -> None:
        self.script_reads(
            VCP_POWER_OFF_SOFT, VCP_POWER_OFF_SOFT, VCP_POWER_OFF_SOFT
        )
        result_ = self.power(POWER_STANDBY)
        self.assertIs(result_.outcome, Outcome.REJECTED)
        self.assertEqual(result_.observed, PowerMode(POWER_OFF_SOFT))
        self.assert_one_write("0x02")


class PowerWriteAttemptTest(PowerOpsTest):
    """T-6024, ADR-0008 item 2: the write is attempted exactly once."""

    def test_a_busy_write_is_not_retried(self) -> None:
        self.script_write(rc=1, stderr=FLOCK_ERROR, stdout=DETECT_NOT_FOUND)
        self.script_reads(VCP_POWER_ON)
        with self.assertRaises(DdcBusyError):
            self.power(POWER_OFF)
        self.assert_one_write("0x04")

    def test_an_access_error_is_not_retried(self) -> None:
        self.script_write(rc=1, stderr=ACCESS_ERROR)
        self.script_reads(VCP_POWER_ON)
        with self.assertRaises(DdcAccessError):
            self.power(POWER_OFF)
        self.assert_one_write("0x04")


class PowerWriteGuardTest(PowerOpsTest):
    """T-6015, REQ-PWR-012: no write of 0xd6 value 0x01."""

    def test_wake_is_not_a_target(self) -> None:
        self.script_reads(VCP_POWER_STANDBY)
        for value in (POWER_ON, POWER_SUSPEND, POWER_OFF_SOFT, 0x00, 0xFF):
            with self.subTest(value=value):
                self.setUp()
                self.script_reads(VCP_POWER_STANDBY)
                with self.assertRaises(ValueError):
                    self.power(value)
                self.assert_no_write()

    def test_every_power_case_writes_d6_only(self) -> None:
        self.script_reads(VCP_POWER_ON, VCP_POWER_OFF)
        self.power(POWER_OFF)
        self.assert_one_write("0x04")
        self.setUp()
        self.script_reads(VCP_POWER_ON, VCP_POWER_STANDBY)
        self.power(POWER_STANDBY)
        self.assert_one_write("0x02")


if __name__ == "__main__":
    unittest.main()
