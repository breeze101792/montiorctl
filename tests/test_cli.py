"""T-1030..T-1041, T-4009..T-4012: the human contract, JSON, exit codes, and build rules."""

from __future__ import annotations

import ast
import compileall
import fcntl
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from monitorctl import cli
from monitorctl.sysfs import Sysfs
from monitorctl.types import (
    AmbiguousMonitorError,
    DdcAccessError,
    DdcBusyError,
    DdcCommandError,
    DdcMissingError,
    DdcTimeoutError,
    DdcUnparseableError,
    DdcVersionError,
    MonitorNotFoundError,
)
from tests.fakes import FakeClock, FakeTTY
from tests.fixtures import (
    ACCESS_ERROR,
    DETECT_DUPLICATE,
    DETECT_EMPTY,
    DETECT_JUNK,
    DETECT_NOT_FOUND,
    DETECT_ONE,
    DETECT_SECOND,
    FLOCK_ERROR,
    VCP_BRIGHTNESS,
    VCP_CONTRAST,
    VCP_DP,
    VCP_HDMI,
    VCP_POWER,
    VCP_POWER_ERR,
    VCP_POWER_OFF,
    VCP_POWER_OFF_SOFT,
    VCP_POWER_ON,
    VCP_POWER_STANDBY,
    VCP_POWER_SUSPEND,
    VCP_POWER_UNKNOWN,
    VCP_TB,
    VCP_UNKNOWN,
    VCP_VOLUME,
    VERSION_4X,
    FakeRunner,
    make_sysfs_tree,
    result,
)

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "monitorctl"
BUS_LITERAL = re.compile(r"bus\s*=\s*\d")
ESCAPE = "\x1b"

MONITOR_KEYS = {"mfg", "model", "serial", "bus", "connector"}
INPUT_KEYS = {"name", "vcp"}
INFO_KEYS = {
    "manufacturer",
    "product",
    "made",
    "edid",
    "size_cm",
    "mccs",
    "status",
    "dpms",
    "preferred",
    "features",
    "brightness",
    "contrast",
    "volume",
    "power",
}
POWER_KEYS = {"requested", "previous", "observed", "verified"}
POWER_MODE_KEYS = {"name", "vcp"}
POWER_NAMES = {"on", "standby", "suspend", "off", "off_soft", "unknown"}
TOP_KEYS = {
    "ok",
    "command",
    "outcome",
    "monitor",
    "requested",
    "previous",
    "observed",
    "changed",
    "displays",
    "info",
    "power",
    "error",
}


class CliTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.lock_path = self.directory / "lock"
        self.sysfs_root = make_sysfs_tree(self.directory / "sys")
        self.clock = FakeClock()
        self.runner = FakeRunner()

    def script_bundle(self, *extra) -> None:
        self.runner.script(
            "getvcp",
            result(stdout=VCP_BRIGHTNESS),
            result(stdout=VCP_CONTRAST),
            result(stdout=VCP_VOLUME),
            result(stdout=VCP_POWER),
            *extra,
        )

    def run_cli(
        self,
        argv,
        *,
        runner=None,
        lock_path=None,
        clock=None,
    ) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch(
            "monitorctl.ops.Sysfs", lambda: Sysfs(self.sysfs_root)
        ), mock.patch("sys.stdout", stdout), mock.patch("sys.stderr", stderr):
            code = cli.main(
                argv,
                runner=runner if runner is not None else self.runner,
                clock=clock if clock is not None else self.clock.time,
                sleep=self.clock.sleep,
                lock_path=lock_path if lock_path is not None else self.lock_path,
            )
        return code, stdout.getvalue(), stderr.getvalue()

    def run_json(self, argv, **kwargs) -> tuple[int, dict, str]:
        code, out, err = self.run_cli(argv, **kwargs)
        self.assertEqual(len(out.splitlines()), 1, out)
        return code, json.loads(out), err

    def hold_lock(self) -> int:
        descriptor = os.open(str(self.lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.addCleanup(os.close, descriptor)
        return descriptor

    def assert_schema(self, payload: dict) -> None:
        self.assertEqual(set(payload), TOP_KEYS)
        self.assertIsInstance(payload["ok"], bool)
        self.assertIn(
            payload["outcome"],
            {"success", "noop", "rejected", "indeterminate", "error"},
        )
        for key in ("monitor", "requested", "previous", "observed"):
            value = payload[key]
            if value is not None:
                self.assertIsInstance(value, dict)
        for key in ("requested", "previous", "observed"):
            if payload[key] is not None:
                self.assertEqual(set(payload[key]), INPUT_KEYS)
                self.assertIsInstance(payload[key]["vcp"], int)
        if payload["monitor"] is not None:
            self.assertEqual(set(payload["monitor"]), MONITOR_KEYS)
            self.assertTrue(payload["monitor"]["bus"].startswith("/dev/i2c-"))
        self.assertIsInstance(payload["changed"], bool)
        self.assertIsInstance(payload["displays"], list)
        if payload["info"] is not None:
            self.assertEqual(set(payload["info"]), INFO_KEYS)
        if payload["command"] == "off":
            self.assert_power_schema(payload["power"])
        else:
            self.assertIsNone(payload["power"])
        if payload["error"] is not None:
            self.assertIn("code", payload["error"])
            self.assertNotIn("\n", payload["error"]["message"])

    def assert_power_schema(self, power) -> None:
        self.assertIsInstance(power, dict)
        self.assertEqual(set(power), POWER_KEYS)
        self.assertIsInstance(power["verified"], bool)
        for key in ("requested", "previous", "observed"):
            mode = power[key]
            if mode is None:
                continue
            self.assertEqual(set(mode), POWER_MODE_KEYS)
            self.assertIn(mode["name"], POWER_NAMES)
            self.assertIsInstance(mode["vcp"], int)
        if power["requested"] is not None:
            self.assertEqual(power["requested"]["name"] in ("off", "standby"), True)


class HumanOutputTest(CliTest):
    def test_status(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_TB))
        self.assertEqual(self.run_cli(["status"])[:2], (0, "tb (0x19)\n"))

    def test_status_unknown_byte(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_UNKNOWN))
        self.assertEqual(self.run_cli(["status"])[:2], (0, "unknown (0x12)\n"))

    def test_switch_success(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_DP), result(stdout=VCP_TB))
        self.assertEqual(self.run_cli(["switch", "tb"])[:2], (0, "switched to tb (0x19)\n"))

    def test_switch_noop(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_TB))
        self.assertEqual(self.run_cli(["switch", "tb"])[:2], (0, "already on tb (0x19)\n"))

    def test_switch_rejected(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_DP), result(stdout=VCP_HDMI))
        code, out, _ = self.run_cli(["switch", "tb"])
        self.assertEqual(code, 9)
        self.assertEqual(
            out, "monitor shows hdmi (0x11), requested tb (0x19)\n"
        )

    def test_switch_indeterminate(self) -> None:
        self.runner.script(
            "getvcp",
            result(stdout=VCP_DP),
            result(stdout=DETECT_EMPTY),
            result(stdout=DETECT_EMPTY),
        )
        code, out, _ = self.run_cli(["switch", "tb"])
        self.assertEqual(code, 10)
        self.assertIn("write sent; could not verify", out)
        self.assertEqual(len(out.splitlines()), 1)

    def test_detect_one_display(self) -> None:
        code, out, _ = self.run_cli(["detect"])
        self.assertEqual(code, 0)
        self.assertEqual(
            out, "* 1  DEL:DELL U2725QE:6GBQPF4  bus /dev/i2c-5  card1-DP-1\n"
        )

    def test_detect_two_displays(self) -> None:
        self.runner.detect_text = DETECT_ONE + "\n" + DETECT_SECOND
        code, out, _ = self.run_cli(["detect"])
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("* 1"))
        self.assertTrue(lines[1].startswith("- 2"))

    def test_errors_write_nothing_to_stdout(self) -> None:
        self.runner.raises = True
        code, out, err = self.run_cli(["status"])
        self.assertEqual(code, 5)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("monitorctl: "))


class JsonTest(CliTest):
    def test_status_json(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_DP))
        code, payload, _ = self.run_json(["status", "--json"])
        self.assertEqual(code, 0)
        self.assert_schema(payload)
        self.assertEqual(payload["outcome"], "success")
        self.assertEqual(payload["observed"], {"name": "dp", "vcp": 15})
        self.assertIsNone(payload["error"])

    def test_switch_json(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_DP), result(stdout=VCP_TB))
        code, payload, _ = self.run_json(["switch", "tb", "--json"])
        self.assertEqual(code, 0)
        self.assert_schema(payload)
        self.assertTrue(payload["changed"])
        self.assertEqual(payload["requested"], {"name": "tb", "vcp": 25})
        self.assertEqual(payload["previous"], {"name": "dp", "vcp": 15})

    def test_noop_json(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_TB))
        code, payload, _ = self.run_json(["switch", "tb", "--json"])
        self.assertEqual((code, payload["outcome"], payload["changed"]), (0, "noop", False))

    def test_not_found_json(self) -> None:
        self.runner.detect_text = DETECT_EMPTY
        code, payload, _ = self.run_json(["status", "--json"])
        self.assertEqual((code, payload["outcome"]), (3, "error"))
        self.assertEqual(payload["error"]["code"], "monitor_not_found")
        self.assertIsNone(payload["observed"])

    def test_ambiguous_json(self) -> None:
        self.runner.detect_text = DETECT_DUPLICATE
        code, payload, err = self.run_json(["detect", "--json"])
        self.assertEqual((code, payload["error"]["code"]), (4, "ambiguous"))
        self.assertEqual(len(payload["displays"]), 2)
        self.assertTrue(all(entry["target"] is False for entry in payload["displays"]))
        self.assertIn("DEL:DELL U2725QE:6GBQPF4", err)

    def test_detect_json(self) -> None:
        self.runner.detect_text = DETECT_ONE + "\n" + DETECT_SECOND + "\n" + DETECT_JUNK
        code, payload, _ = self.run_json(["detect", "--json"])
        self.assertEqual(code, 0)
        self.assert_schema(payload)
        self.assertEqual(len(payload["displays"]), 2)
        self.assertTrue(payload["displays"][0]["target"])
        self.assertFalse(payload["displays"][1]["target"])

    def test_rejected_json(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_DP), result(stdout=VCP_HDMI))
        code, payload, _ = self.run_json(["switch", "tb", "--json"])
        self.assertEqual((code, payload["outcome"]), (9, "rejected"))
        self.assertEqual(payload["error"]["code"], "rejected")

    def test_indeterminate_json(self) -> None:
        self.runner.script(
            "getvcp",
            result(stdout=VCP_DP),
            result(stdout=DETECT_EMPTY),
            result(stdout=DETECT_EMPTY),
        )
        code, payload, _ = self.run_json(["switch", "tb", "--json"])
        self.assertEqual((code, payload["outcome"]), (10, "indeterminate"))
        self.assertEqual(payload["error"]["code"], "verify_failed")

    def test_usage_has_no_json(self) -> None:
        code, out, _ = self.run_cli(["status", "--json", "extra"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")


class InfoCommandTest(CliTest):
    HUMAN = (
        "monitor  DEL:DELL U2725QE:6GBQPF4   bus /dev/i2c-5  card1-DP-1\n"
        "panel    product 0x4363  made 2026, week 11  EDID 1.4"
        "  size 60 x 34 cm  MCCS 2.1\n"
        "link     connected  dpms On  preferred 3840x2160  features 44\n"
        "features brightness 14/100  contrast 75/100  volume 50/100  power On\n"
    )

    def test_human_output(self) -> None:
        code, out, err = self.run_cli(["info"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, self.HUMAN)
        self.assertEqual(len(out.splitlines()), 4)
        self.assertNotIn(ESCAPE, out)

    def test_json_output(self) -> None:
        code, payload, err = self.run_json(["info", "--json"])
        self.assertEqual((code, err), (0, ""))
        self.assert_schema(payload)
        self.assertEqual((payload["command"], payload["outcome"]), ("info", "success"))
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["info"], {
            "manufacturer": "DEL",
            "product": "0x4363",
            "made": "2026, week 11",
            "edid": "1.4",
            "size_cm": "60 x 34",
            "mccs": "2.1",
            "status": "connected",
            "dpms": "On",
            "preferred": "3840x2160",
            "features": 44,
            "brightness": {"value": 14, "max": 100},
            "contrast": {"value": 75, "max": 100},
            "volume": {"value": 50, "max": 100},
            "power": "On",
        })

    def test_no_write_happens(self) -> None:
        self.run_cli(["info", "--json"])
        self.assertEqual(self.runner.calls("setvcp"), [])

    def test_missing_fields_render_a_dash(self) -> None:
        self.sysfs_root = make_sysfs_tree(
            self.directory / "bare",
            edid=None,
            status=None,
            dpms=None,
            modes=None,
        )
        failure = result(rc=1, stderr="Unsupported feature\n")
        self.runner.script("getvcp", failure, failure, failure, failure)
        self.runner.script("capabilities", result(stdout="nothing\n"))
        code, out, _ = self.run_cli(["info"])
        self.assertEqual(code, 0)
        self.assertIn("size —", out)
        self.assertIn("brightness —", out)
        self.assertIn("MCCS —", out)

    def test_no_monitor_is_exit_three(self) -> None:
        self.runner.detect_text = DETECT_EMPTY
        code, payload, err = self.run_json(["info", "--json"])
        self.assertEqual((code, payload["error"]["code"]), (3, "monitor_not_found"))
        self.assertIsNone(payload["info"])
        self.assertIn("monitorctl: ", err)

    def test_info_takes_no_positional_argument(self) -> None:
        code, out, err = self.run_cli(["info", "extra"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("unexpected argument", err)


class SetCommandTest(CliTest):
    """T-4009..T-4012: one feature, one write, read back, usage before access."""

    def test_human_output(self) -> None:
        self.script_bundle(result(stdout="VCP 10 C 40 100\n"))
        code, out, err = self.run_cli(["set", "brightness", "40"])
        self.assertEqual((code, out, err), (0, "brightness 40 / 100\n", ""))
        writes = self.runner.calls("setvcp")
        self.assertEqual(len(writes), 1)
        self.assertEqual(writes[0][writes[0].index("setvcp") + 1], "10")

    def test_json_output(self) -> None:
        self.script_bundle(result(stdout="VCP 62 C 20 100\n"))
        code, payload, err = self.run_json(["set", "volume", "20", "--json"])
        self.assertEqual((code, err), (0, ""))
        self.assert_schema(payload)
        self.assertEqual((payload["command"], payload["outcome"]), ("set", "success"))
        self.assertTrue(payload["changed"])
        self.assertEqual(payload["info"]["volume"], {"value": 20, "max": 100})
        self.assertIsNone(payload["error"])

    def test_an_equal_value_writes_nothing(self) -> None:
        self.script_bundle()
        code, payload, _ = self.run_json(["set", "brightness", "14", "--json"])
        self.assertEqual((code, payload["changed"]), (0, False))
        self.assertEqual(self.runner.calls("setvcp"), [])

    def test_rejected_reads_back_exit_nine(self) -> None:
        self.script_bundle(result(stdout=VCP_BRIGHTNESS))
        code, payload, _ = self.run_json(["set", "brightness", "40", "--json"])
        self.assertEqual((code, payload["outcome"]), (9, "rejected"))
        self.assertEqual(payload["error"]["code"], "rejected")
        self.assertEqual(payload["info"]["brightness"]["value"], 14)

    def test_indeterminate_read_back_exits_ten(self) -> None:
        self.script_bundle(result(rc=1, stdout=DETECT_NOT_FOUND))
        code, payload, _ = self.run_json(["set", "brightness", "40", "--json"])
        self.assertEqual((code, payload["outcome"]), (10, "indeterminate"))
        self.assertEqual(payload["error"]["code"], "verify_failed")

    def test_bad_input_exits_two_with_zero_calls(self) -> None:
        cases = (
            ["set", "colour", "40"],
            ["set", "brightness", "-1"],
            ["set", "brightness", "101"],
            ["set", "brightness", "abc"],
            ["set", "brightness"],
            ["set"],
        )
        for argv in cases:
            with self.subTest(argv=argv):
                self.setUp()
                code, out, err = self.run_cli(argv)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err)
                self.assertNotIn(ESCAPE, err)
                self.assertEqual(self.runner.record, [])

    def test_unknown_feature_lists_the_names(self) -> None:
        _, _, err = self.run_cli(["set", "colour", "40"])
        for name in ("brightness", "contrast", "volume"):
            self.assertIn(name, err)

    def test_each_feature_maps_to_its_vcp_code(self) -> None:
        table = {
            "brightness": ("10", "VCP 10 C 14 100\n", "VCP 10 C 50 100\n"),
            "contrast": ("12", "VCP 12 C 75 100\n", "VCP 12 C 50 100\n"),
            "volume": ("62", "VCP 62 C 50 100\n", "VCP 62 C 20 100\n"),
        }
        for name, (feature, before, after) in table.items():
            with self.subTest(feature=name):
                self.setUp()
                self.script_bundle(result(stdout=after))
                value = "20" if name == "volume" else "50"
                code, out, _ = self.run_cli(["set", name, value])
                self.assertEqual((code, out), (0, f"{name} 50 / 100\n" if name != "volume"
                                                else "volume 20 / 100\n"))
                writes = self.runner.calls("setvcp")
                self.assertEqual(len(writes), 1)
                self.assertEqual(writes[0][writes[0].index("setvcp") + 1], feature)


class PowerHumanTest(CliTest):
    """T-6010, REQ-PWR-004/005/009: the exact human lines from power.md."""

    def power_reads(self, *reads) -> None:
        self.runner.script(
            "getvcp",
            *[result(stdout=read) if isinstance(read, str) else read for read in reads],
        )

    def power_write(self, **kwargs) -> None:
        self.runner.script("setvcp", result(**kwargs))

    def writes(self) -> list[tuple[str, ...]]:
        return [
            argv[argv.index("setvcp") + 1 :]
            for argv in self.runner.calls("setvcp")
        ]

    def test_off_verified(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_OFF)
        code, out, err = self.run_cli(["off"])
        self.assertEqual((code, out, err), (0, "powered off (0x04)\n", ""))
        self.assertEqual(self.writes(), [("d6", "0x04")])
        self.assertEqual(len(self.runner.calls("setvcp")), 1)

    def test_off_already_set(self) -> None:
        self.power_reads(VCP_POWER_OFF)
        code, out, _ = self.run_cli(["off"])
        self.assertEqual((code, out), (0, "already off (0x04)\n"))
        self.assertEqual(self.writes(), [])

    def test_off_unverified(self) -> None:
        self.power_reads(VCP_POWER, result(rc=-1, timed_out=True))
        code, out, _ = self.run_cli(["off"])
        self.assertEqual(
            (code, out), (0, "powered off (0x04); sent, not verified\n")
        )
        self.assertEqual(self.writes(), [("d6", "0x04")])

    def test_off_indeterminate_with_a_readable_reply(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_ON)
        code, out, _ = self.run_cli(["off"])
        self.assertEqual(code, 10)
        self.assertEqual(
            out,
            "write sent; monitor shows On (0x01), could not verify Off (0x04)\n",
        )

    def test_off_indeterminate_without_a_readable_reply(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_ERR)
        code, out, _ = self.run_cli(["off"])
        self.assertEqual((code, out), (10, "write sent; could not verify power mode\n"))

    def test_standby_verified(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_STANDBY)
        code, out, _ = self.run_cli(["off", "--standby"])
        self.assertEqual((code, out), (0, "on standby (0x02)\n"))
        self.assertEqual(self.writes(), [("d6", "0x02")])

    def test_standby_already_set(self) -> None:
        self.power_reads(VCP_POWER_STANDBY)
        code, out, _ = self.run_cli(["off", "--standby"])
        self.assertEqual((code, out), (0, "already on standby (0x02)\n"))
        self.assertEqual(self.writes(), [])

    def test_standby_rejected(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_ON, VCP_POWER_ON)
        code, out, _ = self.run_cli(["off", "--standby"])
        self.assertEqual(code, 9)
        self.assertEqual(
            out, "monitor shows On (0x01), requested Standby (0x02)\n"
        )
        self.assertEqual(self.writes(), [("d6", "0x02")])

    def test_standby_indeterminate(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_ON, result(rc=-1, timed_out=True))
        code, out, _ = self.run_cli(["off", "--standby"])
        self.assertEqual((code, out), (10, "write sent; could not verify power mode\n"))

    def test_refused_write_is_exit_eight_with_no_stdout(self) -> None:
        self.power_reads(VCP_POWER)
        self.power_write(rc=1, stderr="Unsupported operation\n")
        code, out, err = self.run_cli(["off"])
        self.assertEqual((code, out), (8, ""))
        self.assertIn("monitorctl: ", err)
        self.assertEqual(self.writes(), [("d6", "0x04")])
        self.assertEqual(len(self.runner.calls("getvcp")), 1, "no read-back")

    def test_refused_standby_write_is_exit_eight_with_no_stdout(self) -> None:
        self.power_reads(VCP_POWER)
        self.power_write(rc=1, stderr="Unsupported operation\n")
        code, out, err = self.run_cli(["off", "--standby"])
        self.assertEqual((code, out), (8, ""))
        self.assertIn("monitorctl: ", err)
        self.assertEqual(self.writes(), [("d6", "0x02")])
        self.assertEqual(len(self.runner.calls("getvcp")), 1, "no read-back")

    def test_unsupported_pre_read_is_exit_eight_with_no_stdout(self) -> None:
        self.power_reads(VCP_POWER_ERR)
        code, out, err = self.run_cli(["off"])
        self.assertEqual((code, out), (8, ""))
        self.assertIn("VCP 0xd6", err)
        self.assertEqual(self.writes(), [])

    def test_a_second_off_with_no_resolve_is_exit_three(self) -> None:
        self.runner.detect_text = DETECT_EMPTY
        code, out, err = self.run_cli(["off"])
        self.assertEqual((code, out), (3, ""))
        self.assertIn("monitorctl: ", err)
        self.assertEqual(self.writes(), [])

    def test_off_writes_d6_0x04_once(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_OFF)
        self.run_cli(["off"])
        self.assertEqual(self.writes(), [("d6", "0x04")])

    def test_standby_writes_d6_0x02_once(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_STANDBY)
        self.run_cli(["off", "--standby"])
        self.assertEqual(self.writes(), [("d6", "0x02")])


class PowerJsonTest(CliTest):
    """T-6009, REQ-PWR-009: the `power` object for every Off outcome."""

    def power_reads(self, *reads) -> None:
        self.runner.script(
            "getvcp",
            *[
                result(stdout=read) if isinstance(read, str) else read
                for read in reads
            ],
        )

    def assert_off_envelope(self, payload: dict, outcome: str) -> None:
        self.assertEqual(payload["command"], "off")
        self.assertEqual(payload["outcome"], outcome)
        self.assertIsNone(payload["requested"])
        self.assertIsNone(payload["previous"])
        self.assertIsNone(payload["observed"])

    def test_off_verified(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_OFF)
        code, payload, _ = self.run_json(["off", "--json"])
        self.assertEqual(code, 0)
        self.assert_schema(payload)
        self.assert_off_envelope(payload, "success")
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["changed"])
        self.assertEqual(
            payload["power"],
            {
                "requested": {"name": "off", "vcp": 4},
                "previous": {"name": "on", "vcp": 1},
                "observed": {"name": "off", "vcp": 4},
                "verified": True,
            },
        )
        self.assertIsNone(payload["error"])

    def test_off_unverified(self) -> None:
        self.power_reads(VCP_POWER, result(rc=-1, timed_out=True))
        code, payload, _ = self.run_json(["off", "--json"])
        self.assertEqual(code, 0)
        self.assert_schema(payload)
        self.assert_off_envelope(payload, "success")
        self.assertTrue(payload["changed"])
        self.assertEqual(
            payload["power"],
            {
                "requested": {"name": "off", "vcp": 4},
                "previous": {"name": "on", "vcp": 1},
                "observed": None,
                "verified": False,
            },
        )
        self.assertIsNone(payload["error"])

    def test_off_noop_records_the_pre_read(self) -> None:
        self.power_reads(VCP_POWER_OFF)
        code, payload, _ = self.run_json(["off", "--json"])
        self.assertEqual(code, 0)
        self.assert_schema(payload)
        self.assert_off_envelope(payload, "noop")
        self.assertFalse(payload["changed"])
        self.assertEqual(
            payload["power"],
            {
                "requested": {"name": "off", "vcp": 4},
                "previous": {"name": "off", "vcp": 4},
                "observed": {"name": "off", "vcp": 4},
                "verified": True,
            },
        )
        self.assertIsNone(payload["error"])
        self.assertEqual(self.runner.calls("setvcp"), [])

    def test_standby_noop_records_the_pre_read(self) -> None:
        self.power_reads(VCP_POWER_STANDBY)
        code, payload, _ = self.run_json(["off", "--standby", "--json"])
        self.assertEqual(code, 0)
        self.assert_schema(payload)
        self.assert_off_envelope(payload, "noop")
        self.assertFalse(payload["changed"])
        self.assertEqual(
            payload["power"],
            {
                "requested": {"name": "standby", "vcp": 2},
                "previous": {"name": "standby", "vcp": 2},
                "observed": {"name": "standby", "vcp": 2},
                "verified": True,
            },
        )
        self.assertIsNone(payload["error"])

    def test_off_indeterminate_with_an_observed_mode(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_ON)
        code, payload, _ = self.run_json(["off", "--json"])
        self.assertEqual(code, 10)
        self.assert_schema(payload)
        self.assert_off_envelope(payload, "indeterminate")
        self.assertFalse(payload["changed"])
        self.assertEqual(payload["power"]["observed"], {"name": "on", "vcp": 1})
        self.assertFalse(payload["power"]["verified"])
        self.assertEqual(payload["error"]["code"], "verify_failed")
        self.assertIn("On", payload["error"]["message"])

    def test_off_indeterminate_without_an_observed_mode(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_ERR)
        code, payload, _ = self.run_json(["off", "--json"])
        self.assertEqual(code, 10)
        self.assert_schema(payload)
        self.assert_off_envelope(payload, "indeterminate")
        self.assertIsNone(payload["power"]["observed"])
        self.assertFalse(payload["power"]["verified"])
        self.assertEqual(payload["error"]["code"], "verify_failed")
        self.assertEqual(payload["error"]["message"], "power mode not verified")

    def test_every_observed_mode_name(self) -> None:
        table = (
            (VCP_POWER_ON, "on", 1),
            (VCP_POWER_STANDBY, "standby", 2),
            (VCP_POWER_SUSPEND, "suspend", 3),
            (VCP_POWER_OFF_SOFT, "off_soft", 5),
            (VCP_POWER_UNKNOWN, "unknown", 7),
        )
        for output, name, vcp in table:
            with self.subTest(name=name):
                self.setUp()
                self.power_reads(VCP_POWER_ON, output)
                code, payload, _ = self.run_json(["off", "--json"])
                self.assertEqual(code, 10)
                self.assert_schema(payload)
                self.assertEqual(
                    payload["power"]["observed"], {"name": name, "vcp": vcp}
                )

    def test_standby_rejected(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_ON, VCP_POWER_ON)
        code, payload, _ = self.run_json(["off", "--standby", "--json"])
        self.assertEqual(code, 9)
        self.assert_schema(payload)
        self.assertEqual(payload["outcome"], "rejected")
        self.assertFalse(payload["changed"])
        self.assertEqual(payload["power"]["observed"], {"name": "on", "vcp": 1})
        self.assertEqual(payload["error"]["code"], "rejected")
        self.assertIn("Standby", payload["error"]["message"])

    def test_standby_indeterminate(self) -> None:
        self.power_reads(VCP_POWER, VCP_POWER_ON, result(rc=-1, timed_out=True))
        code, payload, _ = self.run_json(["off", "--standby", "--json"])
        self.assertEqual(code, 10)
        self.assert_schema(payload)
        self.assertEqual(payload["outcome"], "indeterminate")
        self.assertEqual(payload["power"]["observed"], {"name": "on", "vcp": 1})
        self.assertEqual(payload["error"]["code"], "verify_failed")

    def test_a_failure_before_the_write_keeps_the_requested_mode(self) -> None:
        self.power_reads(VCP_POWER_ERR)
        code, payload, _ = self.run_json(["off", "--json"])
        self.assertEqual((code, payload["error"]["code"]), (8, "unsupported"))
        self.assert_schema(payload)
        self.assert_off_envelope(payload, "error")
        self.assertFalse(payload["changed"])
        self.assertEqual(
            payload["power"],
            {
                "requested": {"name": "off", "vcp": 4},
                "previous": None,
                "observed": None,
                "verified": False,
            },
        )

    def test_a_standby_failure_before_the_write_keeps_its_requested_mode(self) -> None:
        self.power_reads(VCP_POWER_ERR)
        code, payload, _ = self.run_json(["off", "--standby", "--json"])
        self.assertEqual((code, payload["error"]["code"]), (8, "unsupported"))
        self.assertEqual(payload["power"]["requested"], {"name": "standby", "vcp": 2})
        self.assertFalse(payload["power"]["verified"])

    def test_a_refused_write_is_ddc_failed(self) -> None:
        self.power_reads(VCP_POWER)
        self.runner.script("setvcp", result(rc=1, stderr="refused\n"))
        code, payload, _ = self.run_json(["off", "--json"])
        self.assertEqual((code, payload["error"]["code"]), (8, "ddc_failed"))
        self.assert_schema(payload)
        self.assertEqual(payload["power"]["requested"], {"name": "off", "vcp": 4})
        self.assertIsNone(payload["power"]["previous"])
        self.assertFalse(payload["changed"])


class PowerUsageTest(CliTest):
    """T-6011, T-6020, REQ-PWR-008: `--standby` is not a global flag."""

    def test_off_takes_no_positional_argument(self) -> None:
        for argv in (["off", "dp"], ["off", "--standby", "extra"]):
            with self.subTest(argv=argv):
                self.setUp()
                code, out, err = self.run_cli(argv)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err)
                self.assertNotIn(ESCAPE, err)
                self.assertEqual(self.runner.record, [])

    def test_standby_outside_off_is_a_usage_error(self) -> None:
        for argv in (
            ["status", "--standby"],
            ["switch", "--standby", "tb"],
            ["tui", "--standby"],
        ):
            with self.subTest(argv=argv):
                self.setUp()
                code, out, err = self.run_cli(argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("standby", err)
                self.assertEqual(self.runner.record, [])

    def test_bare_standby_on_a_tty_never_starts_the_tui(self) -> None:
        stdin, stdout, stderr = FakeTTY(), FakeTTY(), io.StringIO()
        with mock.patch.object(cli.tui, "run", return_value=0) as run:
            with mock.patch("sys.stdin", stdin), mock.patch("sys.stdout", stdout):
                with mock.patch("sys.stderr", stderr):
                    code = cli.main(
                        ["--standby"],
                        runner=self.runner,
                        clock=self.clock.time,
                        sleep=self.clock.sleep,
                        lock_path=self.lock_path,
                    )
        self.assertEqual(code, 2)
        self.assertEqual(run.call_count, 0)
        self.assertEqual(stdout.written, [])
        self.assertEqual(self.runner.record, [])

    def test_standby_json_usage_has_no_stdout(self) -> None:
        code, out, _ = self.run_cli(["--standby", "--json"])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(self.runner.record, [])

    def test_help_names_the_power_surface(self) -> None:
        out = self.run_cli(["--help"])[1]
        self.assertIn("off [--standby]", out)
        self.assertIn("--standby", out)
        self.assertIn("power the panel off", out)

    def test_there_is_no_on_command(self) -> None:
        """REQ-PWR-012: there is no wake command."""
        code, out, err = self.run_cli(["on"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("unknown command", err)
        self.assertEqual(self.runner.record, [])
        self.assertNotIn("monitorctl on", self.run_cli(["--help"])[1])


class PowerFailureTest(CliTest):
    """T-1032, T-6010, REQ-PWR-007: `off` keeps every typed pre-write exit."""

    def test_every_pre_write_and_write_failure_row(self) -> None:
        cases = (
            (
                "monitor_not_found",
                3,
                True,
                False,
                lambda: setattr(self.runner, "detect_text", DETECT_EMPTY),
            ),
            (
                "ddc_timeout",
                8,
                True,
                False,
                lambda: self.runner.script("detect", result(rc=-1, timed_out=True)),
            ),
            (
                "ambiguous",
                4,
                True,
                False,
                lambda: setattr(self.runner, "detect_text", DETECT_DUPLICATE),
            ),
            (
                "ddcutil_missing",
                5,
                True,
                False,
                lambda: setattr(self.runner, "raises", True),
            ),
            (
                "ddcutil_version",
                5,
                True,
                False,
                lambda: setattr(self.runner, "version", VERSION_4X),
            ),
            (
                "permission_denied",
                6,
                True,
                False,
                lambda: self.runner.script("detect", result(rc=1, stderr=ACCESS_ERROR)),
            ),
            (
                "ddc_timeout",
                8,
                True,
                False,
                lambda: self.runner.script("getvcp", result(rc=-1, timed_out=True)),
            ),
            (
                "unresponsive",
                8,
                True,
                False,
                lambda: self.runner.script("getvcp", result(stdout="nonsense\n")),
            ),
            (
                "ddc_failed",
                8,
                True,
                False,
                lambda: self.runner.script(
                    "getvcp", result(rc=1, stdout=DETECT_NOT_FOUND)
                ),
            ),
            (
                "ddc_failed",
                8,
                True,
                False,
                lambda: self.runner.script(
                    "getvcp", result(rc=1, stderr="Unsupported operation\n")
                ),
            ),
            (
                "monitor_not_found",
                3,
                True,
                False,
                lambda: self.runner.script("getvcp", result(stdout=DETECT_EMPTY)),
            ),
            (
                "unsupported",
                8,
                True,
                False,
                lambda: self.runner.script("getvcp", result(stdout=VCP_POWER_ERR)),
            ),
            (
                "permission_denied",
                6,
                True,
                False,
                lambda: self.runner.script("getvcp", result(rc=1, stderr=ACCESS_ERROR)),
            ),
            (
                "busy",
                7,
                True,
                False,
                lambda: self.runner.script(
                    "getvcp", result(rc=1, stderr=FLOCK_ERROR, stdout=DETECT_NOT_FOUND)
                ),
            ),
            ("busy", 7, True, True, lambda: None),
            (
                "permission_denied",
                6,
                False,
                False,
                lambda: (
                    self.runner.script("getvcp", result(stdout=VCP_POWER)),
                    self.runner.script("setvcp", result(rc=1, stderr=ACCESS_ERROR)),
                ),
            ),
            (
                "busy",
                7,
                False,
                False,
                lambda: (
                    self.runner.script("getvcp", result(stdout=VCP_POWER)),
                    self.runner.script(
                        "setvcp",
                        result(rc=1, stderr=FLOCK_ERROR, stdout=DETECT_NOT_FOUND),
                    ),
                ),
            ),
            (
                "ddc_failed",
                8,
                False,
                False,
                lambda: (
                    self.runner.script("getvcp", result(stdout=VCP_POWER)),
                    self.runner.script(
                        "setvcp", result(rc=1, stderr="Unsupported operation\n")
                    ),
                ),
            ),
        )
        for name, expected_exit, pre_write, locked, setup in cases:
            with self.subTest(code=name, pre_write=pre_write, locked=locked):
                self.setUp()
                setup()
                argv = ["off", "--json"]
                if locked:
                    self.hold_lock()
                    argv += ["--lock-timeout", "0"]
                code, payload, _ = self.run_json(argv)
                self.assertEqual(code, expected_exit)
                self.assert_schema(payload)
                self.assertEqual(payload["outcome"], "error")
                self.assertEqual(payload["error"]["code"], name)
                self.assertFalse(payload["changed"])
                self.assertEqual(
                    payload["power"]["requested"], {"name": "off", "vcp": 4}
                )
                self.assertIsNone(payload["power"]["previous"])
                self.assertIsNone(payload["power"]["observed"])
                self.assertFalse(payload["power"]["verified"])
                if pre_write:
                    self.assertEqual(self.runner.calls("setvcp"), [])

    def test_an_unexpected_exception_is_internal(self) -> None:
        def explode(argv, timeout):
            raise RuntimeError("unexpected")

        code, payload, err = self.run_json(["off", "--json"], runner=explode)
        self.assertEqual((code, payload["error"]["code"]), (8, "internal"))
        self.assertEqual(payload["power"]["requested"], {"name": "off", "vcp": 4})
        self.assertIn("unexpected", err)


class ExitCodeTableTest(CliTest):
    def test_every_row(self) -> None:
        cases = [
            ("monitor_not_found", 3, lambda: self.runner.__setattr__("detect_text", DETECT_EMPTY)),
            ("ambiguous", 4, lambda: self.runner.__setattr__("detect_text", DETECT_DUPLICATE)),
            ("ddcutil_missing", 5, lambda: self.runner.__setattr__("raises", True)),
            ("ddcutil_version", 5, lambda: self.runner.__setattr__("version", VERSION_4X)),
            (
                "permission_denied",
                6,
                lambda: self.runner.script("detect", result(rc=1, stderr=ACCESS_ERROR)),
            ),
            ("busy", 7, self.hold_lock),
            (
                "ddc_timeout",
                8,
                lambda: self.runner.script("detect", result(rc=-1, timed_out=True)),
            ),
            (
                "unresponsive",
                8,
                lambda: self.runner.script("getvcp", result(stdout="nonsense\n")),
            ),
            (
                "ddc_failed",
                8,
                lambda: self.runner.script("getvcp", result(rc=1, stderr="Display not found\n")),
            ),
            ("internal", 8, lambda: self.runner.script("getvcp", result(rc=1, stderr="x"))),
        ]
        for name, expected_exit, setup in cases:
            with self.subTest(code=name):
                self.setUp()
                setup()
                argv = ["detect", "--json"] if name in {
                    "monitor_not_found",
                    "ambiguous",
                    "ddcutil_missing",
                    "ddcutil_version",
                    "permission_denied",
                    "ddc_timeout",
                } else ["status", "--json"]
                if name == "busy":
                    argv = ["status", "--json", "--lock-timeout", "0"]
                code, payload, _ = self.run_json(argv)
                self.assertEqual(code, expected_exit)
                self.assertEqual(set(payload), TOP_KEYS)
                self.assertIn(
                    payload["outcome"],
                    {"success", "noop", "rejected", "indeterminate", "error"},
                )
                if name == "internal":
                    continue
                self.assertEqual(payload["error"]["code"], name)

    def test_internal_exception(self) -> None:
        def explode(argv, timeout):
            raise RuntimeError("unexpected")

        code, payload, err = self.run_json(["status", "--json"], runner=explode)
        self.assertEqual((code, payload["error"]["code"]), (8, "internal"))
        self.assertIn("unexpected", err)


class ClassifyTest(unittest.TestCase):
    def test_every_typed_failure(self) -> None:
        table = [
            (MonitorNotFoundError("x"), 3, "monitor_not_found"),
            (AmbiguousMonitorError("x"), 4, "ambiguous"),
            (DdcMissingError(), 5, "ddcutil_missing"),
            (DdcVersionError(), 5, "ddcutil_version"),
            (DdcAccessError(), 6, "permission_denied"),
            (DdcBusyError(), 7, "busy"),
            (DdcTimeoutError(), 8, "ddc_timeout"),
            (DdcUnparseableError(), 8, "unresponsive"),
            (DdcCommandError("x", raw="raw text"), 8, "ddc_failed"),
            (RuntimeError("x"), 8, "internal"),
        ]
        for failure, expected_exit, expected_code in table:
            with self.subTest(code=expected_code):
                exit_code, code, message, _ = cli._classify(failure)
                self.assertEqual((exit_code, code), (expected_exit, expected_code))
                self.assertTrue(message)


class HelpTest(CliTest):
    def test_help_and_version_touch_no_device(self) -> None:
        def explode(argv, timeout):
            raise AssertionError("the runner must not be called")

        for argv in (["--help"], ["--version"], ["-h"]):
            with self.subTest(argv=argv):
                code, out, err = self.run_cli(argv, runner=explode)
                self.assertEqual(code, 0)
                self.assertTrue(out)
                self.assertEqual(err, "")

    def test_version_text(self) -> None:
        self.assertEqual(self.run_cli(["--version"])[1].strip(), "monitorctl 0.1.0")

    def test_help_lists_the_surface(self) -> None:
        out = self.run_cli(["--help"])[1]
        for token in ("switch <input>", "status", "info", "detect", "exit codes"):
            self.assertIn(token, out)
        self.assertIn("set <feature> <value>", out)
        self.assertIn("brightness (0x10)", out)
        self.assertNotIn("--bus", out)


class UsageTest(CliTest):
    def test_no_arguments_outside_a_tty(self) -> None:
        code, out, err = self.run_cli([])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("usage", err)
        self.assertEqual(self.runner.record, [])

    def test_unknown_command(self) -> None:
        code, out, err = self.run_cli(["bogus"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("unknown command", err)

    def test_unknown_input(self) -> None:
        code, out, err = self.run_cli(["switch", "display"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("dp (0x0f)", err)
        self.assertIn("hdmi (0x11)", err)
        self.assertIn("tb (0x19)", err)
        self.assertEqual(self.runner.record, [])

    def test_switch_without_an_input(self) -> None:
        code, out, err = self.run_cli(["switch"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("dp (0x0f)", err)

    def test_bad_numeric_flags(self) -> None:
        for argv in (
            ["--budget", "0", "status"],
            ["--budget", "-1", "status"],
            ["--budget", "abc", "status"],
            ["--lock-timeout", "-1", "status"],
            ["--poll-interval", "0", "tui"],
        ):
            with self.subTest(argv=argv):
                code, out, _ = self.run_cli(argv)
                self.assertEqual((code, out), (2, ""))
                self.assertEqual(self.runner.record, [])


class RemedyTest(CliTest):
    def remedy_for(self, argv, setup) -> str:
        self.setUp()
        setup()
        _, _, err = self.run_cli(argv)
        return err

    def test_remedies_are_distinct(self) -> None:
        missing = self.remedy_for(
            ["status"], lambda: self.runner.__setattr__("raises", True)
        )
        version = self.remedy_for(
            ["status"], lambda: self.runner.__setattr__("version", VERSION_4X)
        )
        access = self.remedy_for(
            ["detect"], lambda: self.runner.script("detect", result(rc=1, stderr=ACCESS_ERROR))
        )
        timeout = self.remedy_for(
            ["detect"], lambda: self.runner.script("detect", result(rc=-1, timed_out=True))
        )
        unresponsive = self.remedy_for(
            ["status"], lambda: self.runner.script("getvcp", result(stdout="?"))
        )
        remedies = [missing, version, access, timeout, unresponsive]
        for text in remedies:
            self.assertGreaterEqual(len(text.splitlines()), 2, text)
        self.assertEqual(len({text.splitlines()[-1] for text in remedies}), 5)

    def test_missing_binary_names_install(self) -> None:
        self.runner.raises = True
        text = self.run_cli(["status"])[2]
        self.assertIn("install", text)

    def test_permission_names_the_group(self) -> None:
        self.runner.script("detect", result(rc=1, stderr=ACCESS_ERROR))
        text = self.run_cli(["detect"])[2]
        self.assertIn("i2c", text)


class TuiDelegationTest(CliTest):
    def test_no_arguments_on_a_tty_starts_the_tui(self) -> None:
        stdin, stdout = FakeTTY(), FakeTTY()
        with mock.patch.object(cli.tui, "run", return_value=0) as run:
            with mock.patch("sys.stdin", stdin), mock.patch("sys.stdout", stdout):
                code = cli.main(
                    [],
                    runner=self.runner,
                    clock=self.clock.time,
                    sleep=self.clock.sleep,
                    lock_path=self.lock_path,
                )
        self.assertEqual(code, 0)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(self.runner.record, [])

    def test_tui_on_a_pipe_is_a_usage_error(self) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("")), mock.patch("sys.stdout", stdout):
            with mock.patch("sys.stderr", stderr):
                code = cli.main(["tui"])
        self.assertEqual((code, stdout.getvalue()), (2, ""))
        self.assertIn("terminal", stderr.getvalue())


class EscapeTest(CliTest):
    def test_no_ansi_anywhere(self) -> None:
        self.runner.script("getvcp", result(stdout=VCP_DP), result(stdout=VCP_TB))
        cases = [
            ["status"],
            ["status", "--json"],
            ["info"],
            ["info", "--json"],
            ["set", "brightness", "40"],
            ["set", "brightness", "40", "--json"],
            ["switch", "tb"],
            ["switch", "tb", "--json"],
            ["detect"],
            ["detect", "--json"],
            ["--help"],
            ["--version"],
            ["nonsense"],
            ["switch", "display"],
            ["set", "colour", "40"],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                _, out, err = self.run_cli(argv)
                self.assertNotIn(ESCAPE, out)
                self.assertNotIn(ESCAPE, err)


class SourceRuleTest(unittest.TestCase):
    def test_no_bus_literal(self) -> None:
        for path in SRC.glob("*.py"):
            with self.subTest(path=path.name):
                self.assertIsNone(BUS_LITERAL.search(path.read_text(encoding="utf-8")))

    def test_no_bus_flag_in_help(self) -> None:
        self.assertNotIn("--bus", cli.HELP_TEXT)

    def test_only_ddc_builds_a_setvcp_argv(self) -> None:
        for path in SRC.glob("*.py"):
            if path.name == "ddc.py":
                continue
            with self.subTest(path=path.name):
                self.assertNotIn("setvcp", path.read_text(encoding="utf-8"))

    def test_pyproject_contract(self) -> None:
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('requires-python = ">=3.10"', text)
        self.assertIn("dependencies = []", text)
        self.assertIn('monitorctl = "monitorctl.cli:main"', text)

    def test_only_stdlib_imports(self) -> None:
        stdlib = set(sys.stdlib_module_names)
        for path in SRC.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [(node.module or "").split(".")[0]]
                else:
                    continue
                for name in names:
                    self.assertTrue(
                        name in stdlib or name == "monitorctl",
                        f"{path.name} imports {name}",
                    )

    def test_sources_compile(self) -> None:
        self.assertTrue(compileall.compile_dir(str(SRC), quiet=1))


if __name__ == "__main__":
    unittest.main()
