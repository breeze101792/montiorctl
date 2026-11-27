"""Test doubles for time, ops, and the terminal."""

from __future__ import annotations

import io
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence

from monitorctl.types import (
    InfoData,
    InputSource,
    MonitorInfo,
    Outcome,
    PowerMode,
    PowerResult,
    SetResult,
    StatusResult,
    SwitchResult,
)

from tests.fixtures import INFO_DATA

TARGET = MonitorInfo("DEL", "DELL U2725QE", "6GBQPF4", 5, "card1-DP-1")


class FakeClock:
    """Monotonic time advanced only by the injected sleep."""

    def __init__(self, start: float = 0.0, real_scale: float = 0.0) -> None:
        self.now = start
        self.sleeps: list[float] = []
        self._real_scale = real_scale

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds
        time.sleep(seconds * self._real_scale)

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeOps:
    """Records every call; the handlers decide what the device would answer."""

    def __init__(
        self,
        *,
        status: Callable[[], StatusResult] | None = None,
        switch: Callable[[InputSource], SwitchResult] | None = None,
        info: Callable[[], InfoData] | None = None,
        set_features: Callable[[dict[int, int]], SetResult] | None = None,
        power: Callable[[PowerMode], PowerResult] | None = None,
    ) -> None:
        self.calls: list[tuple[str, object]] = []
        self.switch_targets: list[InputSource] = []
        self.set_values: list[dict[int, int]] = []
        self.power_targets: list[PowerMode] = []
        self._status = status
        self._switch = switch
        self._info = info
        self._set_features = set_features
        self._power = power
        self._in_flight = 0
        self.max_in_flight = 0
        self._guard = threading.Lock()

    def status(self, serial: str | None = None) -> StatusResult:
        self._enter("status")
        try:
            if self._status is None:
                return StatusResult(TARGET, InputSource(0x0F), Outcome.SUCCESS)
            return self._status()
        finally:
            self._leave()

    def info(self, serial: str | None = None) -> InfoData:
        self._enter("info")
        try:
            if self._info is None:
                return INFO_DATA
            return self._info()
        finally:
            self._leave()

    def switch(self, serial: str | None, target: InputSource) -> SwitchResult:
        self.switch_targets.append(target)
        self._enter("switch")
        try:
            if self._switch is None:
                return SwitchResult(
                    TARGET, target, InputSource(0x0F), target, True, Outcome.SUCCESS
                )
            return self._switch(target)
        finally:
            self._leave()

    def set_features(self, serial: str | None, values: dict[int, int], *, base=None) -> SetResult:
        self.set_values.append(dict(values))
        self._enter("set")
        try:
            if self._set_features is None:
                return SetResult(INFO_DATA, bool(values), Outcome.SUCCESS)
            return self._set_features(dict(values))
        finally:
            self._leave()

    def set_power(self, serial: str | None, target: PowerMode) -> PowerResult:
        self.power_targets.append(target)
        self._enter("power")
        try:
            if self._power is None:
                return PowerResult(
                    TARGET,
                    target,
                    PowerMode(0x01),
                    PowerMode(target.vcp),
                    True,
                    True,
                    Outcome.SUCCESS,
                )
            return self._power(target)
        finally:
            self._leave()

    def _enter(self, name: object) -> None:
        with self._guard:
            self._in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self._in_flight)
        self.calls.append(("enter", name))

    def _leave(self) -> None:
        with self._guard:
            self._in_flight -= 1
        self.calls.append(("exit", None))

    def count(self, name: str) -> int:
        return sum(1 for kind, value in self.calls if kind == "enter" and value == name)

    def targets(self) -> list[InputSource]:
        return list(self.switch_targets)


class FakeTTY:
    """A terminal-shaped stream: real isatty, scripted keys, recorded writes."""

    def __init__(
        self,
        *,
        clock: FakeClock | None = None,
        quit_at: float | None = None,
        keys_at: float = 0.0,
        keys: Sequence[bytes] = (),
        script: Sequence[tuple[float, bytes]] = (),
        columns: int = 80,
        lines: int = 20,
        descriptor: int | None = None,
    ) -> None:
        self.written: list[str] = []
        self.columns = columns
        self.lines = lines
        self.fail_on_write: int | None = None
        self._clock = clock
        self._quit_at = quit_at
        self._keys_at = keys_at
        self._keys = deque(keys)
        self._script = deque(script)
        self._descriptor = descriptor
        self._quit_sent = False

    def isatty(self) -> bool:
        return True

    def fileno(self) -> int:
        if self._descriptor is None:
            raise io.UnsupportedOperation("no descriptor")
        return self._descriptor

    def write(self, text: str) -> int:
        if self.fail_on_write is not None and len(self.written) == self.fail_on_write:
            self.fail_on_write = None
            raise OSError("terminal gone")
        self.written.append(text)
        return len(text)

    def flush(self) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        if (
            self._clock is not None
            and self._script
            and self._clock.now >= self._script[0][0]
        ):
            return self._script.popleft()[1]
        if (
            self._clock is not None
            and self._quit_at is not None
            and not self._quit_sent
            and self._clock.now >= self._quit_at
        ):
            self._quit_sent = True
            return b"q"
        if self._keys and (self._clock is None or self._clock.now >= self._keys_at):
            return self._keys.popleft()
        return b""

    def frames(self) -> int:
        return sum(1 for chunk in self.written if chunk.startswith("\x1b[H"))

    def text(self) -> str:
        return "".join(self.written)
