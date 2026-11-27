"""Read host-side display facts from sysfs. No process, no DDC, no rendering."""

from __future__ import annotations

import os
from pathlib import Path

from monitorctl.types import LinkInfo, MonitorInfo, PanelInfo

SYSFS_ROOT = Path("/sys")
DRM_DIR = Path("class") / "drm"
EDID_NAME = "edid"
STATUS_NAME = "status"
DPMS_NAME = "dpms"
MODES_NAME = "modes"

# The edid attribute reports size 0, so a read of exactly one EDID is requested.
EDID_SIZE = 256

MANUFACTURER_OFFSET = 8
PRODUCT_OFFSET = 10
WEEK_OFFSET = 16
YEAR_OFFSET = 17
EDID_VERSION_OFFSET = 18
SIZE_OFFSET = 21

YEAR_BASE = 1990
MANUFACTURER_BASE = ord("A") - 1
MANUFACTURER_MASK = 0x1F
MANUFACTURER_SHIFTS = (10, 5, 0)
HIGH_BYTE_SHIFT = 8
PRODUCT_WIDTH = 4


class Sysfs:
    """Read the panel EDID and the link attributes for one connector."""

    def __init__(self, root: Path = SYSFS_ROOT) -> None:
        self._root = Path(root)

    def panel(self, monitor: MonitorInfo) -> PanelInfo | None:
        data = self._read_edid(monitor.connector)
        if data is None or len(data) != EDID_SIZE:
            return PanelInfo()
        return PanelInfo(
            manufacturer=_manufacturer(data),
            product=_product(data),
            made=_made(data),
            edid=_edid_version(data),
            size=_size(data),
        )

    def link(self, monitor: MonitorInfo) -> LinkInfo:
        directory = self._root / DRM_DIR / monitor.connector
        return LinkInfo(
            status=_first_line(directory / STATUS_NAME),
            dpms=_first_line(directory / DPMS_NAME),
            preferred=_first_line(directory / MODES_NAME),
        )

    def _read_edid(self, connector: str) -> bytes | None:
        path = self._root / DRM_DIR / connector / EDID_NAME
        try:
            descriptor = os.open(path, os.O_RDONLY)
        except OSError:
            return None
        try:
            return os.read(descriptor, EDID_SIZE)
        except OSError:
            return None
        finally:
            os.close(descriptor)


def _first_line(path: Path) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return None


def _manufacturer(data: bytes) -> str | None:
    word = (data[MANUFACTURER_OFFSET] << HIGH_BYTE_SHIFT) | data[
        MANUFACTURER_OFFSET + 1
    ]
    letters = []
    for shift in MANUFACTURER_SHIFTS:
        code = (word >> shift) & MANUFACTURER_MASK
        if code == 0:
            return None
        letters.append(chr(MANUFACTURER_BASE + code))
    return "".join(letters)


def _product(data: bytes) -> str:
    low = data[PRODUCT_OFFSET]
    high = data[PRODUCT_OFFSET + 1]
    product = (high << HIGH_BYTE_SHIFT) | low
    return f"0x{product:0{PRODUCT_WIDTH}x}"


def _made(data: bytes) -> str:
    week = data[WEEK_OFFSET]
    year = data[YEAR_OFFSET] + YEAR_BASE
    return f"{year}, week {week}"


def _edid_version(data: bytes) -> str:
    return f"{data[EDID_VERSION_OFFSET]}.{data[EDID_VERSION_OFFSET + 1]}"


def _size(data: bytes) -> str:
    return f"{data[SIZE_OFFSET]} x {data[SIZE_OFFSET + 1]}"
