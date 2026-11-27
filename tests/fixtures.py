"""Recorded ddcutil output, a real EDID sample, and the fake sysfs tree builder."""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from pathlib import Path

from monitorctl.types import (
    FeatureSample,
    InfoData,
    LinkInfo,
    MonitorInfo,
    PanelInfo,
    ProcResult,
)

VERSION_3X = "ddcutil 3.0.2\nCopyright (C) 2015-2026 Sanford Rockowitz\n"
VERSION_4X = "ddcutil 4.0.0\n"
VERSION_UNPARSEABLE = "ddcutil version unknown\n"

DETECT_ONE = """Display 1
   I2C bus:          /dev/i2c-5
   DRM connector:    card1-DP-1
   drm_connector_id: 828
   Monitor:          DEL:DELL U2725QE:6GBQPF4
"""

DETECT_SECOND = """Display 2
   I2C bus:          /dev/i2c-9
   DRM connector:    card1-HDMI-A-1
   drm_connector_id: 900
   Monitor:          DEL:DELL P2419H:8H2XK33
"""

DETECT_JUNK = """Display 3
   I2C bus:          /dev/i2c-7
   DRM connector:    card2-HDMI-A-1
"""

DETECT_DUPLICATE = """Display 1
   I2C bus:          /dev/i2c-5
   DRM connector:    card1-DP-1
   Monitor:          DEL:DELL U2725QE:6GBQPF4

Display 2
   I2C bus:          /dev/i2c-6
   DRM connector:    card1-DP-2
   Monitor:          DEL:DELL U2725QE:6GBQPF4
"""

DETECT_WRONG_MODEL = """Display 1
   I2C bus:          /dev/i2c-5
   DRM connector:    card1-DP-1
   Monitor:          DEL:DELL P2419H:6GBQPF4
"""

DETECT_EMPTY = "No displays found.\n"
DETECT_NOT_FOUND = "Display not found\n"
FLOCK_ERROR = "flock() for /dev/i2c-5 failed\nDisplay not found\n"
ACCESS_ERROR = "Error: Permission denied opening /dev/i2c-5\n"

UNPARSEABLE_VCP = "Invalid value (sl=0x19)\n"

VCP_DP = "VCP 60 SNC x0f\n"
VCP_HDMI = "VCP 60 SNC x11\n"
VCP_TB = "VCP 60 SNC x19\n"
VCP_DUPLICATED_DP = "VCP 60 SNC x0f0f\n"
VCP_DUPLICATED_TB = "VCP 60 SNC x1919\n"
VCP_UNKNOWN = "VCP 60 SNC x12\n"
VCP_ERR = "VCP 99 ERR\n"

VCP_BRIGHTNESS = "VCP 10 C 14 100\n"
VCP_CONTRAST = "VCP 12 C 75 100\n"
VCP_VOLUME = "VCP 62 C 50 100\n"
VCP_POWER = "VCP D6 SNC x01\n"
VCP_POWER_ON = VCP_POWER
VCP_POWER_STANDBY = "VCP D6 SNC x02\n"
VCP_POWER_SUSPEND = "VCP D6 SNC x03\n"
VCP_POWER_OFF = "VCP D6 SNC x04\n"
VCP_POWER_OFF_SOFT = "VCP D6 SNC x05\n"
VCP_POWER_UNKNOWN = "VCP D6 SNC x07\n"
VCP_POWER_ERR = "VCP D6 ERR\n"
VCP_FEATURE_ERR = "VCP 62 ERR\n"

FEATURE_READS = {
    "10": VCP_BRIGHTNESS,
    "12": VCP_CONTRAST,
    "62": VCP_VOLUME,
    "d6": VCP_POWER,
}

CAPABILITY_FEATURE_COUNT = 44
CAPABILITIES = (
    "Unparsed capabilities string: (prot(monitor)type(lcd)mccs_ver(2.1))\n"
    "MCCS version: 2.1\n"
    "VCP Features:\n"
    + "".join(
        f"   Feature: {code:02X} (sample feature)\n"
        for code in range(0x02, 0x02 + CAPABILITY_FEATURE_COUNT)
    )
)

# Read from /sys/class/drm/card1-DP-1/edid with one os.read() of 256 bytes.
EDID_SIZE = 256
EDID_256 = bytes.fromhex(
    "00ffffffffffff0010ac63434c4b3441"
    "0b240104b53c22783b20f5ae5042b124"
    "0c5054a54b00d100d1c0b300a940a9c0"
    "81808100714f4dd000a0f0703e803020"
    "350055502100001a000000ff00364742"
    "515046340a2020202020000000fc0044"
    "454c4c20553237323551450a000000fd"
    "0c307814146e010a2020202020200252"
    "02032cf1517661605f5e5d3f101f2221"
    "20041303120123097f0783010000e200"
    "eae606070175751be305c3016fc200a0"
    "a0a055503020350055502100001a565e"
    "00a0a0a029503020350055502100001a"
    "00000000000000000000000000000000"
    "00000000000000000000000000000000"
    "0000000000000000000000000000000a"
)

INFO_DATA = InfoData(
    panel=PanelInfo("DEL", "0x4363", "2026, week 11", "1.4", "60 x 34"),
    link=LinkInfo("connected", "On", "3840x2160"),
    mccs="2.1",
    features=CAPABILITY_FEATURE_COUNT,
    brightness=FeatureSample(0x10, 14, 100),
    contrast=FeatureSample(0x12, 75, 100),
    volume=FeatureSample(0x62, 50, 100),
    power=FeatureSample(0xD6, 1, None),
    monitor=MonitorInfo("DEL", "DELL U2725QE", "6GBQPF4", 5, "card1-DP-1"),
)

CONNECTOR = "card1-DP-1"


def make_sysfs_tree(
    root: Path,
    *,
    connector: str = CONNECTOR,
    edid: bytes | None = EDID_256,
    status: str | None = "connected\n",
    dpms: str | None = "On\n",
    modes: str | None = "3840x2160\n3840x2160\n1920x1080\n",
) -> Path:
    """Build a fake /sys/class/drm/<connector> tree; None leaves a file out."""
    directory = root / "class" / "drm" / connector
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in (
        ("edid", edid),
        ("status", status),
        ("dpms", dpms),
        ("modes", modes),
    ):
        if content is None:
            continue
        path = directory / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    return root


def result(
    argv: Sequence[str] = (),
    rc: int = 0,
    stdout: str = "",
    stderr: str = "",
    timed_out: bool = False,
) -> ProcResult:
    return ProcResult(tuple(argv), rc, stdout, stderr, timed_out)


def call_key(argv: Sequence[str]) -> str:
    words = set(argv)
    if "--version" in words:
        return "version"
    if "detect" in words:
        return "detect"
    if "capabilities" in words:
        return "capabilities"
    if "setvcp" in words:
        return "setvcp"
    if "getvcp" in words:
        return "getvcp"
    return "other"


class FakeRunner:
    """A Runner that replays recorded output; the last scheduled result repeats."""

    def __init__(self, *, version: str = VERSION_3X, detect: str = DETECT_ONE) -> None:
        self.record: list[tuple[tuple[str, ...], float]] = []
        self.version = version
        self.detect_text = detect
        self.raises = False
        self._scripts: dict[str, deque[ProcResult]] = {}

    def script(self, name: str, *results: ProcResult) -> None:
        self._scripts[name] = deque(results)

    def __call__(self, argv: Sequence[str], timeout: float) -> ProcResult:
        words = tuple(argv)
        self.record.append((words, timeout))
        if self.raises:
            raise FileNotFoundError(argv[0])
        key = call_key(words)
        scheduled = self._scripts.get(key)
        if scheduled:
            item = scheduled[0] if len(scheduled) == 1 else scheduled.popleft()
            return ProcResult(words, item.rc, item.stdout, item.stderr, item.timed_out)
        if key == "version":
            return ProcResult(words, 0, self.version, "", False)
        if key == "detect":
            return ProcResult(words, 0, self.detect_text, "", False)
        if key == "capabilities":
            return ProcResult(words, 0, CAPABILITIES, "", False)
        if key == "getvcp":
            feature = FEATURE_READS.get(str(words[-1]).lower())
            if feature is not None:
                return ProcResult(words, 0, feature, "", False)
            return ProcResult(words, 0, VCP_DP, "", False)
        if key == "setvcp":
            return ProcResult(words, 0, "", "", False)
        return ProcResult(words, 0, "", "", False)

    def calls(self, name: str) -> list[tuple[str, ...]]:
        return [argv for argv, _ in self.record if call_key(argv) == name]

    def timeouts(self) -> list[float]:
        return [timeout for _, timeout in self.record]
