"""Interactive session: terminal setup, keys, the tick, and one worker thread."""

from __future__ import annotations

import contextlib
import os
import queue
import select
import termios
import threading
import time
import tty
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace

from monitorctl.ops import Ops
from monitorctl.types import (
    INPUT_ROWS,
    MENU_PAGES,
    POWER_OFF,
    SETTINGS_CODES,
    SETTINGS_MAX,
    SETTINGS_NAMES,
    InfoData,
    InputSource,
    MonitorCtlError,
    MonitorNotFoundError,
    Outcome,
    Page,
    Phase,
    PowerMode,
    PowerResult,
    ScreenState,
    SetResult,
    StatusKind,
    StatusResult,
    SwitchResult,
    feature_sample,
    power_name,
)
from monitorctl.view import render

TICK_S = 0.1
ENTER_DEBOUNCE_S = 0.4
MENU_ENTER_GUARD_S = 1.5
DEFAULT_POLL_INTERVAL_S = 5.0
DEFAULT_COLS = 80
DEFAULT_ROWS = 20
READ_CHUNK = 64

SETTINGS_STEP = 5

REFRESH = "refresh"
SWITCH = "switch"
INFO = "info"
APPLY = "apply"
OFF = "off"
RECONNECT = "reconnect"

EXIT_OK = 0
EXIT_TERMINAL_ERROR = 1
EXIT_NOT_A_TTY = 2

ENTER_SCREEN = "\x1b[?1049h"
LEAVE_SCREEN = "\x1b[?1049l"
HIDE_CURSOR = "\x1b[?25l"
SHOW_CURSOR = "\x1b[?25h"
CURSOR_HOME = "\x1b[H"

NO_COLOR_ENV = "NO_COLOR"
DUMB_TERM = "dumb"

_READING = "reading…"
_TURNING_OFF = "turning off…"
_STILL_NO_ANSWER = "still no answer"
_PANEL_OFF_MAYBE = "panel may be off (unverified)"
_PANEL_OFF_UNVERIFIED = "panel off (sent, not verified)"
_POWER_UNVERIFIED = "write sent; could not verify power mode"


@dataclass(frozen=True)
class KeyResult:
    state: ScreenState
    action: str | None = None
    target: InputSource | PowerMode | None = None
    last_enter: float = 0.0
    quit: bool = False
    quit_when_idle: bool = False


def handle_key(
    state: ScreenState,
    key: str,
    *,
    now: float = 0.0,
    last_enter: float = 0.0,
) -> KeyResult:
    """Route one decoded key. Pure: the caller applies the returned state."""
    if key == "interrupt":
        return KeyResult(state, last_enter=last_enter, quit=True)
    if key != "enter" and state.enter_guard:
        state = replace(state, enter_guard=0.0)
    if state.confirm_power:
        if key == "confirm":
            return KeyResult(
                replace(state, confirm_power=False),
                action=OFF,
                target=PowerMode(POWER_OFF),
                last_enter=last_enter,
            )
        return KeyResult(replace(state, confirm_power=False), last_enter=last_enter)
    if state.page is Page.MENU:
        return _menu_page_key(state, key, now=now, last_enter=last_enter)
    busy = state.phase is Phase.BUSY
    if key == "quit":
        if busy:
            return KeyResult(state, last_enter=last_enter, quit_when_idle=True)
        return KeyResult(state, last_enter=last_enter, quit=True)
    if key == "escape":
        if busy:
            return KeyResult(state, last_enter=last_enter, quit_when_idle=True)
        if state.phase is Phase.PANEL_OFF or state.page is Page.INPUT:
            return KeyResult(state, last_enter=last_enter, quit=True)
        return KeyResult(_back(state), last_enter=last_enter)
    if state.phase is Phase.PANEL_OFF:
        if key == "refresh":
            return KeyResult(state, action=RECONNECT, last_enter=last_enter)
        return KeyResult(state, last_enter=last_enter)
    if busy:
        return KeyResult(state, last_enter=last_enter)
    if state.phase is Phase.NO_MONITOR:
        if key == "menu":
            return KeyResult(_open_menu(state), last_enter=last_enter)
        if key == "refresh":
            return KeyResult(state, action=RECONNECT, last_enter=last_enter)
        return KeyResult(state, last_enter=last_enter)
    if key == "menu":
        if state.phase not in (Phase.LOADING, Phase.READY):
            return KeyResult(state, last_enter=last_enter)
        return KeyResult(_open_menu(state), last_enter=last_enter)
    return _dispatch(state, key, now=now, last_enter=last_enter)


def _menu_page_key(
    state: ScreenState, key: str, *, now: float, last_enter: float
) -> KeyResult:
    """Keys on the menu page: no destination page is dispatched."""
    if key == "quit":
        return KeyResult(state, last_enter=last_enter, quit=True)
    if key in ("escape", "menu"):
        return KeyResult(
            replace(state, page=state.previous_page), last_enter=last_enter
        )
    if key in ("up", "down"):
        step = -1 if key == "up" else 1
        row = max(0, min(len(MENU_PAGES) - 1, state.menu_row + step))
        return KeyResult(replace(state, menu_row=row), last_enter=last_enter)
    if key == "enter":
        return KeyResult(
            replace(
                state,
                page=MENU_PAGES[state.menu_row],
                enter_guard=now + MENU_ENTER_GUARD_S,
            ),
            last_enter=now,
        )
    return KeyResult(state, last_enter=last_enter)


def _dispatch(
    state: ScreenState, key: str, *, now: float, last_enter: float
) -> KeyResult:
    """Keys routed to the current page."""
    if key == "help":
        return KeyResult(_enter(state, Page.HELP), last_enter=last_enter)
    if key == "off":
        if state.page is Page.INPUT and state.phase is Phase.READY:
            return KeyResult(replace(state, confirm_power=True), last_enter=last_enter)
        return KeyResult(state, last_enter=last_enter)
    if key == "auto":
        if state.page is Page.INPUT:
            return KeyResult(
                replace(state, auto_refresh=not state.auto_refresh),
                last_enter=last_enter,
            )
        return KeyResult(state, last_enter=last_enter)
    if key == "down":
        if state.page is Page.INPUT:
            return KeyResult(_move(state, 1), last_enter=last_enter)
        if state.page is Page.SETTINGS:
            return KeyResult(_settings_move(state, 1), last_enter=last_enter)
        return KeyResult(state, last_enter=last_enter)
    if key == "up":
        if state.page is Page.INPUT:
            return KeyResult(_move(state, -1), last_enter=last_enter)
        if state.page is Page.SETTINGS:
            return KeyResult(_settings_move(state, -1), last_enter=last_enter)
        return KeyResult(state, last_enter=last_enter)
    if key in ("left", "right"):
        if state.page is Page.SETTINGS:
            step = -SETTINGS_STEP if key == "left" else SETTINGS_STEP
            return KeyResult(_adjust(state, step), last_enter=last_enter)
        return KeyResult(state, last_enter=last_enter)
    if key == "enter":
        if now < state.enter_guard:
            return KeyResult(state, last_enter=last_enter)
        if state.page is Page.SETTINGS:
            if not state.pending or now - last_enter < ENTER_DEBOUNCE_S:
                return KeyResult(state, last_enter=last_enter)
            return KeyResult(state, action=APPLY, last_enter=now)
        if state.phase is Phase.NO_MONITOR or state.page is not Page.INPUT:
            return KeyResult(state, last_enter=last_enter)
        if now - last_enter < ENTER_DEBOUNCE_S:
            return KeyResult(state, last_enter=last_enter)
        target = InputSource(INPUT_ROWS[state.selected].vcp)
        return KeyResult(state, action=SWITCH, target=target, last_enter=now)
    if key == "refresh":
        if state.page is Page.SETTINGS:
            return KeyResult(_revert(state), last_enter=last_enter)
        if state.page is Page.INFO:
            return KeyResult(state, action=INFO, last_enter=last_enter)
        if state.page is Page.INPUT:
            return KeyResult(state, action=REFRESH, last_enter=last_enter)
        return KeyResult(state, last_enter=last_enter)

    return KeyResult(state, last_enter=last_enter)


def decode_keys(data: bytes) -> list[str]:
    """Turn raw terminal bytes into logical keys."""
    keys: list[str] = []
    index = 0
    while index < len(data):
        byte = data[index : index + 1]
        if byte == b"\x1b":
            sequence = data[index + 1 : index + 3]
            if sequence == b"[A":
                keys.append("up")
                index += 3
                continue
            if sequence == b"[B":
                keys.append("down")
                index += 3
                continue
            if sequence == b"[C":
                keys.append("right")
                index += 3
                continue
            if sequence == b"[D":
                keys.append("left")
                index += 3
                continue
            if sequence == b"" or not sequence.startswith(b"["):
                keys.append("escape")
                index += 1
                continue
            index += 3
            continue
        if byte in (b"\r", b"\n"):
            keys.append("enter")
        elif byte == b"\x03":
            keys.append("interrupt")
        elif byte == b"j":
            keys.append("down")
        elif byte == b"k":
            keys.append("up")
        elif byte == b"h":
            keys.append("left")
        elif byte == b"l":
            keys.append("right")
        elif byte == b"m":
            keys.append("menu")
        elif byte == b"r":
            keys.append("refresh")
        elif byte == b"o":
            keys.append("off")
        elif byte == b"y":
            keys.append("confirm")
        elif byte == b"a":
            keys.append("auto")
        elif byte == b"?":
            keys.append("help")
        elif byte == b"q":
            keys.append("quit")
        index += 1
    return keys


def run(
    *,
    ops: Ops,
    stdin,
    stdout,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
    color: bool = True,
) -> int:
    """Run the interactive page until the user quits."""
    if not (_is_tty(stdin) and _is_tty(stdout)):
        return EXIT_NOT_A_TTY
    session = _Session(
        ops=ops,
        stdin=stdin,
        stdout=stdout,
        clock=clock,
        sleep_fn=sleep,
        poll_interval_s=poll_interval_s,
        color=color and _color_allowed(stdout),
    )
    try:
        with _terminal(stdin, stdout):
            return session.run()
    except KeyboardInterrupt:
        return EXIT_OK
    except Exception:
        return EXIT_TERMINAL_ERROR


def _move(state: ScreenState, delta: int) -> ScreenState:
    count = len(INPUT_ROWS)
    return replace(state, selected=(state.selected + delta) % count)


def _open_menu(state: ScreenState) -> ScreenState:
    """Make the menu page current, seeding its cursor from the origin page."""
    origin = state.page
    return replace(
        state,
        page=Page.MENU,
        previous_page=origin,
        menu_row=MENU_PAGES.index(origin),
    )


def _enter(state: ScreenState, page: Page) -> ScreenState:
    """Go to `page`, remembering where the jump came from."""
    if page is state.page:
        return state
    return replace(state, page=page, previous_page=state.page)


def _back(state: ScreenState) -> ScreenState:
    if state.previous_page is state.page:
        return state
    return replace(state, page=state.previous_page, previous_page=state.page)


def _settings_move(state: ScreenState, delta: int) -> ScreenState:
    row = max(0, min(len(SETTINGS_CODES) - 1, state.settings_row + delta))
    return replace(state, settings_row=row)


def _adjust(state: ScreenState, step: int) -> ScreenState:
    if state.info is None:
        return state
    code = SETTINGS_CODES[state.settings_row]
    sample = feature_sample(state.info, code)
    if sample is None:
        return state
    maximum = SETTINGS_MAX if sample.maximum is None else sample.maximum
    value = max(0, min(maximum, state.pending.get(code, sample.value) + step))
    pending = dict(state.pending)
    if value == sample.value:
        pending.pop(code, None)
    else:
        pending[code] = value
    return replace(state, pending=pending)


def _revert(state: ScreenState) -> ScreenState:
    return replace(state, pending={}, status=None, status_kind=StatusKind.NONE)


def _is_tty(stream) -> bool:
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError):
        return False


def _color_allowed(stdout) -> bool:
    if not _is_tty(stdout):
        return False
    if os.environ.get(NO_COLOR_ENV) is not None:
        return False
    return os.environ.get("TERM", "") != DUMB_TERM


def _stamp() -> str:
    return time.strftime("%H:%M:%S")


def _input_text(source: InputSource) -> str:
    return f"{source.name} (0x{source.vcp:02x})"


def _power_text(mode: PowerMode) -> str:
    return f"{power_name(mode.vcp)} (0x{mode.vcp:02x})"


def _merge_info(cached: InfoData | None, fresh: InfoData) -> InfoData:
    if cached is None:
        return fresh
    return replace(
        cached,
        brightness=fresh.brightness if fresh.brightness is not None else cached.brightness,
        contrast=fresh.contrast if fresh.contrast is not None else cached.contrast,
        volume=fresh.volume if fresh.volume is not None else cached.volume,
        monitor=fresh.monitor if fresh.monitor is not None else cached.monitor,
    )


def _applied_text(count: int) -> str:
    return f"applied {count} change{'s' if count != 1 else ''}"


def _rejected_text(pending: dict[int, int], info: InfoData) -> str:
    kept = [
        SETTINGS_NAMES[code]
        for code, value in pending.items()
        if (sample := feature_sample(info, code)) is None or sample.value != value
    ]
    return "panel kept " + ", ".join(kept) if kept else "panel kept the old value"


@contextlib.contextmanager
def _terminal(stdin, stdout) -> Iterator[None]:
    descriptor = _fileno(stdin)
    saved = None
    if descriptor is not None:
        try:
            saved = termios.tcgetattr(descriptor)
            tty.setcbreak(descriptor)
        except (termios.error, OSError):
            saved = None
    try:
        _write(stdout, ENTER_SCREEN + HIDE_CURSOR + CURSOR_HOME)
        yield
    finally:
        _write(stdout, SHOW_CURSOR + LEAVE_SCREEN)
        if saved is not None and descriptor is not None:
            with contextlib.suppress(termios.error, OSError):
                termios.tcsetattr(descriptor, termios.TCSADRAIN, saved)


def _write(stdout, text: str) -> None:
    stdout.write(text)
    flush = getattr(stdout, "flush", None)
    if flush is not None:
        flush()


def _fileno(stream) -> int | None:
    try:
        descriptor = stream.fileno()
    except (AttributeError, OSError, ValueError):
        return None
    return descriptor if isinstance(descriptor, int) and descriptor >= 0 else None


class _Worker:
    """One thread; it only ever calls ops."""

    def __init__(self, ops: Ops) -> None:
        self._ops = ops
        self._jobs: queue.Queue = queue.Queue()
        self._results: queue.SimpleQueue = queue.SimpleQueue()
        self._thread = threading.Thread(
            target=self._loop, name="monitorctl-worker", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def submit(
        self,
        kind: str,
        target: InputSource | PowerMode | None = None,
        values: dict[int, int] | None = None,
        base: InfoData | None = None,
    ) -> None:
        self._jobs.put((kind, target, values, base))

    def poll(self) -> list[tuple[str, object]]:
        results: list[tuple[str, object]] = []
        while True:
            try:
                results.append(self._results.get_nowait())
            except queue.Empty:
                return results

    def stop(self) -> None:
        self._jobs.put(None)
        self._thread.join()

    def _loop(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            kind, target, values, base = job
            try:
                if kind == SWITCH:
                    result: object = self._ops.switch(None, target)
                elif kind == APPLY:
                    result = self._ops.set_features(None, values or {}, base=base)
                elif kind == OFF:
                    result = self._ops.set_power(None, target)
                elif kind == INFO:
                    result = self._ops.info()
                elif kind == RECONNECT:
                    result = self._ops.status()
                elif kind == REFRESH:
                    result = self._ops.status()
                else:
                    result = ValueError(f"unknown worker action {kind}")
            except MonitorCtlError as exc:
                result = exc
            except Exception as exc:  # a worker crash must not kill the page
                result = exc
            self._results.put((kind, result))


class _Session:
    def __init__(
        self,
        *,
        ops: Ops,
        stdin,
        stdout,
        clock: Callable[[], float],
        sleep_fn: Callable[[float], None],
        poll_interval_s: float,
        color: bool,
    ) -> None:
        self._ops = ops
        self._stdin = stdin
        self._stdout = stdout
        self._clock = clock
        self._sleep_fn = sleep_fn
        self._poll_interval = poll_interval_s
        self._color = color
        self._reconnect_return = Phase.PANEL_OFF

    def run(self) -> int:
        state = ScreenState(phase=Phase.LOADING)
        self._draw(state)
        worker = _Worker(self._ops)
        worker.start()
        state, pending = self._start(state, worker, REFRESH, None, initial=True)
        next_poll: float | None = None
        quit_when_idle = False
        last_enter = -ENTER_DEBOUNCE_S
        try:
            while True:
                now = self._clock()
                for kind, result in worker.poll():
                    pending = False
                    state = self._apply(state, kind, result)
                    next_poll = self._schedule(state, now)
                    if quit_when_idle:
                        return EXIT_OK
                for key in self._read_keys():
                    auto_before = state.auto_refresh
                    outcome = handle_key(state, key, now=now, last_enter=last_enter)
                    state = outcome.state
                    last_enter = outcome.last_enter
                    if outcome.quit:
                        return EXIT_OK
                    if outcome.quit_when_idle:
                        quit_when_idle = True
                    if auto_before != state.auto_refresh:
                        next_poll = self._schedule(state, now)
                    if outcome.action is not None and not pending:
                        state, pending = self._start(
                            state,
                            worker,
                            outcome.action,
                            outcome.target,
                            dict(state.pending),
                        )
                        next_poll = None
                if not pending and self._info_due(state):
                    state, pending = self._start(state, worker, INFO, None)
                    next_poll = None
                if not pending:
                    next_poll = self._retime(state, now, next_poll)
                if (
                    not pending
                    and self._auto_allowed(state)
                    and next_poll is not None
                    and now >= next_poll
                ):
                    state, pending = self._start(state, worker, REFRESH, None)
                    next_poll = None
                self._draw(state)
                if quit_when_idle and not pending:
                    return EXIT_OK
                self._sleep_fn(TICK_S)
        finally:
            worker.stop()

    def _auto_allowed(self, state: ScreenState) -> bool:
        return (
            state.auto_refresh
            and state.page is Page.INPUT
            and state.phase not in (Phase.NO_MONITOR, Phase.PANEL_OFF)
            and not state.confirm_power
        )

    def _schedule(self, state: ScreenState, now: float) -> float | None:
        return now + self._poll_interval if self._auto_allowed(state) else None

    def _retime(
        self, state: ScreenState, now: float, next_poll: float | None
    ) -> float | None:
        """Keep the poll deadline honest across page changes."""
        if not self._auto_allowed(state):
            return None
        return now + self._poll_interval if next_poll is None else next_poll

    def _info_due(self, state: ScreenState) -> bool:
        return (
            state.page in (Page.INFO, Page.SETTINGS)
            and state.info is None
            and state.phase is Phase.READY
        )

    def _start(
        self,
        state: ScreenState,
        worker: _Worker,
        kind: str,
        target: InputSource | PowerMode | None,
        values: dict[int, int] | None = None,
        *,
        initial: bool = False,
    ) -> tuple[ScreenState, bool]:
        worker.submit(kind, target, values, state.info)
        if initial:
            return (
                replace(
                    state,
                    phase=Phase.LOADING,
                    busy_action=REFRESH,
                    status=_READING,
                    status_kind=StatusKind.NONE,
                    status_at=_stamp(),
                ),
                True,
            )
        if kind == SWITCH and target is not None:
            return (
                replace(
                    state,
                    phase=Phase.BUSY,
                    busy_action=f"switch {target.name}",
                    status=f"switching to {target.name}…",
                    status_kind=StatusKind.NONE,
                    status_at=_stamp(),
                ),
                True,
            )
        if kind == OFF:
            return (
                replace(
                    state,
                    phase=Phase.BUSY,
                    busy_action="power off",
                    status=_TURNING_OFF,
                    status_kind=StatusKind.NONE,
                    status_at=_stamp(),
                ),
                True,
            )
        if kind == RECONNECT:
            self._reconnect_return = (
                Phase.NO_MONITOR
                if state.phase is Phase.NO_MONITOR
                else Phase.PANEL_OFF
            )
            return (
                replace(
                    state,
                    phase=Phase.BUSY,
                    busy_action=RECONNECT,
                    status=None,
                    status_kind=StatusKind.NONE,
                    status_at=None,
                ),
                True,
            )
        if kind == INFO:
            return replace(state, phase=Phase.BUSY, busy_action=INFO), True
        if kind == APPLY:
            return replace(state, phase=Phase.BUSY, busy_action=APPLY), True
        if kind == REFRESH:
            return (
                replace(
                    state,
                    phase=Phase.BUSY,
                    busy_action=REFRESH,
                    status=_READING,
                    status_kind=StatusKind.NONE,
                    status_at=_stamp(),
                ),
                True,
            )
        return state, False

    def _apply(self, state: ScreenState, kind: str, result: object) -> ScreenState:
        if kind == RECONNECT:
            return self._apply_reconnect(state, result)
        if isinstance(result, PowerResult):
            return self._apply_power(state, result)
        if isinstance(result, InfoData):
            return replace(
                state,
                phase=Phase.READY,
                info=result,
                monitor=result.monitor or state.monitor,
                busy_action=None,
            )
        if isinstance(result, MonitorNotFoundError):
            return replace(
                state,
                phase=Phase.NO_MONITOR,
                page=Page.INPUT if kind == INFO else state.page,
                busy_action=None,
                status=str(result),
                status_kind=StatusKind.ERROR,
                status_at=_stamp(),
            )
        if isinstance(result, Exception):
            return replace(
                state,
                phase=Phase.READY if state.monitor is not None else Phase.NO_MONITOR,
                page=Page.INPUT if kind == INFO else state.page,
                busy_action=None,
                status=str(result),
                status_kind=StatusKind.ERROR,
                status_at=_stamp(),
            )
        if isinstance(result, StatusResult):
            return replace(
                state,
                phase=Phase.READY,
                monitor=result.monitor,
                active=result.input,
                busy_action=None,
                status=None,
                status_kind=StatusKind.NONE,
                status_at=None,
            )
        if isinstance(result, SwitchResult):
            return self._apply_switch(state, result)
        if isinstance(result, SetResult):
            return self._apply_set(state, result)
        return replace(state, phase=Phase.READY, busy_action=None)

    def _apply_reconnect(self, state: ScreenState, result: object) -> ScreenState:
        if isinstance(result, StatusResult):
            return replace(
                state,
                phase=Phase.READY,
                page=Page.INPUT,
                monitor=result.monitor,
                active=result.input,
                info=None,
                busy_action=None,
                status=f"reconnected to {_input_text(result.input)}",
                status_kind=StatusKind.OK,
                status_at=_stamp(),
            )
        return replace(
            state,
            phase=self._reconnect_return,
            busy_action=None,
            status=_STILL_NO_ANSWER,
            status_kind=StatusKind.INDETERMINATE,
            status_at=None,
        )

    def _apply_power(self, state: ScreenState, result: PowerResult) -> ScreenState:
        if result.outcome in (Outcome.SUCCESS, Outcome.NOOP):
            verified = result.outcome is Outcome.NOOP or result.verified
            status = "panel off" if verified else _PANEL_OFF_UNVERIFIED
            return replace(
                state,
                phase=Phase.PANEL_OFF,
                busy_action=None,
                confirm_power=False,
                info=None,
                status=status,
                status_kind=StatusKind.OK,
                status_at=None,
            )
        if result.outcome is Outcome.INDETERMINATE and result.observed is None:
            return replace(
                state,
                phase=Phase.PANEL_OFF,
                busy_action=None,
                confirm_power=False,
                info=None,
                status=_PANEL_OFF_MAYBE,
                status_kind=StatusKind.INDETERMINATE,
                status_at=None,
            )
        status = _POWER_UNVERIFIED
        kind = StatusKind.INDETERMINATE
        if result.observed is not None:
            status = (
                f"write sent; monitor shows {_power_text(result.observed)},"
                f" could not verify {_power_text(result.requested)}"
            )
            if result.outcome is Outcome.REJECTED:
                kind = StatusKind.REJECTED
        return replace(
            state,
            phase=Phase.READY,
            busy_action=None,
            confirm_power=False,
            status=status,
            status_kind=kind,
            status_at=_stamp(),
        )

    def _apply_set(self, state: ScreenState, result: SetResult) -> ScreenState:
        pending = dict(state.pending)
        info = _merge_info(state.info, result.info)
        if result.outcome is Outcome.REJECTED:
            status = _rejected_text(pending, result.info)
            kind = StatusKind.REJECTED
        elif result.outcome is Outcome.INDETERMINATE:
            status = "write sent; could not verify"
            kind = StatusKind.INDETERMINATE
        else:
            status = _applied_text(len(pending) or 1)
            kind = StatusKind.OK
        return replace(
            state,
            phase=Phase.READY,
            info=info,
            monitor=result.info.monitor or state.monitor,
            pending={},
            busy_action=None,
            status=status,
            status_kind=kind,
            status_at=_stamp(),
        )

    def _apply_switch(self, state: ScreenState, result: SwitchResult) -> ScreenState:
        active = state.active
        info = state.info
        if result.outcome is Outcome.SUCCESS:
            status = f"switched to {_input_text(result.requested)}"
            kind = StatusKind.OK
            active = result.observed or active
            info = None
        elif result.outcome is Outcome.NOOP:
            status = f"already on {_input_text(result.requested)}"
            kind = StatusKind.OK
            active = result.previous or active
        elif result.outcome is Outcome.REJECTED and result.observed is not None:
            status = (
                f"monitor shows {_input_text(result.observed)},"
                f" requested {_input_text(result.requested)}"
            )
            kind = StatusKind.REJECTED
            active = result.observed
        else:
            status = "write sent; could not verify"
            kind = StatusKind.INDETERMINATE
        return replace(
            state,
            phase=Phase.READY,
            monitor=result.monitor,
            active=active,
            info=info,
            busy_action=None,
            status=status,
            status_kind=kind,
            status_at=_stamp(),
        )

    def _read_keys(self) -> list[str]:
        data = self._read_bytes()
        return decode_keys(data) if data else []

    def _read_bytes(self) -> bytes:
        descriptor = _fileno(self._stdin)
        if descriptor is None:
            try:
                return self._stdin.read(READ_CHUNK) or b""
            except (OSError, ValueError):
                return b""
        try:
            ready, _, _ = select.select([descriptor], [], [], 0)
        except (OSError, ValueError):
            return b""
        if not ready:
            return b""
        try:
            return os.read(descriptor, READ_CHUNK)
        except OSError:
            return b""

    def _size(self) -> tuple[int, int]:
        descriptor = _fileno(self._stdout)
        if descriptor is None:
            return DEFAULT_COLS, DEFAULT_ROWS
        try:
            size = os.get_terminal_size(descriptor)
        except (OSError, ValueError):
            return DEFAULT_COLS, DEFAULT_ROWS
        if size.columns <= 0 or size.lines <= 0:
            return DEFAULT_COLS, DEFAULT_ROWS
        return size.columns, size.lines

    def _draw(self, state: ScreenState) -> None:
        cols, rows = self._size()
        lines = render(state, cols, rows, color=self._color)
        _write(self._stdout, CURSOR_HOME + "\n".join(lines))
