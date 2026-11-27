"""Lock, deadline, retries, one write, verification, and outcome classification."""

from __future__ import annotations

import contextlib
import fcntl
import os
import stat
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import TypeVar

from monitorctl.ddc import (
    DEFAULT_MFG,
    DEFAULT_MODEL,
    DEFAULT_SERIAL,
    DdcUtil,
)
from monitorctl.sysfs import Sysfs
from monitorctl.types import (
    POWER_OFF,
    SETTINGS_CODES,
    VCP_BRIGHTNESS,
    VCP_CONTRAST,
    VCP_POWER,
    VCP_VOLUME,
    AmbiguousMonitorError,
    DdcAccessError,
    DdcBusyError,
    DdcCommandError,
    DdcTimeoutError,
    FeatureSample,
    InfoData,
    InputSource,
    MonitorCtlError,
    MonitorInfo,
    MonitorNotFoundError,
    Outcome,
    PowerMode,
    PowerResult,
    SetResult,
    StatusResult,
    SwitchResult,
    UnsupportedFeatureError,
    feature_sample,
)

DEFAULT_BUDGET_S = 25.0
DEFAULT_LOCK_TIMEOUT_S = 10.0

CALL_TIMEOUT_S = 5.0
MIN_STEP_S = 0.5

LOCK_NAME = "monitorctl.lock"
CACHE_LOCK_NAME = "lock"
CACHE_DIR_NAME = "monitorctl"
LOCK_POLL_S = 0.1

SETTLE_S = 1.5
VERIFY_READS = 2
BUSY_RETRIES = 2
BUSY_RETRY_DELAY_S = 0.5
ACCESS_RETRIES = 1
ACCESS_RETRY_DELAY_S = 1.0

DISPLAY_NOT_FOUND = "Display not found"

_LOCK_MODE = 0o600
_CACHE_MODE = 0o700

T = TypeVar("T")


def default_lock_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        return Path(runtime) / LOCK_NAME
    return Path.home() / ".cache" / CACHE_DIR_NAME / CACHE_LOCK_NAME


class Ops:
    """One instance per process; takes the tool lock for every operation."""

    def __init__(
        self,
        ddc: DdcUtil,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        lock_path: Path | None = None,
        sysfs: Sysfs | None = None,
        budget_s: float = DEFAULT_BUDGET_S,
        lock_timeout_s: float = DEFAULT_LOCK_TIMEOUT_S,
    ) -> None:
        self._ddc = ddc
        self._clock = clock
        self._sleep_fn = sleep
        self._lock_path = lock_path
        self._sysfs = sysfs if sysfs is not None else Sysfs()
        self._budget_s = budget_s
        self._lock_timeout_s = lock_timeout_s
        self._deadline = 0.0

    def status(self, serial: str | None = None) -> StatusResult:
        with self._locked():
            self._version()
            info = self._retry(lambda timeout: self._ddc.resolve(serial, timeout_s=timeout))
            current = self._retry(
                lambda timeout: self._ddc.get_input(info, timeout_s=timeout)
            )
            return StatusResult(info, current, Outcome.SUCCESS)

    def info(self, serial: str | None = None) -> InfoData:
        with self._locked():
            self._version()
            monitor = self._retry(
                lambda timeout: self._ddc.resolve(serial, timeout_s=timeout)
            )
            return self._bundle(monitor)

    def _bundle(self, monitor: MonitorInfo) -> InfoData:
        mccs, features = self._optional_capabilities(monitor)
        return InfoData(
            panel=self._sysfs.panel(monitor),
            link=self._sysfs.link(monitor),
            mccs=mccs,
            features=features,
            brightness=self._optional_feature(monitor, VCP_BRIGHTNESS),
            contrast=self._optional_feature(monitor, VCP_CONTRAST),
            volume=self._optional_feature(monitor, VCP_VOLUME),
            power=self._optional_feature(monitor, VCP_POWER),
            monitor=monitor,
        )

    def switch(self, serial: str | None, target: InputSource) -> SwitchResult:
        with self._locked():
            self._version()
            info = self._retry(lambda timeout: self._ddc.resolve(serial, timeout_s=timeout))
            current = self._retry(
                lambda timeout: self._ddc.get_input(info, timeout_s=timeout)
            )
            if current.vcp == target.vcp:
                return SwitchResult(
                    info, target, current, current, False, Outcome.NOOP
                )
            self._require_budget()
            self._write(info, target)
            self._sleep(SETTLE_S)
            return self._classify(info, target, current)

    def set_power(self, serial: str | None, target: PowerMode) -> PowerResult:
        with self._locked():
            self._version()
            info = self._retry(lambda timeout: self._ddc.resolve(serial, timeout_s=timeout))
            previous = self._retry(
                lambda timeout: self._ddc.get_power(info, timeout_s=timeout)
            )
            if previous is None:
                raise UnsupportedFeatureError()
            if previous.vcp == target.vcp:
                return PowerResult(
                    monitor=info,
                    requested=target,
                    previous=previous,
                    observed=previous,
                    changed=False,
                    verified=True,
                    outcome=Outcome.NOOP,
                )
            self._require_budget()
            acknowledged = self._write_power(info, target)
            self._sleep(SETTLE_S)
            if target.vcp == POWER_OFF:
                return self._classify_off(info, target, previous, acknowledged)
            return self._classify_standby(info, target, previous, acknowledged)

    def set_features(
        self,
        serial: str | None,
        values: dict[int, int],
        *,
        base: InfoData | None = None,
    ) -> SetResult:
        for code in values:
            if code not in SETTINGS_CODES:
                raise ValueError(f"VCP 0x{code:02x} is not a settings feature")
        with self._locked():
            self._version()
            monitor = self._retry(
                lambda timeout: self._ddc.resolve(serial, timeout_s=timeout)
            )
            bundle = base if base is not None else self._bundle(monitor)
            writes = {
                code: value
                for code, value in values.items()
                if (sample := feature_sample(bundle, code)) is None
                or sample.value != value
            }
            if not writes:
                return SetResult(bundle, False, Outcome.SUCCESS)
            return self._apply_settings(monitor, writes, bundle)

    def detect(
        self, serial: str | None = None
    ) -> tuple[tuple[MonitorInfo, ...], MonitorInfo]:
        with self._locked():
            self._version()
            displays = self._retry(lambda timeout: self._ddc.detect(timeout_s=timeout))
            wanted = serial if serial is not None else DEFAULT_SERIAL
            matches = tuple(
                monitor for monitor in displays if self._ddc.matches(monitor, wanted)
            )
            if not matches:
                raise MonitorNotFoundError(
                    f"no monitor matched {DEFAULT_MFG}:{DEFAULT_MODEL}:{wanted}",
                    displays=tuple(displays),
                )
            if len(matches) > 1:
                raise AmbiguousMonitorError(
                    f"{len(matches)} displays match {DEFAULT_MFG}:{DEFAULT_MODEL}:{wanted}",
                    candidates=matches,
                )
            return tuple(displays), matches[0]

    def _version(self) -> None:
        self._retry(lambda timeout: self._ddc.version(timeout_s=timeout))

    def _optional_capabilities(
        self, monitor: MonitorInfo
    ) -> tuple[str | None, int | None]:
        try:
            return self._retry(
                lambda timeout: self._ddc.capabilities(monitor, timeout_s=timeout)
            )
        except MonitorCtlError:
            return None, None

    def _optional_feature(self, monitor: MonitorInfo, code: int) -> FeatureSample | None:
        try:
            return self._retry(
                lambda timeout: self._ddc.get_feature(monitor, code, timeout_s=timeout)
            )
        except MonitorCtlError:
            return None

    def _write(self, info: MonitorInfo, target: InputSource) -> None:
        try:
            self._retry(lambda timeout: self._ddc.set_input(info, target, timeout_s=timeout))
        except DdcTimeoutError:
            # The write may have been delivered before the child was killed.
            return

    def _write_power(self, info: MonitorInfo, target: PowerMode) -> bool:
        """Send the one power write; true when ddcutil acknowledged it."""
        try:
            self._ddc.set_power(info, target, timeout_s=self._timeout())
        except DdcTimeoutError:
            return False
        return True

    def _classify_off(
        self,
        info: MonitorInfo,
        target: PowerMode,
        previous: PowerMode,
        acknowledged: bool,
    ) -> PowerResult:
        mode, silence, _attempted = self._read_power_once(info)
        if mode is not None:
            if mode.vcp == target.vcp:
                return self._power_success(info, target, previous, mode)
            return self._power_indeterminate(info, target, previous, mode)
        if acknowledged and silence:
            return PowerResult(
                monitor=info,
                requested=target,
                previous=previous,
                observed=None,
                changed=True,
                verified=False,
                outcome=Outcome.SUCCESS,
            )
        return self._power_indeterminate(info, target, previous, None)

    def _classify_standby(
        self,
        info: MonitorInfo,
        target: PowerMode,
        previous: PowerMode,
        acknowledged: bool,
    ) -> PowerResult:
        different: PowerMode | None = None
        different_reads = 0
        for attempt in range(VERIFY_READS):
            if attempt:
                self._sleep(SETTLE_S)
            mode, _silence, attempted = self._read_power_once(info)
            if not attempted:
                break
            if mode is None:
                continue
            if mode.vcp == target.vcp:
                return self._power_success(info, target, previous, mode)
            different = mode
            different_reads += 1
        if acknowledged and different_reads == VERIFY_READS:
            return PowerResult(
                monitor=info,
                requested=target,
                previous=previous,
                observed=different,
                changed=False,
                verified=False,
                outcome=Outcome.REJECTED,
            )
        return self._power_indeterminate(info, target, previous, different)

    def _read_power_once(
        self, info: MonitorInfo
    ) -> tuple[PowerMode | None, bool, bool]:
        """One post-write read: (mode, silence, attempted)."""
        remaining = self._deadline - self._clock()
        if remaining < MIN_STEP_S:
            return None, False, False
        try:
            mode = self._ddc.get_power(info, timeout_s=min(CALL_TIMEOUT_S, remaining))
        except (DdcTimeoutError, MonitorNotFoundError):
            return None, True, True
        except DdcCommandError as exc:
            return None, DISPLAY_NOT_FOUND in exc.raw, True
        except MonitorCtlError:
            return None, False, True
        return mode, False, True

    @staticmethod
    def _power_success(
        info: MonitorInfo,
        target: PowerMode,
        previous: PowerMode,
        observed: PowerMode,
    ) -> PowerResult:
        return PowerResult(
            monitor=info,
            requested=target,
            previous=previous,
            observed=observed,
            changed=True,
            verified=True,
            outcome=Outcome.SUCCESS,
        )

    @staticmethod
    def _power_indeterminate(
        info: MonitorInfo,
        target: PowerMode,
        previous: PowerMode,
        observed: PowerMode | None,
    ) -> PowerResult:
        return PowerResult(
            monitor=info,
            requested=target,
            previous=previous,
            observed=observed,
            changed=False,
            verified=False,
            outcome=Outcome.INDETERMINATE,
        )

    def _read_feature(self, monitor: MonitorInfo, code: int) -> FeatureSample | None:
        return self._retry(
            lambda timeout: self._ddc.get_feature(monitor, code, timeout_s=timeout)
        )

    def _apply_settings(
        self,
        monitor: MonitorInfo,
        writes: dict[int, int],
        bundle: InfoData,
    ) -> SetResult:
        outcome = Outcome.SUCCESS
        for code, value in writes.items():
            self._require_budget()
            try:
                self._retry(
                    lambda timeout, c=code, v=value: self._ddc.set_feature(
                        monitor, c, v, timeout_s=timeout
                    )
                )
            except DdcTimeoutError:
                outcome = Outcome.INDETERMINATE
                break
            remaining = self._deadline - self._clock()
            if remaining < MIN_STEP_S:
                outcome = Outcome.INDETERMINATE
                break
            try:
                sample = self._ddc.get_feature(
                    monitor, code, timeout_s=min(CALL_TIMEOUT_S, remaining)
                )
            except MonitorCtlError:
                # The monitor went away; the remaining rows are skipped.
                outcome = Outcome.INDETERMINATE
                break
            bundle = _with_sample(bundle, code, sample)
            if sample is None or sample.value != value:
                outcome = Outcome.REJECTED
        return SetResult(bundle, True, outcome)

    def _classify(
        self, info: MonitorInfo, target: InputSource, previous: InputSource
    ) -> SwitchResult:
        different: InputSource | None = None
        confirmed = 0
        for attempt in range(VERIFY_READS):
            if attempt:
                self._sleep(SETTLE_S)
            remaining = self._deadline - self._clock()
            if remaining < MIN_STEP_S:
                break
            timeout = min(CALL_TIMEOUT_S, remaining)
            try:
                observed = self._ddc.get_input(info, timeout_s=timeout)
            except MonitorCtlError:
                continue
            if observed.vcp == target.vcp:
                return SwitchResult(
                    info, target, previous, observed, True, Outcome.SUCCESS
                )
            if observed.name != "unknown":
                different = observed
                confirmed += 1
        if confirmed >= VERIFY_READS:
            return SwitchResult(
                info, target, previous, different, False, Outcome.REJECTED
            )
        return SwitchResult(info, target, previous, None, False, Outcome.INDETERMINATE)

    def _retry(self, call: Callable[[float], T]) -> T:
        busy_left = BUSY_RETRIES
        access_left = ACCESS_RETRIES
        while True:
            try:
                return call(self._timeout())
            except DdcBusyError:
                if busy_left == 0:
                    raise
                busy_left -= 1
                self._sleep(BUSY_RETRY_DELAY_S)
            except DdcAccessError:
                if access_left == 0:
                    raise
                access_left -= 1
                self._sleep(ACCESS_RETRY_DELAY_S)

    def _timeout(self) -> float:
        return max(0.0, min(CALL_TIMEOUT_S, self._deadline - self._clock()))

    def _require_budget(self) -> None:
        if self._deadline - self._clock() < MIN_STEP_S:
            raise DdcTimeoutError("budget exhausted before the write")

    def _sleep(self, seconds: float) -> None:
        if seconds <= 0:
            return
        remaining = self._deadline - self._clock()
        if remaining <= 0:
            return
        self._sleep_fn(min(seconds, remaining))

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        descriptor = self._open_lock()
        try:
            self._acquire(descriptor)
            self._deadline = self._clock() + self._budget_s
            yield
        finally:
            os.close(descriptor)

    def _open_lock(self) -> int:
        path = self._lock_path if self._lock_path is not None else default_lock_path()
        try:
            path.parent.mkdir(mode=_CACHE_MODE, parents=True, exist_ok=True)
            descriptor = os.open(
                str(path),
                os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_RDWR,
                _LOCK_MODE,
            )
        except OSError as exc:
            raise DdcBusyError(f"cannot open the lock file {path}: {exc}") from exc
        status = os.fstat(descriptor)
        if not _is_regular_file(status.st_mode) or status.st_uid != os.getuid():
            os.close(descriptor)
            raise DdcBusyError(f"refusing an unsafe lock file {path}")
        return descriptor

    def _acquire(self, descriptor: int) -> None:
        end = self._clock() + self._lock_timeout_s
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                remaining = end - self._clock()
                if remaining <= 0:
                    raise DdcBusyError(
                        "another monitorctl holds the lock"
                    ) from None
                self._sleep_fn(min(LOCK_POLL_S, remaining))


def _is_regular_file(mode: int) -> bool:
    return stat.S_ISREG(mode)


_SAMPLE_FIELDS = {
    VCP_BRIGHTNESS: "brightness",
    VCP_CONTRAST: "contrast",
    VCP_VOLUME: "volume",
}


def _with_sample(bundle: InfoData, code: int, sample: FeatureSample | None) -> InfoData:
    """Return the bundle with one feature sample replaced."""
    return replace(bundle, **{_SAMPLE_FIELDS[code]: sample})
