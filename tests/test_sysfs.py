"""T-3001..T-3004: panel EDID and link facts read from a sysfs tree."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from monitorctl.sysfs import EDID_SIZE, Sysfs
from monitorctl.types import MonitorInfo
from tests.fixtures import EDID_256, make_sysfs_tree

MONITOR = MonitorInfo("DEL", "DELL U2725QE", "6GBQPF4", 5, "card1-DP-1")
PANEL_FIELDS = ("manufacturer", "product", "made", "edid", "size")
LINK_FIELDS = ("status", "dpms", "preferred")


class TreeTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.sysfs = Sysfs(self.root)

    def build(self, **kwargs) -> Sysfs:
        make_sysfs_tree(self.root, **kwargs)
        return self.sysfs


class PanelTest(TreeTest):
    def test_edid_fields_from_the_recorded_edid(self) -> None:
        sysfs = self.build()
        panel = sysfs.panel(MONITOR)
        self.assertIsNotNone(panel)
        self.assertEqual(panel.manufacturer, "DEL")
        self.assertEqual(panel.product, "0x4363")
        self.assertEqual(panel.made, "2026, week 11")
        self.assertEqual(panel.edid, "1.4")
        self.assertEqual(panel.size, "60 x 34")

    def test_edid_is_one_read_of_256_bytes(self) -> None:
        sysfs = self.build()
        with mock.patch("monitorctl.sysfs.os.read", wraps=os.read) as read:
            sysfs.panel(MONITOR)
        read.assert_called_once()
        self.assertEqual(read.call_args[0][1], EDID_SIZE)


class LinkTest(TreeTest):
    def test_link_fields(self) -> None:
        sysfs = self.build()
        link = sysfs.link(MONITOR)
        self.assertEqual(link.status, "connected")
        self.assertEqual(link.dpms, "On")
        self.assertEqual(link.preferred, "3840x2160")

    def test_connector_comes_from_the_monitor(self) -> None:
        make_sysfs_tree(self.root, connector="card0-HDMI-A-2", modes="1920x1080\n")
        monitor = MonitorInfo("DEL", "DELL U2725QE", "6GBQPF4", 9, "card0-HDMI-A-2")
        self.assertEqual(self.sysfs.link(monitor).preferred, "1920x1080")


class MissingDataTest(TreeTest):
    def test_missing_files_yield_none_fields(self) -> None:
        sysfs = self.build(edid=None, status=None, dpms=None, modes=None)
        panel = sysfs.panel(MONITOR)
        link = sysfs.link(MONITOR)
        for field in PANEL_FIELDS:
            self.assertIsNone(getattr(panel, field), field)
        for field in LINK_FIELDS:
            self.assertIsNone(getattr(link, field), field)

    def test_short_edid_yields_none_fields(self) -> None:
        sysfs = self.build(edid=EDID_256[:128])
        panel = sysfs.panel(MONITOR)
        for field in PANEL_FIELDS:
            self.assertIsNone(getattr(panel, field), field)

    def test_empty_file_is_not_a_value(self) -> None:
        sysfs = self.build(status="", dpms="   \n", modes="")
        link = sysfs.link(MONITOR)
        self.assertIsNone(link.status)
        self.assertIsNone(link.dpms)
        self.assertIsNone(link.preferred)

    def test_absent_directory_never_raises(self) -> None:
        monitor = MonitorInfo("DEL", "DELL U2725QE", "6GBQPF4", 5, "card9-DP-9")
        self.assertIsNotNone(self.sysfs.panel(monitor))
        self.assertIsNotNone(self.sysfs.link(monitor))


class IsolationTest(TreeTest):
    def test_no_subprocess_is_started(self) -> None:
        sysfs = self.build()
        with mock.patch("subprocess.run", side_effect=AssertionError("no subprocess")):
            sysfs.panel(MONITOR)
            sysfs.link(MONITOR)


if __name__ == "__main__":
    unittest.main()
