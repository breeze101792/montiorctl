"""The only module that runs ddcutil and the only one that parses its text."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable, Sequence

from monitorctl.types import (
    POWER_OFF,
    POWER_STANDBY,
    SETTINGS_CODES,
    VCP_BRIGHTNESS,
    VCP_CONTRAST,
    VCP_POWER,
    VCP_VOLUME,
    AmbiguousMonitorError,
    DdcAccessError,
    DdcBusyError,
    DdcCommandError,
    DdcMissingError,
    DdcTimeoutError,
    DdcUnparseableError,
    DdcVersionError,
    FeatureSample,
    InputSource,
    MonitorInfo,
    MonitorNotFoundError,
    PowerMode,
    ProcResult,
)

Runner = Callable[[Sequence[str], float], ProcResult]

BINARY = "ddcutil"
DEFAULT_TIMEOUT_S = 5.0

DEFAULT_MFG = "DEL"
DEFAULT_MODEL = "DELL U2725QE"
DEFAULT_SERIAL = "6GBQPF4"

VCP_INPUT = 0x60

CONTINUOUS = "C"
ERR_TYPE = "ERR"

_CHILD_ENV = {"LC_ALL": "C"}

_VERSION_LINE = re.compile(r"^ddcutil (\d+)\.(\d+)\.(\d+)\s*$", re.MULTILINE)
_VERSION_MAJOR = 3

_TERSE_INPUT = re.compile(r"^VCP 60 \S+ x([0-9A-Fa-f]{2,4})\s*$", re.MULTILINE)
_TERSE_FEATURE = re.compile(
    r"^VCP ([0-9A-Fa-f]{2})\s+(\S+)(?:\s+(\S+))?(?:\s+(\S+))?\s*$", re.MULTILINE
)
_HEX_PREFIX = "x"
_HEX_BASE = 16
_DECIMAL_BASE = 10
_HEX_DIGITS = re.compile(r"[0-9A-Fa-f]{1,4}")
_HEX_BYTE = 2

_CAP_MCCS_CALL = re.compile(r"mccs_ver\(\s*(\d+\.\d+)\s*\)")
_CAP_MCCS_LINE = re.compile(r"^MCCS version:\s*(\d+\.\d+)\s*$", re.MULTILINE)
_CAP_FEATURE = re.compile(r"^\s*Feature:", re.MULTILINE)

_DISPLAY_HEADER = re.compile(r"^\s*Display \d+")
_BUS_LINE = re.compile(r"^\s*I2C bus:\s*/dev/i2c-(\d+)")
_CONNECTOR_LINE = re.compile(r"^\s*DRM connector:\s*(\S+)")
_MONITOR_LINE = re.compile(r"^\s*Monitor:\s*([^:\s]+):(.+):(\S+)\s*$")

_BUSY_TEXT = re.compile(r"flock", re.IGNORECASE)
_ACCESS_TEXT = re.compile(r"permission", re.IGNORECASE)
_NO_DISPLAYS = "No displays found."


def _decode(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return value


def default_runner(argv: Sequence[str], timeout_s: float) -> ProcResult:
    """Run one child with LC_ALL=C and a hard timeout."""
    environment = {**os.environ, **_CHILD_ENV}
    try:
        completed = subprocess.run(
            list(argv),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            env=environment,
            check=False,
        )
    except FileNotFoundError as exc:
        raise DdcMissingError(f"{BINARY} not found on PATH") from exc
    except subprocess.TimeoutExpired as exc:
        return ProcResult(
            argv=tuple(argv),
            rc=-1,
            stdout=_decode(exc.stdout),
            stderr=_decode(exc.stderr),
            timed_out=True,
        )
    return ProcResult(
        argv=tuple(argv),
        rc=completed.returncode,
        stdout=completed.stdout or "",
        stderr=completed.stderr or "",
        timed_out=False,
    )


class DdcUtil:
    """Turn ddcutil text into typed values or typed exceptions."""

    def __init__(self, runner: Runner, default_timeout_s: float = DEFAULT_TIMEOUT_S) -> None:
        self._runner = runner
        self.default_timeout_s = default_timeout_s

    def version(self, timeout_s: float | None = None) -> str:
        result = self._invoke(self._argv_version(), timeout_s)
        if result.rc != 0:
            raise DdcCommandError("ddcutil --version failed", raw=_raw_text(result))
        match = _VERSION_LINE.search(result.stdout)
        if match is None:
            raise DdcUnparseableError(
                "ddcutil version not understood", raw=result.stdout.strip()
            )
        major, minor, patch = (int(part) for part in match.groups())
        if major != _VERSION_MAJOR:
            raise DdcVersionError(
                f"unsupported ddcutil version {major}.{minor}.{patch} (3.x required)"
            )
        return f"{major}.{minor}.{patch}"

    def detect(self, timeout_s: float | None = None) -> list[MonitorInfo]:
        result = self._invoke(self._argv_detect(), timeout_s)
        if result.rc != 0:
            raise DdcCommandError("ddcutil detect failed", raw=_raw_text(result))
        monitors = self._parse_detect(result.stdout)
        if not monitors:
            raise MonitorNotFoundError("no DDC display answered")
        return monitors

    def resolve(self, serial: str | None = None, timeout_s: float | None = None) -> MonitorInfo:
        wanted = serial if serial is not None else DEFAULT_SERIAL
        monitors = self.detect(timeout_s=timeout_s)
        matches = [m for m in monitors if self.matches(m, wanted)]
        if not matches:
            raise MonitorNotFoundError(
                f"no monitor matched {DEFAULT_MFG}:{DEFAULT_MODEL}:{wanted}",
                displays=tuple(monitors),
            )
        if len(matches) > 1:
            raise AmbiguousMonitorError(
                f"{len(matches)} displays match {DEFAULT_MFG}:{DEFAULT_MODEL}:{wanted}",
                candidates=tuple(matches),
            )
        return matches[0]

    def get_input(self, monitor: MonitorInfo, timeout_s: float | None = None) -> InputSource:
        result = self._invoke(self._argv_get_input(monitor), timeout_s)
        if result.rc != 0:
            raise DdcCommandError("ddcutil getvcp failed", raw=_raw_text(result))
        match = _TERSE_INPUT.search(result.stdout)
        if match is None:
            raise DdcUnparseableError(
                "VCP 0x60 reply not understood", raw=result.stdout.strip()
            )
        return InputSource(int(match.group(1)[-_HEX_BYTE:], 16))

    def get_feature(
        self,
        monitor: MonitorInfo,
        code: int,
        timeout_s: float | None = None,
    ) -> FeatureSample | None:
        result = self._invoke(self._argv_get_feature(monitor, code), timeout_s)
        if result.rc != 0:
            raise DdcCommandError("ddcutil getvcp failed", raw=_raw_text(result))
        return self._parse_feature(result.stdout, code)

    def capabilities(
        self,
        monitor: MonitorInfo,
        timeout_s: float | None = None,
    ) -> tuple[str | None, int | None]:
        result = self._invoke(self._argv_capabilities(monitor), timeout_s)
        if result.rc != 0:
            raise DdcCommandError("ddcutil capabilities failed", raw=_raw_text(result))
        return _parse_capabilities(result.stdout)

    def set_input(
        self,
        monitor: MonitorInfo,
        target: InputSource,
        timeout_s: float | None = None,
    ) -> None:
        result = self._invoke(self._argv_set_input(monitor, target), timeout_s)
        if result.rc != 0:
            raise DdcCommandError("ddcutil setvcp failed", raw=_raw_text(result))

    def get_power(
        self,
        monitor: MonitorInfo,
        timeout_s: float | None = None,
    ) -> PowerMode | None:
        sample = self.get_feature(monitor, VCP_POWER, timeout_s=timeout_s)
        return None if sample is None else PowerMode(sample.value)

    def set_power(
        self,
        monitor: MonitorInfo,
        target: PowerMode,
        timeout_s: float | None = None,
    ) -> None:
        if target.vcp not in (POWER_OFF, POWER_STANDBY):
            raise ValueError(f"VCP 0xd6 value 0x{target.vcp:02x} is not a power target")
        result = self._invoke(self._argv_set_power(monitor, target), timeout_s)
        if result.rc != 0:
            raise DdcCommandError("ddcutil setvcp failed", raw=_raw_text(result))

    def set_feature(
        self,
        monitor: MonitorInfo,
        code: int,
        value: int,
        timeout_s: float | None = None,
    ) -> None:
        if code not in SETTINGS_CODES:
            raise ValueError(f"VCP 0x{code:02x} is not a settings feature")
        result = self._invoke(self._argv_set_feature(monitor, code, value), timeout_s)
        if result.rc != 0:
            raise DdcCommandError("ddcutil setvcp failed", raw=_raw_text(result))

    def matches(self, monitor: MonitorInfo, serial: str | None = None) -> bool:
        wanted = serial if serial is not None else DEFAULT_SERIAL
        return (
            monitor.mfg == DEFAULT_MFG
            and monitor.model == DEFAULT_MODEL
            and monitor.serial == wanted
        )

    def _invoke(self, argv: tuple[str, ...], timeout_s: float | None) -> ProcResult:
        timeout = self.default_timeout_s if timeout_s is None else timeout_s
        try:
            result = self._runner(argv, timeout)
        except FileNotFoundError as exc:
            raise DdcMissingError(f"{BINARY} not found on PATH") from exc
        self._raise_for(result)
        return result

    def _raise_for(self, result: ProcResult) -> None:
        diagnostic = result.stderr or result.stdout
        if _BUSY_TEXT.search(diagnostic):
            raise DdcBusyError("another process holds the i2c device")
        if _ACCESS_TEXT.search(diagnostic):
            raise DdcAccessError("permission denied on the i2c device")
        if _NO_DISPLAYS in result.stdout:
            raise MonitorNotFoundError("no DDC display answered")
        if result.timed_out:
            raise DdcTimeoutError(f"{BINARY} did not answer before its timeout")

    def _parse_feature(self, text: str, code: int) -> FeatureSample | None:
        for line in text.splitlines():
            match = _TERSE_FEATURE.match(line.strip())
            if match is None:
                continue
            found, kind, first, second = match.groups()
            if int(found, _HEX_BASE) != code:
                continue
            if kind == ERR_TYPE:
                return None
            value = _feature_number(kind, first)
            maximum = _feature_number(kind, second) if second is not None else None
            if value is None or (second is not None and maximum is None):
                break
            return FeatureSample(code, value, maximum)
        raise DdcUnparseableError(
            f"VCP 0x{code:02x} reply not understood", raw=text.strip()
        )

    def _parse_detect(self, text: str) -> list[MonitorInfo]:
        monitors: list[MonitorInfo] = []
        block: dict[str, object] = {}

        def flush() -> None:
            bus = block.get("bus")
            identity = block.get("monitor")
            if isinstance(bus, int) and isinstance(identity, tuple):
                mfg, model, serial = identity
                connector = block.get("connector") or ""
                monitors.append(MonitorInfo(mfg, model, serial, bus, str(connector)))
            block.clear()

        for line in text.splitlines():
            if _DISPLAY_HEADER.match(line):
                flush()
                continue
            bus_line = _BUS_LINE.match(line)
            if bus_line:
                block["bus"] = int(bus_line.group(1))
                continue
            connector_line = _CONNECTOR_LINE.match(line)
            if connector_line:
                block["connector"] = connector_line.group(1)
                continue
            monitor_line = _MONITOR_LINE.match(line)
            if monitor_line:
                block["monitor"] = monitor_line.groups()
        flush()
        return monitors

    @staticmethod
    def _argv_version() -> tuple[str, ...]:
        return (BINARY, "--noconfig", "--version")

    @staticmethod
    def _argv_detect() -> tuple[str, ...]:
        return (BINARY, "--brief", "--noconfig", "detect")

    @staticmethod
    def _argv_get_input(monitor: MonitorInfo) -> tuple[str, ...]:
        return (
            BINARY,
            "--noconfig",
            "--bus",
            str(monitor.bus),
            "--terse",
            "getvcp",
            f"{VCP_INPUT:02x}",
        )

    @staticmethod
    def _argv_get_feature(monitor: MonitorInfo, code: int) -> tuple[str, ...]:
        return (
            BINARY,
            "--noconfig",
            "--bus",
            str(monitor.bus),
            "--terse",
            "getvcp",
            f"{code:02x}",
        )

    @staticmethod
    def _argv_capabilities(monitor: MonitorInfo) -> tuple[str, ...]:
        return (BINARY, "--noconfig", "--bus", str(monitor.bus), "capabilities")

    @staticmethod
    def _argv_set_input(monitor: MonitorInfo, target: InputSource) -> tuple[str, ...]:
        return (
            BINARY,
            "--noconfig",
            "--bus",
            str(monitor.bus),
            "--noverify",
            "setvcp",
            f"{VCP_INPUT:02x}",
            f"0x{target.vcp:02x}",
        )

    @staticmethod
    def _argv_set_power(monitor: MonitorInfo, target: PowerMode) -> tuple[str, ...]:
        return (
            BINARY,
            "--noconfig",
            "--bus",
            str(monitor.bus),
            "--noverify",
            "setvcp",
            f"{VCP_POWER:02x}",
            f"0x{target.vcp:02x}",
        )

    @staticmethod
    def _argv_set_feature(
        monitor: MonitorInfo, code: int, value: int
    ) -> tuple[str, ...]:
        return (
            BINARY,
            "--noconfig",
            "--bus",
            str(monitor.bus),
            "--noverify",
            "setvcp",
            f"{code:02x}",
            str(value),
        )


def _raw_text(result: ProcResult) -> str:
    text = result.stderr.strip() or result.stdout.strip()
    return " ".join(text.split("\n"))


def _feature_number(kind: str, token: str | None) -> int | None:
    if token is None:
        return None
    digits = token[len(_HEX_PREFIX) :] if token[:1] == _HEX_PREFIX else token
    if kind.upper() == CONTINUOUS:
        if not digits.isdigit():
            return None
        return int(digits, _DECIMAL_BASE)
    if _HEX_DIGITS.fullmatch(digits) is None:
        return None
    return int(digits, _HEX_BASE)


def _parse_capabilities(text: str) -> tuple[str | None, int | None]:
    match = _CAP_MCCS_CALL.search(text) or _CAP_MCCS_LINE.search(text)
    mccs = match.group(1) if match is not None else None
    count = len(_CAP_FEATURE.findall(text))
    return mccs, count if count else None

