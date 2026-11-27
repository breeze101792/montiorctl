"""Typed vocabulary shared by every module. No I/O, no project imports."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

VCP_DP = 0x0F
VCP_HDMI = 0x11
VCP_TB = 0x19

VCP_BRIGHTNESS = 0x10
VCP_CONTRAST = 0x12
VCP_VOLUME = 0x62

VCP_POWER = 0xD6
POWER_ON = 0x01
POWER_STANDBY = 0x02
POWER_SUSPEND = 0x03
POWER_OFF = 0x04
POWER_OFF_SOFT = 0x05

SETTINGS_CODES: tuple[int, ...] = (VCP_BRIGHTNESS, VCP_CONTRAST, VCP_VOLUME)
SETTINGS_NAMES = {
    VCP_BRIGHTNESS: "brightness",
    VCP_CONTRAST: "contrast",
    VCP_VOLUME: "volume",
}
_SETTINGS_BY_NAME = {name: code for code, name in SETTINGS_NAMES.items()}

# The range used when the panel advertises no maximum (features/settings.md).
SETTINGS_MAX = 100

_VCP_NAMES = {VCP_DP: "dp", VCP_HDMI: "hdmi", VCP_TB: "tb"}

_NAME_TO_VCP = {
    "dp": VCP_DP,
    "displayport": VCP_DP,
    "dp1": VCP_DP,
    "hdmi": VCP_HDMI,
    "hdmi1": VCP_HDMI,
    "tb": VCP_TB,
    "thunderbolt": VCP_TB,
    "tb4": VCP_TB,
}


@dataclass(frozen=True)
class InputSource:
    """Any readable VCP 0x60 byte, named when the tool knows the value."""

    vcp: int

    @property
    def name(self) -> str:
        return _VCP_NAMES.get(self.vcp, "unknown")


def parse_input_name(text: str) -> InputSource | None:
    """Return the target for a name or alias, else None."""
    vcp = _NAME_TO_VCP.get(text.strip().lower())
    return None if vcp is None else InputSource(vcp)


def parse_feature_name(text: str) -> int | None:
    """Return the VCP code for a settings feature name, else None."""
    return _SETTINGS_BY_NAME.get(text.strip().lower())


_POWER_MODE_NAMES = {
    POWER_ON: "on",
    POWER_STANDBY: "standby",
    POWER_SUSPEND: "suspend",
    POWER_OFF: "off",
    POWER_OFF_SOFT: "off_soft",
}

_POWER_TARGET_NAMES = {
    "off": POWER_OFF,
    "standby": POWER_STANDBY,
}


@dataclass(frozen=True)
class PowerMode:
    """Any readable VCP 0xD6 byte, named when the tool knows the value."""

    vcp: int

    @property
    def name(self) -> str:
        return _POWER_MODE_NAMES.get(self.vcp, "unknown")


def parse_power_name(text: str) -> PowerMode | None:
    """Return the target for `off` or `standby`, else None."""
    vcp = _POWER_TARGET_NAMES.get(text.strip().lower())
    return None if vcp is None else PowerMode(vcp)


@dataclass(frozen=True)
class InputRow:
    """One fixed row of the interactive input list."""

    name: str
    display: str
    label: str
    vcp: int
    role: str


INPUT_ROWS: tuple[InputRow, ...] = (
    InputRow("dp", "DP", "DisplayPort-1", VCP_DP, "active, this desktop"),
    InputRow("hdmi", "HDMI", "HDMI-1", VCP_HDMI, "no host"),
    InputRow("tb", "TB4", "Thunderbolt 4", VCP_TB, "the other PC"),
)


@dataclass(frozen=True)
class MonitorInfo:
    """One DDC display. Identity is (mfg, model, serial); bus is an int."""

    mfg: str
    model: str
    serial: str
    bus: int
    connector: str


@dataclass(frozen=True)
class ProcResult:
    """The outcome of one child process."""

    argv: tuple[str, ...]
    rc: int
    stdout: str
    stderr: str
    timed_out: bool


class Outcome(Enum):
    SUCCESS = "success"
    NOOP = "noop"
    REJECTED = "rejected"
    INDETERMINATE = "indeterminate"
    ERROR = "error"


@dataclass(frozen=True)
class StatusResult:
    monitor: MonitorInfo
    input: InputSource
    outcome: Outcome


@dataclass(frozen=True)
class SwitchResult:
    monitor: MonitorInfo
    requested: InputSource
    previous: InputSource | None
    observed: InputSource | None
    changed: bool
    outcome: Outcome


@dataclass(frozen=True)
class PowerResult:
    monitor: MonitorInfo
    requested: PowerMode
    previous: PowerMode | None
    observed: PowerMode | None
    changed: bool
    verified: bool
    outcome: Outcome


class Page(Enum):
    INPUT = "input"
    INFO = "info"
    SETTINGS = "settings"
    HELP = "help"
    MENU = "menu"


MENU_PAGES: tuple[Page, ...] = (Page.INPUT, Page.INFO, Page.SETTINGS, Page.HELP)


class Phase(Enum):
    LOADING = "loading"
    READY = "ready"
    BUSY = "busy"
    NO_MONITOR = "no_monitor"
    PANEL_OFF = "panel_off"
    TOO_SMALL = "too_small"


class StatusKind(Enum):
    NONE = "none"
    OK = "ok"
    WARN = "warn"
    REJECTED = "rejected"
    INDETERMINATE = "indeterminate"
    ERROR = "error"


@dataclass(frozen=True)
class FeatureSample:
    """One VCP feature reading; `maximum` is None for a single-valued code."""

    code: int
    value: int
    maximum: int | None = None


@dataclass(frozen=True)
class PanelInfo:
    """EDID-derived panel identity; every field is optional."""

    manufacturer: str | None = None
    product: str | None = None
    made: str | None = None
    edid: str | None = None
    size: str | None = None


@dataclass(frozen=True)
class LinkInfo:
    """Host-side facts about the display link; every field is optional."""

    status: str | None = None
    dpms: str | None = None
    preferred: str | None = None


@dataclass(frozen=True)
class InfoData:
    """The read-only bundle behind the info page and `monitorctl info`."""

    panel: PanelInfo | None = None
    link: LinkInfo | None = None
    mccs: str | None = None
    features: int | None = None
    brightness: FeatureSample | None = None
    contrast: FeatureSample | None = None
    volume: FeatureSample | None = None
    power: FeatureSample | None = None
    monitor: MonitorInfo | None = None


def feature_sample(info: InfoData, code: int) -> FeatureSample | None:
    """Return the settings sample for a VCP code, else None."""
    return {
        VCP_BRIGHTNESS: info.brightness,
        VCP_CONTRAST: info.contrast,
        VCP_VOLUME: info.volume,
    }.get(code)


@dataclass(frozen=True)
class SetResult:
    """The outcome of writing one or more settings features."""

    info: InfoData
    changed: bool
    outcome: Outcome


_POWER_NAMES = {
    0x01: "On",
    0x02: "Standby",
    0x03: "Suspend",
    0x04: "Off",
    0x05: "Off (soft)",
}


def power_name(value: int) -> str:
    """Name a VCP 0xD6 power-mode value; unknown values render as 0xNN."""
    return _POWER_NAMES.get(value, f"0x{value:02X}")


@dataclass(frozen=True)
class ScreenState:
    """The whole TUI view model."""

    phase: Phase = Phase.LOADING
    page: Page = Page.INPUT
    previous_page: Page = Page.INPUT
    info: InfoData | None = None
    monitor: MonitorInfo | None = None
    active: InputSource | None = None
    selected: int = 0
    busy_action: str | None = None
    status: str | None = None
    status_kind: StatusKind = StatusKind.NONE
    status_at: str | None = None
    auto_refresh: bool = True
    pending: dict[int, int] = field(default_factory=dict)
    settings_row: int = 0
    confirm_power: bool = False
    menu_row: int = 0
    enter_guard: float = 0.0


class MonitorCtlError(Exception):
    """Base for every typed failure."""

    def __init__(self, message: str = "monitorctl failed") -> None:
        super().__init__(message)


class UsageError(MonitorCtlError):
    """Bad argv or an unknown input name."""

    def __init__(self, message: str = "invalid usage", hint: str | None = None) -> None:
        super().__init__(message)
        self.hint = hint


class MonitorNotFoundError(MonitorCtlError):
    """No display matched the identity tuple."""

    def __init__(
        self,
        message: str = "no matching monitor answered",
        displays: tuple[MonitorInfo, ...] = (),
    ) -> None:
        super().__init__(message)
        self.displays = displays


class AmbiguousMonitorError(MonitorCtlError):
    """More than one display matched."""

    def __init__(
        self,
        message: str = "more than one display matches the identity",
        candidates: tuple[MonitorInfo, ...] = (),
    ) -> None:
        super().__init__(message)
        self.candidates = candidates


class DdcMissingError(MonitorCtlError):
    """The ddcutil binary is not on PATH."""

    def __init__(self, message: str = "ddcutil not found on PATH") -> None:
        super().__init__(message)


class DdcVersionError(MonitorCtlError):
    """ddcutil major version is outside 3.x."""

    def __init__(self, message: str = "unsupported ddcutil version") -> None:
        super().__init__(message)


class DdcAccessError(MonitorCtlError):
    """Permission denied on the i2c device."""

    def __init__(self, message: str = "permission denied on the i2c device") -> None:
        super().__init__(message)


class DdcBusyError(MonitorCtlError):
    """flock contention, or a lock timeout."""

    def __init__(self, message: str = "the device is busy") -> None:
        super().__init__(message)


class DdcTimeoutError(MonitorCtlError):
    """The child was killed at its timeout, or the budget ran out."""

    def __init__(self, message: str = "ddcutil timed out") -> None:
        super().__init__(message)


class DdcUnparseableError(MonitorCtlError):
    """rc 0 with an output shape the parser does not know."""

    def __init__(self, message: str = "ddcutil output not understood", raw: str = "") -> None:
        super().__init__(message)
        self.raw = raw


class DdcCommandError(MonitorCtlError):
    """rc 1 with nothing else matched; carries the raw text."""

    def __init__(self, message: str = "ddcutil failed", raw: str = "") -> None:
        super().__init__(message)
        self.raw = raw


class UnsupportedFeatureError(MonitorCtlError):
    """The panel reports the requested feature as ERR."""

    def __init__(self, message: str = "the panel does not report VCP 0xd6") -> None:
        super().__init__(message)
