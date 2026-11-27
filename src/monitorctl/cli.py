"""argv grammar, result rendering, and the process exit code."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from monitorctl import __version__, tui
from monitorctl.ddc import DdcUtil, Runner, default_runner
from monitorctl.ops import DEFAULT_BUDGET_S, DEFAULT_LOCK_TIMEOUT_S, Ops
from monitorctl.types import (
    POWER_OFF,
    SETTINGS_MAX,
    SETTINGS_NAMES,
    AmbiguousMonitorError,
    DdcAccessError,
    DdcBusyError,
    DdcCommandError,
    DdcMissingError,
    DdcTimeoutError,
    DdcUnparseableError,
    DdcVersionError,
    FeatureSample,
    InfoData,
    InputSource,
    MonitorCtlError,
    MonitorInfo,
    MonitorNotFoundError,
    Outcome,
    PanelInfo,
    PowerMode,
    PowerResult,
    SetResult,
    SwitchResult,
    UnsupportedFeatureError,
    UsageError,
    feature_sample,
    parse_feature_name,
    parse_input_name,
    parse_power_name,
    power_name,
)

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_NOT_FOUND = 3
EXIT_AMBIGUOUS = 4
EXIT_DDC_MISSING = 5
EXIT_ACCESS = 6
EXIT_BUSY = 7
EXIT_FAILED = 8
EXIT_REJECTED = 9
EXIT_INDETERMINATE = 10

DEFAULT_POLL_INTERVAL_S = 5.0

DEBUG_ENV = "MONITORCTL_DEBUG"
I2C_PREFIX = "/dev/i2c-"
VERIFY_FAILURE = "no reply to VCP 0x60"
DASH = "—"
INFO_LABEL_WIDTH = 9

USAGE_SUMMARY = (
    "usage: monitorctl {status|info|set <feature> <value>|switch <input>|off"
    " [--standby]|detect|tui} [--json] [--serial SERIAL]"
)

HELP_TEXT = """monitorctl — control the Dell U2725QE over DDC/CI

usage:
  monitorctl status                     report the active input
  monitorctl info                       panel, link and feature details
  monitorctl set <feature> <value>      write one feature
  monitorctl switch <input>             activate an input
  monitorctl off [--standby]            power the panel off, or set standby
  monitorctl detect                     list DDC displays, mark the target

inputs:  dp (0x0f)   hdmi (0x11)   tb (0x19)
aliases: displayport, dp1 | hdmi1 | thunderbolt, tb4
features: brightness (0x10)   contrast (0x12)   volume (0x62), value 0..100

options:
  --json                machine-readable output (one object)
  --serial SERIAL       target this EDID serial (default 6GBQPF4)
  --budget SECS         total deadline (default 25)
  --lock-timeout SECS   wait for another instance (default 10, 0 = fail fast)
  --standby             with off only: write 0x02 (standby) instead of 0x04 (off)
  --version             print version
  -h, --help            this text

exit codes:
  0 ok · 2 usage · 3 no monitor · 4 ambiguous · 5 ddcutil missing/unsupported
  6 permission · 7 busy · 8 not read or refused before the change · 9 rejected
  10 indeterminate

notes:
  Already on the target is success with no write.
  10 means the write may have landed: re-run the same command, it is safe.
  Exception: after an off exit 10, do not re-run; use the monitor's power button.
  After off the panel stops answering DDC/CI; a silent acknowledged write is
  still exit 0. The monitor's power button is the wake path.
  A monitor asleep on, or showing, the other host may need the OSD.
  --standby is accepted only with off; bare --standby is a usage error."""

INPUTS_HINT = "inputs: dp (0x0f)  hdmi (0x11)  tb (0x19)"
FEATURES_HINT = "features: brightness (0x10)  contrast (0x12)  volume (0x62)"
POWER_HINT = "off takes no argument; use --standby for standby"
STANDBY_HINT = "--standby is accepted only with off"


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise UsageError(message)


def _positive_seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text}") from None
    if not value > 0 or value == float("inf"):
        raise argparse.ArgumentTypeError(f"must be a positive number: {text}")
    return value


def _non_negative_seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number: {text}") from None
    if value < 0 or value == float("inf"):
        raise argparse.ArgumentTypeError(f"must be zero or more: {text}")
    return value


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = _Parser(prog="monitorctl", add_help=False, allow_abbrev=False)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--serial", metavar="SERIAL")
    parser.add_argument(
        "--budget", type=_positive_seconds, default=DEFAULT_BUDGET_S, metavar="SECS"
    )
    parser.add_argument(
        "--lock-timeout",
        type=_non_negative_seconds,
        default=DEFAULT_LOCK_TIMEOUT_S,
        metavar="SECS",
    )
    parser.add_argument(
        "--poll-interval",
        type=_positive_seconds,
        default=DEFAULT_POLL_INTERVAL_S,
        metavar="SECS",
    )
    parser.add_argument("--no-color", action="store_true")
    parser.add_argument("--standby", action="store_true")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("-h", "--help", action="store_true")
    parser.add_argument("command", nargs="?")
    parser.add_argument("input", nargs="?")
    parser.add_argument("value", nargs="?")
    try:
        return parser.parse_args(argv)
    except argparse.ArgumentError as exc:
        raise UsageError(str(exc)) from exc


def main(
    argv: Sequence[str] | None = None,
    *,
    runner: Runner | None = None,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
    lock_path: Path | None = None,
) -> int:
    try:
        args = _parse(argv)
    except UsageError as exc:
        _print_usage_error(exc)
        return EXIT_USAGE
    if args.help:
        print(HELP_TEXT)
        return EXIT_OK
    if args.version:
        print(f"monitorctl {__version__}")
        return EXIT_OK
    try:
        return _dispatch(args, runner=runner, clock=clock, sleep=sleep, lock_path=lock_path)
    except UsageError as exc:
        _print_usage_error(exc)
        return EXIT_USAGE
    except KeyboardInterrupt:
        print("monitorctl: interrupted", file=sys.stderr)
        return EXIT_FAILED
    except Exception as exc:
        return _report_internal(args, exc)


def _dispatch(
    args: argparse.Namespace,
    *,
    runner: Runner | None,
    clock: Callable[[], float] | None,
    sleep: Callable[[float], None] | None,
    lock_path: Path | None,
) -> int:
    command = args.command
    if args.standby and command != "off":
        raise UsageError(STANDBY_HINT)
    if command is None:
        if args.json:
            raise UsageError("--json needs a command")
        if not _is_tty():
            raise UsageError("no command given")
        return _run_tui(args, runner=runner, clock=clock, sleep=sleep, lock_path=lock_path)
    if command == "tui":
        return _run_tui(args, runner=runner, clock=clock, sleep=sleep, lock_path=lock_path)
    if command not in ("status", "info", "set", "switch", "detect", "off"):
        raise UsageError(f"unknown command '{command}'")
    ops = _build_ops(args, runner=runner, clock=clock, sleep=sleep, lock_path=lock_path)
    handler = {
        "status": _command_status,
        "info": _command_info,
        "set": _command_set,
        "switch": _command_switch,
        "detect": _command_detect,
        "off": _command_off,
    }
    try:
        return handler[command](args, ops)
    except UsageError:
        raise
    except MonitorCtlError as exc:
        return _report_failure(args, command, exc)


def _build_ops(
    args: argparse.Namespace,
    *,
    runner: Runner | None,
    clock: Callable[[], float] | None,
    sleep: Callable[[float], None] | None,
    lock_path: Path | None,
) -> Ops:
    ddc = DdcUtil(runner if runner is not None else default_runner)
    return Ops(
        ddc,
        clock=clock if clock is not None else time.monotonic,
        sleep=sleep if sleep is not None else time.sleep,
        lock_path=lock_path,
        budget_s=args.budget,
        lock_timeout_s=args.lock_timeout,
    )


def _command_status(args: argparse.Namespace, ops: Ops) -> int:
    _reject_extra_input(args)
    result = ops.status(args.serial)
    if args.json:
        _emit_json(
            _payload(
                "status",
                result.outcome,
                monitor=result.monitor,
                observed=result.input,
            )
        )
    else:
        print(_input_text(result.input))
    return EXIT_OK


def _command_info(args: argparse.Namespace, ops: Ops) -> int:
    _reject_extra_input(args)
    info = ops.info(args.serial)
    if args.json:
        _emit_json(_payload("info", Outcome.SUCCESS, monitor=info.monitor, info=info))
    else:
        for line in _info_lines(info):
            print(line)
    return EXIT_OK


def _command_switch(args: argparse.Namespace, ops: Ops) -> int:
    target = _target(args)
    result = ops.switch(args.serial, target)
    if args.json:
        _emit_json(_switch_payload(args, target, result))
    else:
        print(_switch_text(result))
    return _write_exit(result.outcome)


def _command_set(args: argparse.Namespace, ops: Ops) -> int:
    code, value = _settings_request(args)
    result = ops.set_features(args.serial, {code: value})
    if args.json:
        _emit_json(_set_payload(result))
    else:
        print(_set_text(result, code))
    return _write_exit(result.outcome)


def _command_off(args: argparse.Namespace, ops: Ops) -> int:
    if args.input is not None or args.value is not None:
        raise UsageError(POWER_HINT)
    target = parse_power_name("standby" if args.standby else "off")
    if target is None:
        raise UsageError(STANDBY_HINT)
    result = ops.set_power(args.serial, target)
    if args.json:
        _emit_json(_power_payload(result))
    else:
        print(_power_line(result))
    return _write_exit(result.outcome)


def _command_detect(args: argparse.Namespace, ops: Ops) -> int:
    _reject_extra_input(args)
    displays, target = ops.detect(args.serial)
    if args.json:
        _emit_json(
            _payload(
                "detect",
                Outcome.SUCCESS,
                monitor=target,
                displays=displays,
                target=target,
            )
        )
    else:
        for index, monitor in enumerate(displays, start=1):
            marker = "*" if monitor is target else "-"
            print(
                f"{marker} {index}  {monitor.mfg}:{monitor.model}:{monitor.serial}"
                f"  bus {I2C_PREFIX}{monitor.bus}  {monitor.connector}"
            )
    return EXIT_OK


def _target(args: argparse.Namespace) -> InputSource:
    if args.input is None:
        raise UsageError("switch needs an input", hint=INPUTS_HINT)
    target = parse_input_name(args.input)
    if target is None:
        raise UsageError(f"unknown input '{args.input}'", hint=INPUTS_HINT)
    return target


def _settings_request(args: argparse.Namespace) -> tuple[int, int]:
    if args.input is None:
        raise UsageError("set needs a feature", hint=FEATURES_HINT)
    code = parse_feature_name(args.input)
    if code is None:
        raise UsageError(f"unknown feature '{args.input}'", hint=FEATURES_HINT)
    if args.value is None:
        raise UsageError("set needs a value", hint=FEATURES_HINT)
    try:
        value = int(args.value.strip(), 10)
    except ValueError:
        raise UsageError(f"not a number: {args.value}") from None
    if not 0 <= value <= SETTINGS_MAX:
        raise UsageError(f"value must be 0..{SETTINGS_MAX}: {args.value}")
    return code, value


def _reject_extra_input(args: argparse.Namespace) -> None:
    if args.input is not None:
        raise UsageError(f"unexpected argument '{args.input}'")
    if args.value is not None:
        raise UsageError(f"unexpected argument '{args.value}'")


def _write_exit(outcome: Outcome) -> int:
    if outcome is Outcome.REJECTED:
        return EXIT_REJECTED
    if outcome is Outcome.INDETERMINATE:
        return EXIT_INDETERMINATE
    return EXIT_OK


def _input_text(source: InputSource) -> str:
    return f"{source.name} (0x{source.vcp:02x})"


def _switch_text(result: SwitchResult) -> str:
    if result.outcome is Outcome.SUCCESS:
        return f"switched to {_input_text(result.requested)}"
    if result.outcome is Outcome.NOOP:
        return f"already on {_input_text(result.requested)}"
    if result.outcome is Outcome.REJECTED and result.observed is not None:
        return (
            f"monitor shows {_input_text(result.observed)},"
            f" requested {_input_text(result.requested)}"
        )
    return f"write sent; could not verify: {VERIFY_FAILURE}"


def _payload(
    command: str,
    outcome: Outcome,
    *,
    monitor: MonitorInfo | None = None,
    requested: InputSource | None = None,
    previous: InputSource | None = None,
    observed: InputSource | None = None,
    changed: bool = False,
    displays: Sequence[MonitorInfo] = (),
    target: MonitorInfo | None = None,
    info: InfoData | None = None,
    power: dict[str, object] | None = None,
    error: dict[str, str] | None = None,
) -> dict[str, object]:
    return {
        "ok": outcome in (Outcome.SUCCESS, Outcome.NOOP),
        "command": command,
        "outcome": outcome.name.lower(),
        "monitor": _monitor_json(monitor),
        "requested": _input_json(requested),
        "previous": _input_json(previous),
        "observed": _input_json(observed),
        "changed": changed,
        "displays": [
            {**_monitor_json(monitor), "target": monitor is target} for monitor in displays
        ],
        "info": _info_json(info),
        "power": power,
        "error": error,
    }


def _switch_payload(
    args: argparse.Namespace, target: InputSource, result: SwitchResult
) -> dict[str, object]:
    error = None
    if result.outcome is Outcome.REJECTED and result.observed is not None:
        error = {
            "code": "rejected",
            "message": _switch_text(result).replace("\n", " "),
        }
    elif result.outcome is Outcome.INDETERMINATE:
        error = {"code": "verify_failed", "message": "no readable reply after the write"}
    return _payload(
        "switch",
        result.outcome,
        monitor=result.monitor,
        requested=target,
        previous=result.previous,
        observed=result.observed,
        changed=result.changed,
        error=error,
    )


def _set_payload(result: SetResult) -> dict[str, object]:
    error = None
    if result.outcome is Outcome.REJECTED:
        error = {
            "code": "rejected",
            "message": "the panel kept a different value",
        }
    elif result.outcome is Outcome.INDETERMINATE:
        error = {"code": "verify_failed", "message": "no readable reply after the write"}
    return _payload(
        "set",
        result.outcome,
        monitor=result.info.monitor,
        changed=result.changed,
        info=result.info,
        error=error,
    )


def _power_payload(result: PowerResult) -> dict[str, object]:
    error = None
    if result.outcome is Outcome.REJECTED:
        error = {"code": "rejected", "message": _power_line(result)}
    elif result.outcome is Outcome.INDETERMINATE:
        error = {"code": "verify_failed", "message": _power_error_message(result)}
    return _payload(
        "off",
        result.outcome,
        monitor=result.monitor,
        changed=result.changed,
        power=_power_json(result),
        error=error,
    )


def _power_line(result: PowerResult) -> str:
    requested = _power_display(result.requested)
    requested_hex = _power_hex(result.requested)
    if result.outcome is Outcome.NOOP:
        if result.requested.vcp == POWER_OFF:
            return f"already off ({requested_hex})"
        return f"already on standby ({requested_hex})"
    if result.outcome is Outcome.SUCCESS:
        if result.requested.vcp == POWER_OFF:
            if result.verified:
                return f"powered off ({requested_hex})"
            return f"powered off ({requested_hex}); sent, not verified"
        return f"on standby ({requested_hex})"
    if result.outcome is Outcome.REJECTED and result.observed is not None:
        return (
            f"monitor shows {_power_text_mode(result.observed)},"
            f" requested {requested} ({requested_hex})"
        )
    if result.requested.vcp == POWER_OFF and result.observed is not None:
        return (
            f"write sent; monitor shows {_power_text_mode(result.observed)},"
            f" could not verify {requested} ({requested_hex})"
        )
    return "write sent; could not verify power mode"


def _power_error_message(result: PowerResult) -> str:
    if result.observed is not None:
        return (
            f"write sent; monitor shows {_power_text_mode(result.observed)},"
            f" could not verify {_power_display(result.requested)}"
            f" ({_power_hex(result.requested)})"
        )
    return "power mode not verified"


def _power_json(result: PowerResult) -> dict[str, object]:
    return {
        "requested": _power_mode_json(result.requested),
        "previous": _power_mode_json(result.previous),
        "observed": _power_mode_json(result.observed),
        "verified": result.verified,
    }


def _power_mode_json(mode: PowerMode | None) -> dict[str, object] | None:
    if mode is None:
        return None
    return {"name": mode.name, "vcp": mode.vcp}


def _power_display(mode: PowerMode) -> str:
    return power_name(mode.vcp)


def _power_text_mode(mode: PowerMode) -> str:
    return f"{power_name(mode.vcp)} ({_power_hex(mode)})"


def _power_hex(mode: PowerMode) -> str:
    return f"0x{mode.vcp:02x}"


def _failed_power_json(
    command: str, args: argparse.Namespace
) -> dict[str, object] | None:
    if command != "off":
        return None
    target = parse_power_name("standby" if getattr(args, "standby", False) else "off")
    if target is None:
        return None
    return {
        "requested": _power_mode_json(target),
        "previous": None,
        "observed": None,
        "verified": False,
    }


def _set_text(result: SetResult, code: int) -> str:
    name = SETTINGS_NAMES[code]
    sample = feature_sample(result.info, code)
    if sample is None:
        return f"{name} {DASH}"
    if sample.maximum is None:
        return f"{name} {sample.value}"
    return f"{name} {sample.value} / {sample.maximum}"


def _monitor_json(monitor: MonitorInfo | None) -> dict[str, object] | None:
    if monitor is None:
        return None
    return {
        "mfg": monitor.mfg,
        "model": monitor.model,
        "serial": monitor.serial,
        "bus": f"{I2C_PREFIX}{monitor.bus}",
        "connector": monitor.connector,
    }


def _input_json(source: InputSource | None) -> dict[str, object] | None:
    if source is None:
        return None
    return {"name": source.name, "vcp": source.vcp}


def _info_json(info: InfoData | None) -> dict[str, object] | None:
    if info is None:
        return None
    panel = info.panel
    link = info.link
    return {
        "manufacturer": panel.manufacturer if panel else None,
        "product": panel.product if panel else None,
        "made": panel.made if panel else None,
        "edid": panel.edid if panel else None,
        "size_cm": panel.size if panel else None,
        "mccs": info.mccs,
        "status": link.status if link else None,
        "dpms": link.dpms if link else None,
        "preferred": link.preferred if link else None,
        "features": info.features,
        "brightness": _sample_json(info.brightness),
        "contrast": _sample_json(info.contrast),
        "volume": _sample_json(info.volume),
        "power": None if info.power is None else power_name(info.power.value),
    }


def _sample_json(sample: FeatureSample | None) -> dict[str, int | None] | None:
    if sample is None:
        return None
    return {"value": sample.value, "max": sample.maximum}


def _info_lines(info: InfoData) -> list[str]:
    panel = info.panel
    link = info.link
    return [
        _info_field("monitor", _monitor_text(info.monitor)),
        _info_field(
            "panel",
            f"product {_value_text(panel.product if panel else None)}"
            f"  made {_value_text(panel.made if panel else None)}"
            f"  EDID {_value_text(panel.edid if panel else None)}"
            f"  size {_size_text(panel)}"
            f"  MCCS {_value_text(info.mccs)}",
        ),
        _info_field(
            "link",
            f"{_value_text(link.status if link else None)}"
            f"  dpms {_value_text(link.dpms if link else None)}"
            f"  preferred {_value_text(link.preferred if link else None)}"
            f"  features {_value_text(info.features)}",
        ),
        _info_field(
            "features",
            f"brightness {_sample_text(info.brightness)}"
            f"  contrast {_sample_text(info.contrast)}"
            f"  volume {_sample_text(info.volume)}"
            f"  power {_power_text(info.power)}",
        ),
    ]


def _info_field(label: str, text: str) -> str:
    return f"{label:<{INFO_LABEL_WIDTH}}{text}"


def _monitor_text(monitor: MonitorInfo | None) -> str:
    if monitor is None:
        return DASH
    return (
        f"{monitor.mfg}:{monitor.model}:{monitor.serial}"
        f"   bus {I2C_PREFIX}{monitor.bus}  {monitor.connector}"
    )


def _value_text(value: str | int | None) -> str:
    return DASH if value is None else str(value)


def _size_text(panel: PanelInfo | None) -> str:
    size = panel.size if panel is not None else None
    return DASH if size is None else f"{size} cm"


def _sample_text(sample: FeatureSample | None) -> str:
    if sample is None:
        return DASH
    if sample.maximum is None:
        return str(sample.value)
    return f"{sample.value}/{sample.maximum}"


def _power_text(sample: FeatureSample | None) -> str:
    return DASH if sample is None else power_name(sample.value)


def _emit_json(payload: dict[str, object]) -> None:
    print(json.dumps(payload, separators=(",", ":")))


def _classify(exc: BaseException) -> tuple[int, str, str, str | None]:
    if isinstance(exc, MonitorNotFoundError):
        return EXIT_NOT_FOUND, "monitor_not_found", str(exc), None
    if isinstance(exc, AmbiguousMonitorError):
        return EXIT_AMBIGUOUS, "ambiguous", f"{exc}; pass --serial", None
    if isinstance(exc, DdcMissingError):
        return (
            EXIT_DDC_MISSING,
            "ddcutil_missing",
            str(exc),
            "install ddcutil, then retry",
        )
    if isinstance(exc, DdcVersionError):
        return (
            EXIT_DDC_MISSING,
            "ddcutil_version",
            str(exc),
            "install a ddcutil 3.x release, then retry",
        )
    if isinstance(exc, DdcAccessError):
        return (
            EXIT_ACCESS,
            "permission_denied",
            "permission denied on the i2c device",
            "add the user to group i2c, check the udev rule, then re-login",
        )
    if isinstance(exc, DdcBusyError):
        return EXIT_BUSY, "busy", str(exc), None
    if isinstance(exc, DdcTimeoutError):
        return (
            EXIT_FAILED,
            "ddc_timeout",
            str(exc),
            "wake the monitor or use its OSD, then retry",
        )
    if isinstance(exc, DdcUnparseableError):
        return (
            EXIT_FAILED,
            "unresponsive",
            "no readable reply from the monitor",
            "wake the monitor, then retry; run monitorctl detect to check the link",
        )
    if isinstance(exc, DdcCommandError):
        return (
            EXIT_FAILED,
            "ddc_failed",
            exc.raw or str(exc),
            "run ddcutil detect to see what the device reports",
        )
    if isinstance(exc, UnsupportedFeatureError):
        return (
            EXIT_FAILED,
            "unsupported",
            str(exc),
            "the panel does not report VCP 0xd6; use the OSD",
        )
    return EXIT_FAILED, "internal", str(exc) or "unexpected failure", None


def _report_failure(args: argparse.Namespace, command: str, exc: MonitorCtlError) -> int:
    exit_code, code, message, remedy = _classify(exc)
    message = " ".join(str(message).split("\n"))
    if args.json:
        displays = exc.candidates if isinstance(exc, AmbiguousMonitorError) else ()
        if isinstance(exc, MonitorNotFoundError):
            displays = exc.displays
        _emit_json(
            _payload(
                command,
                Outcome.ERROR,
                displays=displays,
                power=_failed_power_json(command, args),
                error={"code": code, "message": message},
            )
        )
    print(f"monitorctl: {message}", file=sys.stderr)
    if isinstance(exc, AmbiguousMonitorError):
        for candidate in exc.candidates:
            print(
                f"  {candidate.mfg}:{candidate.model}:{candidate.serial}"
                f"  bus {I2C_PREFIX}{candidate.bus}",
                file=sys.stderr,
            )
    if remedy is not None:
        print(remedy, file=sys.stderr)
    return exit_code


def _report_internal(args: argparse.Namespace, exc: BaseException) -> int:
    _, code, message, remedy = _classify(exc)
    command = getattr(args, "command", None) or "status"
    if getattr(args, "json", False):
        _emit_json(
            _payload(
                command,
                Outcome.ERROR,
                power=_failed_power_json(command, args),
                error={"code": code, "message": message},
            )
        )
    print(f"monitorctl: {message}", file=sys.stderr)
    if remedy is not None:
        print(remedy, file=sys.stderr)
    if _debug_enabled():
        import traceback

        traceback.print_exc()
    return EXIT_FAILED


def _debug_enabled() -> bool:
    return os.environ.get(DEBUG_ENV) == "1"


def _run_tui(
    args: argparse.Namespace,
    *,
    runner: Runner | None,
    clock: Callable[[], float] | None,
    sleep: Callable[[float], None] | None,
    lock_path: Path | None,
) -> int:
    if not _is_tty():
        raise UsageError("interactive mode needs a terminal")
    ops = _build_ops(args, runner=runner, clock=clock, sleep=sleep, lock_path=lock_path)
    return tui.run(
        ops=ops,
        stdin=sys.stdin,
        stdout=sys.stdout,
        clock=clock if clock is not None else time.monotonic,
        sleep=sleep if sleep is not None else time.sleep,
        poll_interval_s=args.poll_interval,
        color=not args.no_color,
    )


def _is_tty() -> bool:
    try:
        return bool(sys.stdin.isatty() and sys.stdout.isatty())
    except (AttributeError, ValueError):
        return False


def _print_usage_error(exc: UsageError) -> None:
    print(f"monitorctl: {exc}", file=sys.stderr)
    print(exc.hint if exc.hint is not None else USAGE_SUMMARY, file=sys.stderr)
