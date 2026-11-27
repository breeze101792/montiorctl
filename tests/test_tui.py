"""T-2010..T-2024, T-3007..T-3009, T-4003..T-4008, T-5001..T-5006: loop, keys, menu, terminal."""

from __future__ import annotations

import contextlib
import io
import os
import pty
import termios
import threading
import time
import unittest
from collections import deque
from dataclasses import replace
from unittest import mock

from monitorctl import cli, tui
from monitorctl.view import render
from monitorctl.types import (
    MENU_PAGES,
    POWER_OFF,
    FeatureSample,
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
)
from tests.fakes import TARGET, FakeClock, FakeOps, FakeTTY
from tests.fixtures import INFO_DATA

STATUS = StatusResult(TARGET, InputSource(0x0F), Outcome.SUCCESS)


def set_size(descriptor: int, columns: int = 80, lines: int = 20) -> None:
    import fcntl
    import struct

    fcntl.ioctl(descriptor, termios.TIOCSWINSZ, struct.pack("HHHH", lines, columns, 0, 0))


class KeyTest(unittest.TestCase):
    def test_selection_wraps_both_ways(self) -> None:
        state = ScreenState(phase=Phase.READY, selected=0)
        state = tui.handle_key(state, "up").state
        self.assertEqual(state.selected, 2)
        state = tui.handle_key(state, "down").state
        self.assertEqual(state.selected, 0)
        state = tui.handle_key(state, "down").state
        self.assertEqual(state.selected, 1)

    def test_arrow_keys_decode(self) -> None:
        self.assertEqual(tui.decode_keys(b"\x1b[B"), ["down"])
        self.assertEqual(tui.decode_keys(b"\x1b[A"), ["up"])
        self.assertEqual(tui.decode_keys(b"jjk"), ["down", "down", "up"])

    def test_other_keys(self) -> None:
        state = ScreenState(phase=Phase.READY)
        self.assertIs(tui.handle_key(state, "help").state.page, Page.HELP)
        self.assertFalse(tui.handle_key(state, "auto").state.auto_refresh)
        self.assertEqual(tui.handle_key(state, "x").state, state)


class DebounceTest(unittest.TestCase):
    def test_two_enters_inside_the_window(self) -> None:
        state = ScreenState(phase=Phase.READY, selected=1)
        first = tui.handle_key(state, "enter", now=0.0, last_enter=-1.0)
        self.assertEqual(first.action, tui.SWITCH)
        self.assertEqual(first.target, InputSource(0x11))
        second = tui.handle_key(state, "enter", now=0.2, last_enter=first.last_enter)
        self.assertIsNone(second.action)
        third = tui.handle_key(state, "enter", now=0.7, last_enter=first.last_enter)
        self.assertEqual(third.action, tui.SWITCH)

    def test_held_enter_after_closing_the_menu_does_not_switch(self) -> None:
        now = 10.0
        state = ScreenState(phase=Phase.READY, page=Page.INPUT, selected=1)
        opened = tui.handle_key(state, "menu").state
        closed = tui.handle_key(opened, "enter", now=now)
        self.assertIs(closed.state.page, Page.INPUT)
        self.assertEqual(closed.last_enter, now)
        self.assertIsNone(closed.action, "the menu never dispatches a page action")
        repeat = tui.handle_key(
            closed.state,
            "enter",
            now=now + tui.ENTER_DEBOUNCE_S / 2,
            last_enter=closed.last_enter,
        )
        self.assertIsNone(repeat.action)
        self.assertIsNone(repeat.target)

    def test_held_enter_after_the_menu_opens_settings_does_not_apply(self) -> None:
        now = 10.0
        state = ScreenState(
            phase=Phase.READY,
            page=Page.SETTINGS,
            info=INFO_DATA,
            pending={0x10: 20},
        )
        opened = tui.handle_key(state, "menu").state
        self.assertEqual(opened.menu_row, MENU_PAGES.index(Page.SETTINGS))
        closed = tui.handle_key(opened, "enter", now=now)
        self.assertIs(closed.state.page, Page.SETTINGS)
        self.assertEqual(closed.last_enter, now)
        self.assertIsNone(closed.action)
        repeat = tui.handle_key(
            closed.state,
            "enter",
            now=now + tui.ENTER_DEBOUNCE_S / 2,
            last_enter=closed.last_enter,
        )
        self.assertIsNone(repeat.action)
        self.assertEqual(repeat.state.pending, {0x10: 20})

    def test_held_enter_after_the_menu_opens_input_does_not_switch(self) -> None:
        now = 10.0
        state = ScreenState(
            phase=Phase.READY, page=Page.INFO, info=INFO_DATA, selected=2
        )
        opened = tui.handle_key(state, "menu").state
        opened = tui.handle_key(opened, "up").state
        self.assertEqual(opened.menu_row, MENU_PAGES.index(Page.INPUT))
        closed = tui.handle_key(opened, "enter", now=now)
        self.assertIs(closed.state.page, Page.INPUT)
        self.assertEqual(closed.last_enter, now)
        self.assertIsNone(closed.action)
        repeat = tui.handle_key(
            closed.state,
            "enter",
            now=now + tui.ENTER_DEBOUNCE_S / 2,
            last_enter=closed.last_enter,
        )
        self.assertIsNone(repeat.action)
        self.assertIsNone(repeat.target)


class MenuEnterGuardTest(unittest.TestCase):
    """REQ-TUI-004: `enter` on the menu arms a 1.5 s guard on the destination."""

    NOW = 10.0

    def state(self, **kwargs) -> ScreenState:
        options = {
            "phase": Phase.READY,
            "page": Page.INPUT,
            "previous_page": Page.INPUT,
            "info": INFO_DATA,
            "selected": 1,
            "active": InputSource(0x0F),
            "monitor": TARGET,
        }
        options.update(kwargs)
        return ScreenState(**options)

    def opened(self, state: ScreenState, row: int | None = None) -> tui.KeyResult:
        """Open the menu, optionally move to `row`, then press `enter`."""
        menu = tui.handle_key(state, "menu").state
        if row is not None:
            while menu.menu_row < row:
                menu = tui.handle_key(menu, "down").state
            while menu.menu_row > row:
                menu = tui.handle_key(menu, "up").state
        return tui.handle_key(menu, "enter", now=self.NOW)

    def test_enter_on_the_menu_arms_the_guard_and_keeps_the_origin(self) -> None:
        outcome = self.opened(self.state())
        self.assertIs(outcome.state.page, Page.INPUT)
        self.assertIs(outcome.state.previous_page, Page.INPUT)
        self.assertEqual(
            outcome.state.enter_guard, self.NOW + tui.MENU_ENTER_GUARD_S
        )
        self.assertEqual(outcome.last_enter, self.NOW)
        self.assertIsNone(outcome.action)
        self.assertIsNone(outcome.target)

    def test_a_repeat_inside_the_guard_does_nothing(self) -> None:
        armed = self.opened(self.state())
        for offset in (0.5, 1.0, tui.MENU_ENTER_GUARD_S - 0.001):
            repeat = tui.handle_key(
                armed.state,
                "enter",
                now=self.NOW + offset,
                last_enter=armed.last_enter,
            )
            with self.subTest(offset=offset):
                self.assertEqual(repeat.state, armed.state)
                self.assertIs(repeat.state.page, Page.INPUT)
                self.assertIsNone(repeat.action)
                self.assertIsNone(repeat.target)

    def test_enter_at_the_end_of_the_guard_runs_the_action(self) -> None:
        armed = self.opened(self.state())
        allowed = tui.handle_key(
            armed.state,
            "enter",
            now=self.NOW + tui.MENU_ENTER_GUARD_S,
            last_enter=armed.last_enter,
        )
        self.assertEqual(allowed.action, tui.SWITCH)
        self.assertEqual(allowed.target, InputSource(0x11))
        self.assertEqual(allowed.last_enter, self.NOW + tui.MENU_ENTER_GUARD_S)

    def test_a_move_key_clears_the_guard_so_enter_acts_at_once(self) -> None:
        armed = self.opened(self.state())
        moved = tui.handle_key(
            armed.state, "down", now=self.NOW + 0.5, last_enter=armed.last_enter
        )
        self.assertEqual(moved.state.enter_guard, 0.0)
        self.assertEqual(moved.state.selected, 2)
        acted = tui.handle_key(
            moved.state, "enter", now=self.NOW + 0.6, last_enter=moved.last_enter
        )
        self.assertEqual(acted.action, tui.SWITCH)
        self.assertEqual(acted.target, InputSource(0x19))

    def test_an_adjust_key_clears_the_guard_so_enter_applies_at_once(self) -> None:
        state = self.state(page=Page.SETTINGS, pending={0x10: 20})
        armed = self.opened(state)
        self.assertIs(armed.state.page, Page.SETTINGS)
        adjusted = tui.handle_key(
            armed.state, "left", now=self.NOW + 0.5, last_enter=armed.last_enter
        )
        self.assertEqual(adjusted.state.enter_guard, 0.0)
        self.assertEqual(adjusted.state.pending, {0x10: 15})
        applied = tui.handle_key(
            adjusted.state, "enter", now=self.NOW + 0.6, last_enter=adjusted.last_enter
        )
        self.assertEqual(applied.action, tui.APPLY)
        self.assertIsNone(applied.target)

    def test_a_page_change_clears_the_guard(self) -> None:
        armed = self.opened(
            self.state(page=Page.INFO), row=MENU_PAGES.index(Page.INPUT)
        )
        self.assertIs(armed.state.page, Page.INPUT)
        self.assertEqual(armed.state.enter_guard, self.NOW + tui.MENU_ENTER_GUARD_S)
        to_help = tui.handle_key(
            armed.state, "help", now=self.NOW + 0.5, last_enter=armed.last_enter
        )
        self.assertIs(to_help.state.page, Page.HELP)
        self.assertEqual(to_help.state.enter_guard, 0.0)
        back = tui.handle_key(
            to_help.state, "escape", now=self.NOW + 0.6, last_enter=to_help.last_enter
        )
        self.assertIs(back.state.page, Page.INPUT)
        acted = tui.handle_key(
            back.state, "enter", now=self.NOW + 0.7, last_enter=back.last_enter
        )
        self.assertEqual(acted.action, tui.SWITCH)
        self.assertEqual(acted.target, InputSource(0x11))

    def test_a_held_enter_across_ticks_waits_for_the_guard(self) -> None:
        clock = FakeClock(real_scale=0.02)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(
            clock=clock,
            script=((0.5, b"m\r"), (1.0, b"\r"), (2.2, b"\r"), (3.0, b"q")),
        )
        code = tui.run(
            ops=ops,
            stdin=terminal,
            stdout=terminal,
            clock=clock.time,
            sleep=clock.sleep,
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("switch"), 1)

    def test_normal_navigation_never_arms_the_guard(self) -> None:
        state = self.state()
        help_page = tui.handle_key(state, "help").state
        self.assertEqual(help_page.enter_guard, 0.0)
        back = tui.handle_key(help_page, "escape").state
        self.assertIs(back.page, Page.INPUT)
        self.assertEqual(back.enter_guard, 0.0)
        acted = tui.handle_key(back, "enter", now=self.NOW, last_enter=-1.0)
        self.assertEqual(acted.action, tui.SWITCH)

    def test_the_guard_is_never_armed_in_busy_panel_off_or_too_small(self) -> None:
        for phase in (Phase.BUSY, Phase.PANEL_OFF, Phase.TOO_SMALL):
            for page in MENU_PAGES:
                state = self.state(phase=phase, page=page)
                outcome = tui.handle_key(state, "menu")
                with self.subTest(phase=phase, page=page):
                    self.assertIs(outcome.state.page, page)
                    self.assertEqual(outcome.state.enter_guard, 0.0)
                    self.assertIsNone(outcome.action)


class BusyKeyTest(unittest.TestCase):
    def test_actions_are_refused_while_busy(self) -> None:
        state = ScreenState(phase=Phase.BUSY, selected=1)
        self.assertIsNone(tui.handle_key(state, "enter").action)
        self.assertIsNone(tui.handle_key(state, "refresh").action)
        moved = tui.handle_key(state, "down").state
        self.assertEqual(moved.selected, 1)
        menu = tui.handle_key(state, "menu")
        self.assertIs(menu.state.page, Page.INPUT, "m never opens the menu while busy")
        self.assertEqual(menu.state, state)
        self.assertIsNone(menu.action)
        self.assertIs(tui.handle_key(state, "help").state.page, Page.INPUT)
        self.assertTrue(tui.handle_key(state, "auto").state.auto_refresh)

    def test_quit_while_busy_is_deferred(self) -> None:
        state = ScreenState(phase=Phase.BUSY)
        outcome = tui.handle_key(state, "quit")
        self.assertFalse(outcome.quit)
        self.assertTrue(outcome.quit_when_idle)

    def test_ctrl_c_is_immediate(self) -> None:
        self.assertEqual(tui.decode_keys(b"\x03"), ["interrupt"])
        outcome = tui.handle_key(ScreenState(phase=Phase.BUSY), "interrupt")
        self.assertTrue(outcome.quit)


class LoopTest(unittest.TestCase):
    def test_frames_keep_coming_while_an_action_blocks(self) -> None:
        clock = FakeClock(real_scale=0.05)

        def slow_switch(target: InputSource) -> SwitchResult:
            time.sleep(0.2)
            return SwitchResult(TARGET, target, InputSource(0x0F), target, True, Outcome.SUCCESS)

        ops = FakeOps(status=lambda: STATUS, switch=slow_switch)
        terminal = FakeTTY(clock=clock, quit_at=0.3, keys_at=0.2, keys=(b"\r",))
        code = tui.run(ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep)
        self.assertEqual(code, 0)
        self.assertGreaterEqual(terminal.frames(), 20)

    def test_auto_refresh_and_pause(self) -> None:
        clock = FakeClock(real_scale=0.01)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(clock=clock, quit_at=20.0)
        code = tui.run(ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep)
        self.assertEqual(code, 0)
        self.assertGreaterEqual(ops.count("status"), 4)
        self.assertLessEqual(ops.count("status"), 5)

    def test_auto_refresh_stops_in_no_monitor(self) -> None:
        def missing() -> StatusResult:
            raise MonitorNotFoundError("no DDC display answered")

        clock = FakeClock(real_scale=0.01)
        ops = FakeOps(status=missing)
        terminal = FakeTTY(clock=clock, quit_at=20.0)
        tui.run(ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep)
        self.assertEqual(ops.count("status"), 1)

    def test_auto_toggle_off(self) -> None:
        clock = FakeClock(real_scale=0.01)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(clock=clock, quit_at=20.0, keys_at=0.4, keys=(b"a",))
        tui.run(ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep)
        self.assertEqual(ops.count("status"), 1)

    def test_auto_refresh_pauses_off_the_input_page_and_resumes(self) -> None:
        clock = FakeClock(real_scale=0.01)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(
            clock=clock,
            quit_at=12.0,
            script=((0.5, b"mjjj\r"), (6.0, b"mkkk\r")),
        )
        tui.run(ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep)
        self.assertEqual(ops.count("status"), 2)

    def test_returning_to_input_does_not_read_immediately(self) -> None:
        clock = FakeClock(real_scale=0.01)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(
            clock=clock,
            quit_at=10.5,
            script=((0.5, b"mjjj\r"), (6.0, b"mkkk\r")),
        )
        tui.run(ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep)
        self.assertEqual(ops.count("status"), 1)

    def test_t2014_auto_refresh_pauses_while_the_menu_is_open(self) -> None:
        clock = FakeClock(real_scale=0.01)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(
            clock=clock,
            script=((0.5, b"m"), (12.0, b"m"), (20.0, b"q")),
        )
        code = tui.run(
            ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("status"), 2, "no poll during the menu; one after close")

    def test_t2019_no_poll_while_the_menu_stays_open(self) -> None:
        clock = FakeClock(real_scale=0.01)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(clock=clock, script=((0.5, b"m"), (20.0, b"q")))
        code = tui.run(
            ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("status"), 1)
        self.assertEqual(ops.count("switch"), 0)
        self.assertEqual(ops.count("set"), 0)
        self.assertEqual(ops.count("power"), 0)
        self.assertEqual(ops.count("info"), 0)

    def test_t2022_the_menu_page_makes_no_ops_call(self) -> None:
        clock = FakeClock(real_scale=0.01)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(
            clock=clock,
            script=((0.5, b"m"), (0.8, b"ora?"), (2.0, b"q")),
        )
        code = tui.run(
            ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("status"), 1, "only the startup read")
        self.assertEqual(ops.count("switch"), 0)
        self.assertEqual(ops.count("set"), 0)
        self.assertEqual(ops.count("power"), 0)
        self.assertEqual(ops.count("info"), 0)

    def test_lock_is_taken_per_action(self) -> None:
        clock = FakeClock(real_scale=0.05)
        ops = FakeOps()
        terminal = FakeTTY(clock=clock, quit_at=0.4, keys_at=0.2, keys=(b"\r",))
        tui.run(ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep)
        self.assertEqual(ops.max_in_flight, 1)
        kinds = [kind for kind, _ in ops.calls]
        self.assertEqual(kinds[0], "enter")
        self.assertEqual(kinds[-1], "exit")
        for index, kind in enumerate(kinds):
            self.assertEqual(kind, "enter" if index % 2 == 0 else "exit")

    def test_two_enters_during_one_action_switch_once(self) -> None:
        clock = FakeClock(real_scale=0.05)

        def slow_switch(target: InputSource) -> SwitchResult:
            time.sleep(0.2)
            return SwitchResult(TARGET, target, InputSource(0x0F), target, True, Outcome.SUCCESS)

        ops = FakeOps(status=lambda: STATUS, switch=slow_switch)
        terminal = FakeTTY(
            clock=clock, quit_at=0.3, keys_at=0.2, keys=(b"\r", b"\r")
        )
        tui.run(ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep)
        self.assertEqual(ops.count("switch"), 1)


class FakeTermios:
    TCSADRAIN = 1
    error = OSError

    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    def tcgetattr(self, descriptor: int) -> list[int]:
        self.calls.append(("get", descriptor))
        return [0, 0, 0, 0, 0, 0, 0]

    def tcsetattr(self, descriptor: int, when: int, attributes: list[int]) -> None:
        self.calls.append(("set", descriptor, attributes))


class WrappedTty:
    """A real pty stream that can fail on a chosen write."""

    def __init__(self, stream, fail_on_write: int | None = None) -> None:
        self._stream = stream
        self._fail_on_write = fail_on_write
        self._writes = 0
        self.written: list[str] = []

    def isatty(self) -> bool:
        return True

    def fileno(self) -> int:
        return self._stream.fileno()

    def write(self, text: str) -> int:
        if self._fail_on_write is not None and self._writes == self._fail_on_write:
            self._fail_on_write = None
            raise OSError("terminal gone")
        self._writes += 1
        self.written.append(text)
        return self._stream.write(text)

    def flush(self) -> None:
        self._stream.flush()

    def text(self) -> str:
        return "".join(self.written)


class InfoPageTest(unittest.TestCase):
    """T-3007..T-3009, REQ-INFO-001/005: the cached bundle and the page menu."""

    def session(self) -> tui._Session:
        clock = FakeClock()
        return tui._Session(
            ops=FakeOps(),
            stdin=io.StringIO(),
            stdout=io.StringIO(),
            clock=clock.time,
            sleep_fn=clock.sleep,
            poll_interval_s=5.0,
            color=False,
        )

    def test_t3007_a_cached_bundle_is_not_fetched_again(self) -> None:
        state = ScreenState(phase=Phase.READY, page=Page.INFO, info=INFO_DATA)
        self.assertFalse(self.session()._info_due(state))

    def test_t3007_r_requests_a_refetch_on_the_info_page(self) -> None:
        state = ScreenState(phase=Phase.READY, page=Page.INFO, info=INFO_DATA)
        self.assertEqual(tui.handle_key(state, "refresh").action, tui.INFO)
        input_state = ScreenState(phase=Phase.READY, page=Page.INPUT, info=INFO_DATA)
        self.assertEqual(tui.handle_key(input_state, "refresh").action, tui.REFRESH)

    def test_t3007_enter_does_not_switch_from_the_info_page(self) -> None:
        state = ScreenState(phase=Phase.READY, page=Page.INFO, selected=1)
        self.assertIsNone(tui.handle_key(state, "enter", now=10.0).action)

    def test_t3009_entering_info_from_the_menu_preserves_the_selection(self) -> None:
        state = ScreenState(
            phase=Phase.READY,
            active=InputSource(0x0F),
            selected=1,
        )
        opened = tui.handle_key(state, "menu").state
        opened = tui.handle_key(opened, "down").state
        opened = tui.handle_key(opened, "enter").state
        self.assertIs(opened.page, Page.INFO)
        self.assertEqual(opened.selected, 1)
        self.assertEqual(opened.active, InputSource(0x0F))
        back = tui.handle_key(opened, "menu").state
        back = tui.handle_key(back, "up").state
        back = tui.handle_key(back, "enter").state
        self.assertIs(back.page, Page.INPUT)
        self.assertEqual(back.selected, 1)
        self.assertEqual(back.active, InputSource(0x0F))

    def test_t3007_one_fetch_for_the_first_visit_cached_then_r_refetches(self) -> None:
        clock = FakeClock(real_scale=1.0)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(
            clock=clock,
            script=(
                (0.3, b"mj\r"),
                (0.9, b"mk\r"),
                (1.3, b"mj\r"),
                (1.7, b"r"),
                (2.1, b"q"),
            ),
        )
        code = tui.run(
            ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("info"), 2)
        self.assertEqual(ops.max_in_flight, 1)

    def test_t3007_entering_info_on_a_cached_bundle_makes_no_ddc_calls(self) -> None:
        clock = FakeClock(real_scale=1.0)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(
            clock=clock,
            script=(
                (0.3, b"mj\r"),
                (3.0, b"mk\r"),
                (6.0, b"mj\r"),
                (9.0, b"q"),
            ),
        )
        code = tui.run(
            ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("info"), 1, "the second visit reuses the cache")
        self.assertEqual(ops.count("switch"), 0)
        self.assertEqual(ops.count("set"), 0)
        self.assertEqual(ops.count("power"), 0)

    def test_t3007_first_visit_fetch_waits_for_the_menu_to_close(self) -> None:
        clock = FakeClock(real_scale=1.0)
        fetched_at: list[float] = []

        def info() -> InfoData:
            fetched_at.append(clock.time())
            return INFO_DATA

        ops = FakeOps(status=lambda: STATUS, info=info)
        terminal = FakeTTY(
            clock=clock,
            script=(
                (0.5, b"m"),
                (2.0, b"j"),
                (4.0, b"\r"),
                (5.0, b"q"),
            ),
        )
        code = tui.run(
            ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("info"), 1)
        self.assertGreaterEqual(fetched_at[0], 4.0, "the menu closed before the fetch")

    def test_t3007_no_info_fetch_while_the_menu_stays_on_the_info_row(self) -> None:
        clock = FakeClock(real_scale=1.0)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(
            clock=clock,
            script=((0.3, b"m"), (0.6, b"j"), (2.0, b"q")),
        )
        code = tui.run(
            ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("info"), 0)

    def test_t3008_a_failed_fetch_returns_to_the_input_page(self) -> None:
        def refuse():
            raise MonitorCtlError("the device is busy")

        clock = FakeClock(real_scale=1.0)
        ops = FakeOps(status=lambda: STATUS, info=refuse)
        terminal = FakeTTY(
            clock=clock,
            script=((0.3, b"mj\r"), (0.7, b"mk\r"), (1.1, b"q")),
        )
        code = tui.run(
            ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep
        )
        self.assertEqual(code, 0)
        last = next(
            chunk for chunk in reversed(terminal.written) if chunk.startswith("\x1b[H")
        )
        self.assertIn("INPUT", last)
        self.assertNotIn("PANEL", last)
        self.assertIn("the device is busy", last)

    def test_a_switch_clears_the_cached_bundle(self) -> None:
        session = self.session()
        state = ScreenState(
            phase=Phase.READY,
            page=Page.INFO,
            info=INFO_DATA,
            monitor=TARGET,
            active=InputSource(0x0F),
            selected=2,
        )
        result = SwitchResult(
            TARGET, InputSource(0x19), InputSource(0x0F), InputSource(0x19), True,
            Outcome.SUCCESS,
        )
        updated = session._apply(state, tui.SWITCH, result)
        self.assertIsNone(updated.info)


class SettingsPageTest(unittest.TestCase):
    """T-4003..T-4008: the settings cursor, pending edits, and applying them."""

    def state(self, **kwargs) -> ScreenState:
        options = {
            "phase": Phase.READY,
            "page": Page.SETTINGS,
            "info": INFO_DATA,
            "monitor": TARGET,
            "selected": 1,
        }
        options.update(kwargs)
        return ScreenState(**options)

    def test_t3007_a_first_visit_to_settings_fetches_once(self) -> None:
        clock = FakeClock(real_scale=1.0)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(clock=clock, script=((0.3, b"mjj\r"), (1.5, b"q")))
        code = tui.run(
            ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("info"), 1)

    def test_the_row_clamps_without_wrapping(self) -> None:
        state = self.state()
        for _ in range(3):
            state = tui.handle_key(state, "down").state
        self.assertEqual(state.settings_row, 2)
        for _ in range(3):
            state = tui.handle_key(state, "up").state
        self.assertEqual(state.settings_row, 0)

    def test_adjust_clamps_and_shows_the_was_value(self) -> None:
        info = replace(
            INFO_DATA,
            brightness=FeatureSample(0x10, 0, 100),
            contrast=FeatureSample(0x12, 97, 100),
            volume=FeatureSample(0x62, 100, 100),
        )
        state = self.state(info=info)
        state = tui.handle_key(state, "left").state
        self.assertEqual(state.pending, {})
        state = tui.handle_key(tui.handle_key(state, "down").state, "right").state
        self.assertEqual(state.pending, {0x12: 100})
        state = tui.handle_key(state, "right").state
        self.assertEqual(state.pending, {0x12: 100})
        state = tui.handle_key(tui.handle_key(state, "down").state, "right").state
        self.assertEqual(state.pending, {0x12: 100})

    def test_adjust_back_to_the_panel_value_drops_the_edit(self) -> None:
        state = self.state()
        state = tui.handle_key(state, "right").state
        self.assertEqual(state.pending, {0x10: 19})
        state = tui.handle_key(state, "left").state
        self.assertEqual(state.pending, {})

    def test_r_reverts_pending_without_a_write(self) -> None:
        state = self.state(pending={0x10: 20})
        reverted = tui.handle_key(state, "refresh")
        self.assertEqual(reverted.state.pending, {})
        self.assertIsNone(reverted.action)

    def test_quit_keeps_pending_from_becoming_a_write(self) -> None:
        state = self.state(pending={0x10: 20})
        outcome = tui.handle_key(state, "quit")
        self.assertTrue(outcome.quit)
        self.assertIsNone(outcome.action)

    def test_enter_does_nothing_without_pending_edits(self) -> None:
        self.assertIsNone(tui.handle_key(self.state(), "enter", now=10.0).action)

    def test_enter_asks_for_the_pending_values(self) -> None:
        state = self.state(pending={0x10: 20})
        outcome = tui.handle_key(state, "enter", now=10.0, last_enter=0.0)
        self.assertEqual(outcome.action, tui.APPLY)
        self.assertEqual(state.pending, {0x10: 20})

    def test_apply_writes_once_per_changed_code(self) -> None:
        clock = FakeClock(real_scale=1.0)
        seen: list[dict[int, int]] = []

        def apply(values: dict[int, int]) -> SetResult:
            seen.append(values)
            return SetResult(
                replace(INFO_DATA, brightness=FeatureSample(0x10, 20, 100)),
                True,
                Outcome.SUCCESS,
            )

        ops = FakeOps(status=lambda: STATUS, set_features=apply)
        terminal = FakeTTY(
            clock=clock,
            script=((0.3, b"mjj\r"), (0.7, b"l"), (0.9, b"\r"), (1.5, b"q")),
        )
        code = tui.run(
            ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep
        )
        self.assertEqual(code, 0)
        self.assertEqual(seen, [{0x10: 19}])
        self.assertEqual(ops.count("set"), 1)
        last = next(
            chunk for chunk in reversed(terminal.written) if chunk.startswith("\x1b[H")
        )
        self.assertIn("applied 1 change", last)

    def test_a_rejected_apply_reports_the_kept_value(self) -> None:
        session = tui._Session(
            ops=FakeOps(),
            stdin=io.StringIO(),
            stdout=io.StringIO(),
            clock=FakeClock().time,
            sleep_fn=FakeClock().sleep,
            poll_interval_s=5.0,
            color=False,
        )
        state = ScreenState(
            phase=Phase.BUSY,
            page=Page.SETTINGS,
            info=INFO_DATA,
            monitor=TARGET,
            pending={0x10: 20},
            busy_action=tui.APPLY,
        )
        result = SetResult(
            replace(INFO_DATA, brightness=FeatureSample(0x10, 14, 100)),
            True,
            Outcome.REJECTED,
        )
        updated = session._apply(state, tui.APPLY, result)
        self.assertIs(updated.phase, Phase.READY)
        self.assertEqual(updated.pending, {})
        self.assertIs(updated.status_kind, StatusKind.REJECTED)
        self.assertIn("brightness", updated.status)
        self.assertEqual(updated.info.brightness.value, 14)

    def test_an_indeterminate_apply_clears_pending(self) -> None:
        session = tui._Session(
            ops=FakeOps(),
            stdin=io.StringIO(),
            stdout=io.StringIO(),
            clock=FakeClock().time,
            sleep_fn=FakeClock().sleep,
            poll_interval_s=5.0,
            color=False,
        )
        state = ScreenState(
            phase=Phase.BUSY,
            page=Page.SETTINGS,
            info=INFO_DATA,
            monitor=TARGET,
            pending={0x10: 20},
            busy_action=tui.APPLY,
        )
        result = SetResult(InfoData(monitor=TARGET), True, Outcome.INDETERMINATE)
        updated = session._apply(state, tui.APPLY, result)
        self.assertIs(updated.status_kind, StatusKind.INDETERMINATE)
        self.assertEqual(updated.pending, {})
        self.assertEqual(updated.info.contrast.value, 75)


class NavigationTest(unittest.TestCase):
    """T-2019..T-2023, T-5001..T-5006, REQ-NAV-001..006 and REQ-TUI-014..019."""

    OPEN_PHASES = (Phase.LOADING, Phase.READY, Phase.NO_MONITOR)

    def state(self, **kwargs) -> ScreenState:
        options = {
            "phase": Phase.READY,
            "page": Page.INPUT,
            "previous_page": Page.INPUT,
            "info": INFO_DATA,
            "selected": 1,
            "active": InputSource(0x0F),
            "monitor": TARGET,
        }
        options.update(kwargs)
        return ScreenState(**options)

    def open_menu(self, state: ScreenState) -> ScreenState:
        return tui.handle_key(state, "menu").state

    def at_row(self, state: ScreenState, row: int) -> ScreenState:
        while state.menu_row < row:
            state = tui.handle_key(state, "down").state
        while state.menu_row > row:
            state = tui.handle_key(state, "up").state
        return state

    def test_t2019_m_opens_the_menu_from_every_page_in_every_open_phase(self) -> None:
        for phase in self.OPEN_PHASES:
            for origin in MENU_PAGES:
                state = self.state(page=origin, phase=phase)
                outcome = tui.handle_key(state, "menu")
                with self.subTest(phase=phase, origin=origin):
                    self.assertIs(outcome.state.page, Page.MENU)
                    self.assertIs(outcome.state.previous_page, origin)
                    self.assertEqual(outcome.state.menu_row, MENU_PAGES.index(origin))
                    self.assertIsNone(outcome.action)
                    self.assertIsNone(outcome.target)
                    self.assertFalse(outcome.quit)

    def test_t2022_m_is_consumed_in_busy_and_panel_off(self) -> None:
        for phase in (Phase.BUSY, Phase.PANEL_OFF):
            for page in MENU_PAGES:
                state = self.state(phase=phase, page=page)
                outcome = tui.handle_key(state, "menu")
                with self.subTest(phase=phase, page=page):
                    self.assertEqual(outcome.state, state)
                    self.assertIs(outcome.state.page, page)
                    self.assertIsNone(outcome.action)
                    self.assertFalse(outcome.quit)

    def test_t2022_m_is_consumed_in_too_small(self) -> None:
        for page in MENU_PAGES:
            for menu_row in (0, 2):
                state = self.state(phase=Phase.TOO_SMALL, page=page, menu_row=menu_row)
                outcome = tui.handle_key(state, "menu")
                with self.subTest(page=page, menu_row=menu_row):
                    self.assertEqual(outcome.state, state)
                    self.assertIs(outcome.state.page, page)
                    self.assertEqual(outcome.state.menu_row, menu_row)
                    self.assertIsNone(outcome.action)
                    self.assertIsNone(outcome.target)
                    self.assertFalse(outcome.quit)

    def test_t2022_t6012_m_cancels_the_confirm_and_does_not_open_the_menu(self) -> None:
        confirming = tui.handle_key(self.state(), "off").state
        self.assertTrue(confirming.confirm_power)
        outcome = tui.handle_key(confirming, "menu")
        self.assertFalse(outcome.state.confirm_power)
        self.assertIs(outcome.state.page, Page.INPUT)
        self.assertIsNone(outcome.action)
        self.assertFalse(outcome.quit)

    def test_t2020_each_open_reseeds_the_cursor_from_the_current_page(self) -> None:
        for origin in MENU_PAGES:
            opened = self.open_menu(self.state(page=origin))
            with self.subTest(origin=origin):
                self.assertEqual(opened.menu_row, MENU_PAGES.index(origin))

    def test_t2020_the_cursor_clamps_at_zero_and_three(self) -> None:
        self.assertEqual(tui.decode_keys(b"j"), ["down"])
        self.assertEqual(tui.decode_keys(b"k"), ["up"])
        opened = self.open_menu(self.state())
        for _ in range(5):
            opened = tui.handle_key(opened, "down").state
        self.assertEqual(opened.menu_row, 3)
        for _ in range(5):
            opened = tui.handle_key(opened, "up").state
        self.assertEqual(opened.menu_row, 0)
        moved = opened
        for key in tui.decode_keys(b"jjjj"):
            moved = tui.handle_key(moved, key).state
        self.assertEqual(moved.menu_row, 3)
        for key in tui.decode_keys(b"kkkk"):
            moved = tui.handle_key(moved, key).state
        self.assertEqual(moved.menu_row, 0)

    def test_t2020_arrows_move_the_cursor_without_wrapping(self) -> None:
        opened = self.open_menu(self.state())
        self.assertEqual(tui.handle_key(opened, "down").state.menu_row, 1)
        self.assertEqual(tui.handle_key(opened, "up").state.menu_row, 0)

    def test_t2021_enter_opens_each_destination_and_keeps_the_origin(self) -> None:
        for origin in MENU_PAGES:
            for row, destination in enumerate(MENU_PAGES):
                opened = self.at_row(self.open_menu(self.state(page=origin)), row)
                outcome = tui.handle_key(opened, "enter")
                with self.subTest(origin=origin, destination=destination):
                    self.assertIs(outcome.state.page, destination)
                    self.assertIs(outcome.state.previous_page, origin)
                    self.assertEqual(outcome.state.menu_row, row)
                    self.assertIsNone(outcome.action)
                    self.assertIsNone(outcome.target)
                    self.assertFalse(outcome.quit)

    def test_t2021_enter_on_the_seeded_row_returns_to_the_origin(self) -> None:
        for origin in MENU_PAGES:
            opened = self.open_menu(self.state(page=origin))
            outcome = tui.handle_key(opened, "enter")
            with self.subTest(origin=origin):
                self.assertIs(outcome.state.page, origin)
                self.assertIs(outcome.state.previous_page, origin)
                self.assertIsNone(outcome.action)

    def test_t5004_esc_and_m_return_to_the_exact_origin(self) -> None:
        for origin in MENU_PAGES:
            for key in ("escape", "menu"):
                closed = tui.handle_key(self.open_menu(self.state(page=origin)), key)
                with self.subTest(origin=origin, key=key):
                    self.assertIs(closed.state.page, origin)
                    self.assertIs(closed.state.previous_page, origin)
                    self.assertFalse(closed.quit)
                    self.assertIsNone(closed.action)

    def test_t5004_a_second_esc_on_the_origin_does_nothing_special(self) -> None:
        for origin in (Page.INFO, Page.SETTINGS, Page.HELP):
            back = self.open_menu(self.state(page=origin))
            back = tui.handle_key(back, "escape").state
            second = tui.handle_key(back, "escape")
            with self.subTest(origin=origin):
                self.assertIs(second.state.page, origin)
                self.assertIs(second.state.previous_page, origin)
                self.assertFalse(second.quit)
        back = tui.handle_key(
            self.open_menu(self.state(page=Page.INPUT)), "escape"
        ).state
        self.assertIs(back.page, Page.INPUT)
        self.assertTrue(tui.handle_key(back, "escape").quit)

    def test_previous_page_never_holds_the_menu(self) -> None:
        for origin in MENU_PAGES:
            opened = self.open_menu(self.state(page=origin))
            for key in ("escape", "menu", "enter"):
                state = tui.handle_key(opened, key).state
                with self.subTest(origin=origin, key=key):
                    self.assertIsNot(state.previous_page, Page.MENU)

    def test_t2022_q_and_ctrl_c_quit_from_the_menu_page(self) -> None:
        self.assertEqual(tui.decode_keys(b"\x03"), ["interrupt"])
        for origin in MENU_PAGES:
            opened = self.open_menu(self.state(page=origin))
            with self.subTest(origin=origin, key="quit"):
                self.assertTrue(tui.handle_key(opened, "quit").quit)
            with self.subTest(origin=origin, key="interrupt"):
                self.assertTrue(tui.handle_key(opened, "interrupt").quit)

    def test_t2022_other_keys_are_consumed_on_the_menu_page(self) -> None:
        consumed = (
            (b"o", ["off"]),
            (b"r", ["refresh"]),
            (b"a", ["auto"]),
            (b"?", ["help"]),
            (b"1", []),
            (b"2", []),
            (b"\t", []),
            (b"\x1b[Z", []),
        )
        for origin in MENU_PAGES:
            opened = self.open_menu(self.state(page=origin))
            for raw, expected in consumed:
                keys = tui.decode_keys(raw)
                with self.subTest(origin=origin, raw=raw):
                    self.assertEqual(keys, expected)
                    state = opened
                    for key in keys:
                        outcome = tui.handle_key(state, key)
                        self.assertEqual(outcome.state, opened)
                        self.assertIsNone(outcome.action)
                        self.assertIsNone(outcome.target)
                        self.assertFalse(outcome.quit)
                        self.assertFalse(outcome.quit_when_idle)
                        state = outcome.state

    def test_t2022_left_right_and_confirm_are_inert_on_the_menu_page(self) -> None:
        opened = self.open_menu(self.state(page=Page.SETTINGS))
        for key in ("left", "right", "confirm", "x"):
            outcome = tui.handle_key(opened, key)
            with self.subTest(key=key):
                self.assertEqual(outcome.state, opened)
                self.assertIsNone(outcome.action)
                self.assertFalse(outcome.quit)

    def test_t2023_t5003_removed_keys_decode_to_nothing(self) -> None:
        for raw in (b"\t", b"\x1b[Z", b"1", b"2", b"3", b"4"):
            with self.subTest(raw=raw):
                self.assertEqual(tui.decode_keys(raw), [])
        self.assertEqual(tui.decode_keys(b"m"), ["menu"])
        self.assertEqual(tui.decode_keys(b"m\t\x1b[Z1234"), ["menu"])

    def test_t2023_t5003_removed_keys_change_nothing_on_every_page_and_phase(self) -> None:
        removed = ("tab", "shift_tab", "page1", "page2", "page3", "page4")
        for page in Page:
            for phase in (
                Phase.LOADING,
                Phase.READY,
                Phase.BUSY,
                Phase.NO_MONITOR,
                Phase.PANEL_OFF,
            ):
                state = self.state(page=page, phase=phase)
                for key in removed:
                    outcome = tui.handle_key(state, key)
                    with self.subTest(page=page, phase=phase, key=key):
                        self.assertEqual(outcome.state, state)
                        self.assertIsNone(outcome.action)
                        self.assertIsNone(outcome.target)
                        self.assertFalse(outcome.quit)
                        self.assertFalse(outcome.quit_when_idle)

    def test_t5005_question_mark_opens_help_and_esc_returns(self) -> None:
        state = self.state(page=Page.SETTINGS)
        help_page = tui.handle_key(state, "help").state
        self.assertIs(help_page.page, Page.HELP)
        self.assertIs(help_page.previous_page, Page.SETTINGS)
        back = tui.handle_key(help_page, "escape").state
        self.assertIs(back.page, Page.SETTINGS)

    def test_t5005_esc_returns_from_info_and_settings(self) -> None:
        info = self.state(page=Page.INFO, previous_page=Page.INPUT)
        self.assertIs(tui.handle_key(info, "escape").state.page, Page.INPUT)
        settings = self.state(page=Page.SETTINGS, previous_page=Page.INFO)
        self.assertIs(tui.handle_key(settings, "escape").state.page, Page.INFO)

    def test_t5005_esc_quits_from_input(self) -> None:
        outcome = tui.handle_key(self.state(page=Page.INPUT), "escape")
        self.assertTrue(outcome.quit)
        self.assertFalse(outcome.quit_when_idle)

    def test_t5005_esc_quits_in_panel_off_from_every_destination(self) -> None:
        for page in MENU_PAGES:
            state = self.state(
                phase=Phase.PANEL_OFF, page=page, previous_page=Page.INPUT
            )
            outcome = tui.handle_key(state, "escape")
            with self.subTest(page=page):
                self.assertTrue(outcome.quit)
                self.assertFalse(outcome.quit_when_idle)
                self.assertIs(outcome.state.page, page)

    def test_t5005_esc_from_a_ready_non_input_page_still_goes_back(self) -> None:
        for page, previous in (
            (Page.INFO, Page.INPUT),
            (Page.HELP, Page.SETTINGS),
        ):
            outcome = tui.handle_key(
                self.state(page=page, previous_page=previous), "escape"
            )
            with self.subTest(page=page):
                self.assertFalse(outcome.quit)
                self.assertIs(outcome.state.page, previous)

    def test_q_quits_from_every_page(self) -> None:
        for page in Page:
            with self.subTest(page=page):
                self.assertTrue(tui.handle_key(self.state(page=page), "quit").quit)

    def test_t5006_navigation_never_asks_for_device_work(self) -> None:
        state = self.state(page=Page.INPUT)
        for key in (
            "menu",
            "down",
            "down",
            "enter",
            "menu",
            "up",
            "enter",
            "help",
            "escape",
            "menu",
            "escape",
        ):
            outcome = tui.handle_key(state, key)
            with self.subTest(key=key):
                self.assertIsNone(outcome.action)
                self.assertIsNone(outcome.target)
            state = outcome.state

    def test_the_help_page_does_not_refresh(self) -> None:
        state = self.state(page=Page.HELP)
        self.assertIsNone(tui.handle_key(state, "refresh").action)
        self.assertIsNone(tui.handle_key(state, "enter", now=10.0).action)
        self.assertEqual(tui.handle_key(state, "down").state, state)

    def test_t5006_a_session_that_only_navigates_writes_nothing(self) -> None:
        clock = FakeClock(real_scale=1.0)
        ops = FakeOps(status=lambda: STATUS)
        terminal = FakeTTY(
            clock=clock,
            script=(
                (0.5, b"mj\r"),
                (1.5, b"mk\r"),
                (2.0, b"mjj\r"),
                (3.0, b"mk\r"),
                (3.5, b"mjj\r"),
                (4.5, b"mkkk\r"),
                (5.5, b"q"),
            ),
        )
        code = tui.run(
            ops=ops, stdin=terminal, stdout=terminal, clock=clock.time, sleep=clock.sleep
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("set"), 0)
        self.assertEqual(ops.targets(), [])
        self.assertEqual(ops.count("info"), 1)


class MenuSuspensionTest(unittest.TestCase):
    """T-2019, T-3007, REQ-TUI-014/REQ-INFO-005: the menu suspends device work."""

    def session(self) -> tui._Session:
        clock = FakeClock()
        return tui._Session(
            ops=FakeOps(),
            stdin=io.StringIO(),
            stdout=io.StringIO(),
            clock=clock.time,
            sleep_fn=clock.sleep,
            poll_interval_s=5.0,
            color=False,
        )

    def test_t2019_the_menu_page_suspends_polling_and_the_info_fetch(self) -> None:
        session = self.session()
        ready = ScreenState(phase=Phase.READY, page=Page.INPUT, monitor=TARGET)
        self.assertTrue(session._auto_allowed(ready))
        menu = replace(ready, page=Page.MENU, previous_page=Page.INPUT)
        self.assertFalse(session._auto_allowed(menu))
        info = ScreenState(phase=Phase.READY, page=Page.INFO, monitor=TARGET)
        self.assertTrue(session._info_due(info))
        self.assertFalse(
            session._info_due(
                ScreenState(phase=Phase.READY, page=Page.MENU, info=None)
            )
        )

    def test_t2019_returning_to_input_restarts_the_poll_interval(self) -> None:
        session = self.session()
        menu = ScreenState(
            phase=Phase.READY, page=Page.MENU, previous_page=Page.INPUT
        )
        self.assertIsNone(session._schedule(menu, 0.0))
        back = ScreenState(phase=Phase.READY, page=Page.INPUT)
        self.assertEqual(session._schedule(back, 0.0), 5.0)


class ScriptedWorker:
    """A worker whose results and submissions the test controls."""

    def __init__(self, results: list[tuple[str, object] | None]) -> None:
        self._results = deque(results)
        self.submitted: list[str] = []

    def start(self) -> None:
        return None

    def submit(self, kind, target=None, values=None, base=None) -> None:
        self.submitted.append(kind)

    def poll(self) -> list[tuple[str, object]]:
        if not self._results:
            return []
        result = self._results.popleft()
        return [] if result is None else [result]

    def stop(self) -> None:
        return None


class ScriptedSession(tui._Session):
    """A session whose keys arrive per tick, not from a stream."""

    def __init__(self, *, keys: list[list[str]], **kwargs) -> None:
        super().__init__(**kwargs)
        self._scripted_keys = deque(keys)

    def _read_keys(self) -> list[str]:
        return list(self._scripted_keys.popleft()) if self._scripted_keys else []


class StatusAfterReadTest(unittest.TestCase):
    """A successful read clears the status so `LAST` never keeps `reading…`."""

    def session(self) -> tui._Session:
        clock = FakeClock()
        return tui._Session(
            ops=FakeOps(),
            stdin=io.StringIO(),
            stdout=io.StringIO(),
            clock=clock.time,
            sleep_fn=clock.sleep,
            poll_interval_s=5.0,
            color=False,
        )

    def test_the_initial_read_clears_the_status(self) -> None:
        session = self.session()
        started, pending = session._start(
            ScreenState(), ScriptedWorker([]), tui.REFRESH, None, initial=True
        )
        self.assertTrue(pending)
        self.assertIs(started.phase, Phase.LOADING)
        self.assertEqual(started.status, "reading…")
        self.assertIsNotNone(started.status_at)
        self.assertIn("reading…", "\n".join(render(started, 80, 20, color=False)))
        updated = session._apply(started, tui.REFRESH, STATUS)
        self.assertIs(updated.phase, Phase.READY)
        self.assertIsNone(updated.status)
        self.assertIs(updated.status_kind, StatusKind.NONE)
        self.assertIsNone(updated.status_at)
        lines = render(updated, 80, 20, color=False)
        self.assertNotIn("reading…", "\n".join(lines))
        last = next(line for line in lines if "  LAST" in line)
        self.assertEqual(last[1:-1].strip(), "LAST")

    def test_a_successful_poll_keeps_the_status_clear(self) -> None:
        session = self.session()
        started, _ = session._start(
            ScreenState(), ScriptedWorker([]), tui.REFRESH, None, initial=True
        )
        ready = session._apply(started, tui.REFRESH, STATUS)
        polled = session._apply(ready, tui.REFRESH, STATUS)
        self.assertIs(polled.phase, Phase.READY)
        self.assertIsNone(polled.status)
        self.assertIs(polled.status_kind, StatusKind.NONE)
        self.assertIsNone(polled.status_at)
        self.assertNotIn("reading…", "\n".join(render(polled, 80, 20, color=False)))

    def test_a_switch_result_still_shows_its_status(self) -> None:
        state = ScreenState(
            phase=Phase.BUSY,
            page=Page.INPUT,
            monitor=TARGET,
            active=InputSource(0x0F),
            selected=2,
            busy_action="switch tb",
            status="switching to tb…",
            status_at="11:42:07",
        )
        result = SwitchResult(
            TARGET,
            InputSource(0x19),
            InputSource(0x0F),
            InputSource(0x19),
            True,
            Outcome.SUCCESS,
        )
        updated = self.session()._apply(state, tui.SWITCH, result)
        self.assertEqual(updated.status, "switched to tb (0x19)")
        self.assertIs(updated.status_kind, StatusKind.OK)
        self.assertIsNotNone(updated.status_at)
        self.assertIn(
            "switched to tb (0x19)", "\n".join(render(updated, 80, 20, color=False))
        )

    def test_a_failed_read_still_sets_its_error_status(self) -> None:
        session = self.session()
        started, _ = session._start(
            ScreenState(), ScriptedWorker([]), tui.REFRESH, None, initial=True
        )
        failed = session._apply(started, tui.REFRESH, MonitorCtlError("ddcutil timed out"))
        self.assertEqual(failed.status, "ddcutil timed out")
        self.assertIs(failed.status_kind, StatusKind.ERROR)
        self.assertIsNotNone(failed.status_at)

    def test_the_settings_page_shows_no_pending_changes_after_a_read(self) -> None:
        state = ScreenState(
            phase=Phase.LOADING,
            page=Page.SETTINGS,
            info=INFO_DATA,
            monitor=TARGET,
            status="reading…",
            status_at="11:42:07",
        )
        updated = self.session()._apply(state, tui.REFRESH, STATUS)
        self.assertIs(updated.page, Page.SETTINGS)
        self.assertIsNone(updated.status)
        text = "\n".join(render(updated, 80, 20, color=False))
        self.assertIn("no pending changes", text)
        self.assertNotIn("reading…", text)


class MenuPageChangeTest(unittest.TestCase):
    """T-2021, REQ-TUI-016: a page change closes the menu, failed fetch included."""

    def test_t2021_a_page_change_closes_the_menu(self) -> None:
        clock = FakeClock()
        worker = ScriptedWorker(
            [
                ("info", INFO_DATA),
                None,
                ("info", MonitorCtlError("the device is busy")),
            ]
        )
        out = io.StringIO()
        session = ScriptedSession(
            keys=[
                ["menu", "down", "enter"],
                ["menu"],
                [],
                ["quit"],
            ],
            ops=FakeOps(),
            stdin=io.StringIO(),
            stdout=out,
            clock=clock.time,
            sleep_fn=clock.sleep,
            poll_interval_s=5.0,
            color=False,
        )
        with mock.patch("monitorctl.tui._Worker", lambda ops: worker):
            code = session.run()
        self.assertEqual(code, 0)
        frames = [chunk for chunk in out.getvalue().split(tui.CURSOR_HOME) if chunk]
        self.assertTrue(
            any("j/k move  enter open  esc/m back  q quit" in frame for frame in frames),
            "the menu-open frame was drawn before the result arrived",
        )
        last = frames[-1]
        footer = last.split("\n")[-2]
        self.assertIn("INPUT", last)
        self.assertIn("the device is busy", last)
        self.assertIn("m menu  enter switch  o off  a auto:on  q quit", footer)
        self.assertNotIn("[input]", footer)
        self.assertNotIn("▸", footer)
        self.assertNotIn("j/k move", footer)


class MenuDuringLoadingTest(unittest.TestCase):
    """REQ-TUI-014: opening the menu while LOADING keeps the one initial read."""

    def test_m_during_loading_does_not_duplicate_the_initial_read(self) -> None:
        clock = FakeClock()
        worker = ScriptedWorker([None, ("refresh", STATUS), None])
        out = io.StringIO()
        session = ScriptedSession(
            keys=[["menu"], [], ["quit"]],
            ops=FakeOps(),
            stdin=io.StringIO(),
            stdout=out,
            clock=clock.time,
            sleep_fn=clock.sleep,
            poll_interval_s=5.0,
            color=False,
        )
        with mock.patch("monitorctl.tui._Worker", lambda ops: worker):
            code = session.run()
        self.assertEqual(code, 0)
        self.assertEqual(worker.submitted, [tui.REFRESH])
        frames = [chunk for chunk in out.getvalue().split(tui.CURSOR_HOME) if chunk]
        self.assertTrue(any("  MENU" in frame for frame in frames))
        self.assertTrue(
            any("  MENU" in frame and "[..]" in frame for frame in frames),
            "the menu page carries the LOADING badge",
        )


class PowerKeyTest(unittest.TestCase):
    """T-6012, REQ-PWR-010: o opens the confirm; only y acts."""

    def state(self, **kwargs) -> ScreenState:
        options = {
            "phase": Phase.READY,
            "page": Page.INPUT,
            "monitor": TARGET,
            "active": InputSource(0x0F),
            "selected": 1,
        }
        options.update(kwargs)
        return ScreenState(**options)

    def test_o_and_y_are_ordinary_decoded_keys(self) -> None:
        self.assertEqual(tui.decode_keys(b"o"), ["off"])
        self.assertEqual(tui.decode_keys(b"y"), ["confirm"])
        self.assertEqual(tui.decode_keys(b"oy"), ["off", "confirm"])

    def test_o_opens_the_confirm_without_an_action(self) -> None:
        outcome = tui.handle_key(self.state(), "off")
        self.assertTrue(outcome.state.confirm_power)
        self.assertIsNone(outcome.action)
        self.assertIsNone(outcome.target)

    def test_y_queues_exactly_one_off_action(self) -> None:
        confirming = tui.handle_key(self.state(), "off").state
        outcome = tui.handle_key(confirming, "confirm")
        self.assertFalse(outcome.state.confirm_power)
        self.assertEqual(outcome.action, tui.OFF)
        self.assertEqual(outcome.target, PowerMode(POWER_OFF))

    def test_y_without_a_prompt_does_nothing(self) -> None:
        self.assertIsNone(tui.handle_key(self.state(), "confirm").action)

    def test_any_other_key_cancels_and_is_consumed(self) -> None:
        for key in (
            "quit",
            "escape",
            "menu",
            "help",
            "down",
            "up",
            "enter",
            "refresh",
            "auto",
            "off",
            "x",
        ):
            with self.subTest(key=key):
                confirming = tui.handle_key(self.state(), "off").state
                outcome = tui.handle_key(confirming, key)
                self.assertFalse(outcome.state.confirm_power)
                self.assertIs(outcome.state.page, Page.INPUT)
                self.assertIsNone(outcome.action)
                self.assertFalse(outcome.quit, "the key was consumed")

    def test_q_needs_a_second_press_to_quit(self) -> None:
        confirming = tui.handle_key(self.state(), "off").state
        first = tui.handle_key(confirming, "quit")
        self.assertFalse(first.quit)
        second = tui.handle_key(first.state, "quit")
        self.assertTrue(second.quit)

    def test_ctrl_c_quits_immediately_while_confirming(self) -> None:
        self.assertEqual(tui.decode_keys(b"\x03"), ["interrupt"])
        confirming = tui.handle_key(self.state(), "off").state
        self.assertTrue(tui.handle_key(confirming, "interrupt").quit)

    def test_a_second_o_cancels_the_prompt(self) -> None:
        confirming = tui.handle_key(self.state(), "off").state
        cancelled = tui.handle_key(confirming, "off")
        self.assertFalse(cancelled.state.confirm_power)
        self.assertIsNone(cancelled.action)

    def test_o_is_ignored_elsewhere(self) -> None:
        states = {
            "info": self.state(page=Page.INFO),
            "settings": self.state(page=Page.SETTINGS),
            "help": self.state(page=Page.HELP),
            "busy": self.state(phase=Phase.BUSY),
            "panel off": self.state(phase=Phase.PANEL_OFF),
            "loading": self.state(phase=Phase.LOADING),
        }
        for name, state in states.items():
            with self.subTest(state=name):
                outcome = tui.handle_key(state, "off")
                self.assertFalse(outcome.state.confirm_power)
                self.assertIsNone(outcome.action)


class PowerTransitionTest(unittest.TestCase):
    """T-6021, REQ-PWR-011: PANEL_OFF is only for an off success/no-op/unobserved."""

    def session(self) -> tui._Session:
        clock = FakeClock()
        return tui._Session(
            ops=FakeOps(),
            stdin=io.StringIO(),
            stdout=io.StringIO(),
            clock=clock.time,
            sleep_fn=clock.sleep,
            poll_interval_s=5.0,
            color=False,
        )

    def state(self, **kwargs) -> ScreenState:
        options = {
            "phase": Phase.BUSY,
            "page": Page.INPUT,
            "monitor": TARGET,
            "active": InputSource(0x0F),
            "selected": 1,
            "info": INFO_DATA,
            "busy_action": "power off",
        }
        options.update(kwargs)
        return ScreenState(**options)

    def result(self, outcome: Outcome, observed, *, verified: bool, changed: bool):
        return PowerResult(
            TARGET,
            PowerMode(POWER_OFF),
            PowerMode(0x01),
            observed,
            changed,
            verified,
            outcome,
        )

    def test_verified_success_enters_panel_off(self) -> None:
        updated = self.session()._apply(
            self.state(), tui.OFF, self.result(
                Outcome.SUCCESS, PowerMode(0x04), verified=True, changed=True
            )
        )
        self.assertIs(updated.phase, Phase.PANEL_OFF)
        self.assertEqual(updated.status, "panel off")
        self.assertIs(updated.status_kind, StatusKind.OK)
        self.assertIsNone(updated.info)

    def test_unverified_success_enters_panel_off(self) -> None:
        updated = self.session()._apply(
            self.state(), tui.OFF, self.result(
                Outcome.SUCCESS, None, verified=False, changed=True
            )
        )
        self.assertIs(updated.phase, Phase.PANEL_OFF)
        self.assertEqual(updated.status, "panel off (sent, not verified)")
        self.assertIs(updated.status_kind, StatusKind.OK)

    def test_a_noop_enters_panel_off(self) -> None:
        updated = self.session()._apply(
            self.state(), tui.OFF, PowerResult(
                TARGET,
                PowerMode(POWER_OFF),
                PowerMode(POWER_OFF),
                PowerMode(POWER_OFF),
                False,
                True,
                Outcome.NOOP,
            )
        )
        self.assertIs(updated.phase, Phase.PANEL_OFF)
        self.assertEqual(updated.status, "panel off")
        self.assertIs(updated.status_kind, StatusKind.OK)

    def test_a_readable_non_target_stays_ready(self) -> None:
        updated = self.session()._apply(
            self.state(), tui.OFF, self.result(
                Outcome.INDETERMINATE, PowerMode(0x01), verified=False, changed=False
            )
        )
        self.assertIs(updated.phase, Phase.READY)
        self.assertIs(updated.status_kind, StatusKind.INDETERMINATE)
        self.assertEqual(
            updated.status,
            "write sent; monitor shows On (0x01), could not verify Off (0x04)",
        )
        self.assertIs(updated.info, INFO_DATA, "the list stays usable")

    def test_an_indeterminate_without_an_observed_value_enters_panel_off(self) -> None:
        updated = self.session()._apply(
            self.state(), tui.OFF, self.result(
                Outcome.INDETERMINATE, None, verified=False, changed=False
            )
        )
        self.assertIs(updated.phase, Phase.PANEL_OFF)
        self.assertEqual(updated.status, "panel may be off (unverified)")
        self.assertIs(updated.status_kind, StatusKind.INDETERMINATE)
        self.assertIsNone(updated.info)

    def test_a_pre_write_error_keeps_the_existing_path(self) -> None:
        updated = self.session()._apply(
            self.state(), tui.OFF, MonitorCtlError("the device is busy")
        )
        self.assertIs(updated.phase, Phase.READY)
        self.assertIs(updated.status_kind, StatusKind.ERROR)
        self.assertIn("the device is busy", updated.status)

    def test_a_missing_monitor_on_a_pre_write_error_is_no_monitor(self) -> None:
        updated = self.session()._apply(
            self.state(), tui.OFF, MonitorNotFoundError("no DDC display answered")
        )
        self.assertIs(updated.phase, Phase.NO_MONITOR)


class RecordingWorker:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, object]] = []

    def submit(self, kind: str, target=None, values=None, base=None) -> None:
        self.jobs.append((kind, target))


class ReconnectTest(unittest.TestCase):
    """T-6013, T-6022, REQ-PWR-011: one reconnect, info cleared, no polling."""

    def session(self, ops: FakeOps | None = None) -> tui._Session:
        clock = FakeClock()
        return tui._Session(
            ops=ops if ops is not None else FakeOps(),
            stdin=io.StringIO(),
            stdout=io.StringIO(),
            clock=clock.time,
            sleep_fn=clock.sleep,
            poll_interval_s=5.0,
            color=False,
        )

    def panel_off(self, **kwargs) -> ScreenState:
        options = {
            "phase": Phase.PANEL_OFF,
            "page": Page.INPUT,
            "monitor": TARGET,
            "active": InputSource(0x0F),
            "selected": 1,
            "info": INFO_DATA,
            "status": "panel off",
            "status_kind": StatusKind.OK,
        }
        options.update(kwargs)
        return ScreenState(**options)

    def no_monitor(self, **kwargs) -> ScreenState:
        options = {
            "phase": Phase.NO_MONITOR,
            "page": Page.INPUT,
            "monitor": TARGET,
            "selected": 1,
            "info": INFO_DATA,
        }
        options.update(kwargs)
        return ScreenState(**options)

    def test_r_requests_one_reconnect(self) -> None:
        outcome = tui.handle_key(self.panel_off(), "refresh")
        self.assertEqual(outcome.action, tui.RECONNECT)

    def test_r_queues_one_reconnect_from_every_page_in_panel_off(self) -> None:
        for page in MENU_PAGES:
            outcome = tui.handle_key(self.panel_off(page=page), "refresh")
            with self.subTest(page=page):
                self.assertEqual(outcome.action, tui.RECONNECT)
                self.assertIsNone(outcome.target)

    def test_r_queues_one_reconnect_from_every_page_in_no_monitor(self) -> None:
        for page in MENU_PAGES:
            outcome = tui.handle_key(self.no_monitor(page=page), "refresh")
            with self.subTest(page=page):
                self.assertEqual(outcome.action, tui.RECONNECT)
                self.assertIsNone(outcome.target)

    def test_o_is_ignored_in_panel_off(self) -> None:
        outcome = tui.handle_key(self.panel_off(), "off")
        self.assertIsNone(outcome.action)
        self.assertFalse(outcome.state.confirm_power)

    def test_reconnect_starts_as_busy(self) -> None:
        worker = RecordingWorker()
        state, pending = self.session()._start(
            self.panel_off(), worker, tui.RECONNECT, None
        )
        self.assertTrue(pending)
        self.assertIs(state.phase, Phase.BUSY)
        self.assertEqual(state.busy_action, "reconnect")
        self.assertIsNone(state.status)
        self.assertEqual(worker.jobs, [(tui.RECONNECT, None)])

    def test_reconnect_success_clears_info_and_returns_ready(self) -> None:
        updated = self.session()._apply(
            self.panel_off(phase=Phase.BUSY, busy_action="reconnect"),
            tui.RECONNECT,
            STATUS,
        )
        self.assertIs(updated.phase, Phase.READY)
        self.assertIs(updated.page, Page.INPUT)
        self.assertIsNone(updated.info)
        self.assertIs(updated.status_kind, StatusKind.OK)
        self.assertEqual(updated.status, "reconnected to dp (0x0f)")

    def test_reconnect_failure_stays_in_panel_off(self) -> None:
        updated = self.session()._apply(
            self.panel_off(phase=Phase.BUSY, busy_action="reconnect"),
            tui.RECONNECT,
            MonitorNotFoundError("no DDC display answered"),
        )
        self.assertIs(updated.phase, Phase.PANEL_OFF)
        self.assertIsNot(updated.phase, Phase.NO_MONITOR)
        self.assertEqual(updated.status, "still no answer")
        self.assertIs(updated.status_kind, StatusKind.INDETERMINATE)
        self.assertIsNone(updated.status_at)

    def test_no_monitor_reconnect_starts_as_busy(self) -> None:
        worker = RecordingWorker()
        state, pending = self.session()._start(
            self.no_monitor(), worker, tui.RECONNECT, None
        )
        self.assertTrue(pending)
        self.assertIs(state.phase, Phase.BUSY)
        self.assertEqual(state.busy_action, "reconnect")
        self.assertIsNone(state.status)
        self.assertEqual(worker.jobs, [(tui.RECONNECT, None)])

    def test_no_monitor_reconnect_success_returns_ready_on_input(self) -> None:
        session = self.session()
        started, _ = session._start(
            self.no_monitor(page=Page.SETTINGS), RecordingWorker(), tui.RECONNECT, None
        )
        updated = session._apply(started, tui.RECONNECT, STATUS)
        self.assertIs(updated.phase, Phase.READY)
        self.assertIs(updated.page, Page.INPUT)
        self.assertIsNone(updated.info)
        self.assertIs(updated.status_kind, StatusKind.OK)
        self.assertEqual(updated.status, "reconnected to dp (0x0f)")

    def test_no_monitor_reconnect_failure_stays_no_monitor(self) -> None:
        session = self.session()
        started, _ = session._start(
            self.no_monitor(page=Page.SETTINGS),
            RecordingWorker(),
            tui.RECONNECT,
            None,
        )
        updated = session._apply(
            started, tui.RECONNECT, MonitorNotFoundError("no DDC display answered")
        )
        self.assertIs(updated.phase, Phase.NO_MONITOR)
        self.assertIsNot(updated.phase, Phase.PANEL_OFF)
        self.assertIs(updated.page, Page.SETTINGS)
        self.assertEqual(updated.status, "still no answer")
        self.assertIs(updated.status_kind, StatusKind.INDETERMINATE)

    def test_a_reconnect_started_from_a_non_input_page_still_ends_on_input(self) -> None:
        for phase in (Phase.NO_MONITOR, Phase.PANEL_OFF):
            for page in (Page.INFO, Page.SETTINGS, Page.HELP):
                if phase is Phase.NO_MONITOR:
                    base = self.no_monitor(page=page)
                else:
                    base = self.panel_off(page=page)
                session = self.session()
                started, _ = session._start(
                    base, RecordingWorker(), tui.RECONNECT, None
                )
                updated = session._apply(started, tui.RECONNECT, STATUS)
                with self.subTest(phase=phase, page=page):
                    self.assertIs(updated.phase, Phase.READY)
                    self.assertIs(updated.page, Page.INPUT)
                    self.assertIsNone(updated.info)

    def test_panel_off_auto_refresh_is_suspended(self) -> None:
        session = self.session()
        self.assertFalse(session._auto_allowed(self.panel_off()))

    def test_confirm_auto_refresh_is_suspended(self) -> None:
        session = self.session()
        state = ScreenState(
            phase=Phase.READY, page=Page.INPUT, monitor=TARGET, confirm_power=True
        )
        self.assertFalse(session._auto_allowed(state))


class PowerLoopTest(unittest.TestCase):
    """T-6013, REQ-PWR-011: fake-clock sessions prove no hidden poll."""

    def run_session(self, ops: FakeOps, script, poll_interval_s: float = 5.0):
        clock = FakeClock(real_scale=0.05)
        terminal = FakeTTY(clock=clock, script=script)
        code = tui.run(
            ops=ops,
            stdin=terminal,
            stdout=terminal,
            clock=clock.time,
            sleep=clock.sleep,
            poll_interval_s=poll_interval_s,
        )
        return code, terminal

    def test_no_poll_while_the_confirm_is_open(self) -> None:
        ops = FakeOps(status=lambda: STATUS)
        # The first `q` only cancels the prompt, so a second one quits.
        code, _ = self.run_session(
            ops, script=((1.0, b"o"), (7.0, b"q"), (8.0, b"q"))
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("status"), 1)
        self.assertEqual(ops.count("power"), 0)

    def test_no_poll_in_panel_off_after_a_successful_off(self) -> None:
        ops = FakeOps(status=lambda: STATUS)
        code, _ = self.run_session(
            ops, script=((1.0, b"o"), (1.4, b"y"), (9.0, b"q"))
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("power"), 1)
        self.assertEqual(ops.power_targets, [PowerMode(POWER_OFF)])
        self.assertEqual(ops.count("status"), 1, "no poll after PANEL_OFF")

    def test_r_runs_one_reconnect(self) -> None:
        ops = FakeOps(status=lambda: STATUS)
        code, terminal = self.run_session(
            ops,
            script=((1.0, b"o"), (1.4, b"y"), (4.0, b"r"), (9.0, b"q")),
        )
        self.assertEqual(code, 0)
        self.assertEqual(ops.count("power"), 1)
        self.assertEqual(ops.count("status"), 2, "initial refresh plus one reconnect")
        last = next(
            chunk for chunk in reversed(terminal.written) if chunk.startswith("\x1b[H")
        )
        self.assertIn("reconnected to dp (0x0f)", last)
        self.assertIn("INPUT", last)


class TerminalRestoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.master, slave = pty.openpty()
        self.stream = io.TextIOWrapper(io.FileIO(slave, "r+"), write_through=True)
        self.termios = FakeTermios()
        patcher = mock.patch("monitorctl.tui.termios", self.termios)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.stream.close)
        self.addCleanup(os.close, self.master)

    def session(self, terminal: WrappedTty, keys: bytes | None) -> int:
        codes: list[int] = []

        def target() -> None:
            codes.append(tui.run(ops=FakeOps(), stdin=terminal, stdout=terminal))

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        time.sleep(0.2)
        if keys:
            if keys == b"\x03":
                attributes = termios.tcgetattr(self.stream.fileno())
                attributes[3] &= ~termios.ISIG
                termios.tcsetattr(self.stream.fileno(), termios.TCSANOW, attributes)
            os.write(self.master, keys)
        thread.join(3.0)
        self.assertFalse(thread.is_alive())
        return codes[0]

    def assert_restored(self, terminal: WrappedTty) -> None:
        self.assertIn(("get", self.stream.fileno()), self.termios.calls)
        self.assertTrue(any(call[0] == "set" for call in self.termios.calls))
        self.assertIn(tui.LEAVE_SCREEN, terminal.text())
        self.assertIn(tui.SHOW_CURSOR, terminal.text())

    def test_quit(self) -> None:
        terminal = WrappedTty(self.stream)
        self.assertEqual(self.session(terminal, b"q"), 0)
        self.assert_restored(terminal)

    def test_ctrl_c(self) -> None:
        terminal = WrappedTty(self.stream)
        self.assertEqual(self.session(terminal, b"\x03"), 0)
        self.assert_restored(terminal)

    def test_exception(self) -> None:
        terminal = WrappedTty(self.stream, fail_on_write=1)
        self.assertEqual(self.session(terminal, None), 1)
        self.assert_restored(terminal)


class ColorPolicyTest(unittest.TestCase):
    def test_colour_needs_a_tty_and_a_sane_environment(self) -> None:
        terminal = FakeTTY()
        with mock.patch.dict(os.environ, {"TERM": "xterm-256color"}, clear=True):
            self.assertTrue(tui._color_allowed(terminal))
        with mock.patch.dict(os.environ, {"TERM": "xterm", "NO_COLOR": "1"}, clear=True):
            self.assertFalse(tui._color_allowed(terminal))
        with mock.patch.dict(os.environ, {"TERM": "dumb"}, clear=True):
            self.assertFalse(tui._color_allowed(terminal))
        with mock.patch.dict(os.environ, {"TERM": "xterm"}, clear=True):
            self.assertFalse(tui._color_allowed(io.StringIO()))


class PipeTest(unittest.TestCase):
    def test_pipe_is_not_a_terminal(self) -> None:
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("")), mock.patch("sys.stdout", stdout):
            with mock.patch("sys.stderr", stderr):
                code = cli.main([])
        self.assertEqual(code, 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("usage", stderr.getvalue())
        self.assertNotIn(tui.ENTER_SCREEN, stdout.getvalue())


class PtyTest(unittest.TestCase):
    def test_session_on_a_real_pty(self) -> None:
        master, slave = pty.openpty()
        set_size(slave)
        terminal = io.TextIOWrapper(io.FileIO(slave, "r+"), write_through=True)
        ops = FakeOps()
        chunks: list[bytes] = []
        codes: list[int] = []

        def reader() -> None:
            with contextlib.suppress(OSError):
                while True:
                    chunk = os.read(master, 65536)
                    if not chunk:
                        return
                    chunks.append(chunk)

        def session() -> None:
            codes.append(tui.run(ops=ops, stdin=terminal, stdout=terminal))

        reader_thread = threading.Thread(target=reader, daemon=True)
        session_thread = threading.Thread(target=session, daemon=True)
        reader_thread.start()
        session_thread.start()
        try:
            time.sleep(0.4)
            os.write(master, b"j")
            time.sleep(0.2)
            os.write(master, b"\r")
            time.sleep(0.4)
            os.write(master, b"q")
            session_thread.join(5.0)
            self.assertFalse(session_thread.is_alive())
        finally:
            terminal.close()
            os.close(master)
        output = b"".join(chunks).decode("utf-8", "replace")
        self.assertIn("monitorctl", output)
        self.assertIn("INPUT", output)
        self.assertEqual(codes, [0])
        self.assertEqual(len(ops.targets()), 1)
        self.assertEqual(ops.targets()[0], InputSource(0x11))


if __name__ == "__main__":
    unittest.main()
