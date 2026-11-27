"""Pure frame renderer for the interactive page."""

from __future__ import annotations

import re

from monitorctl.types import (
    INPUT_ROWS,
    MENU_PAGES,
    SETTINGS_CODES,
    SETTINGS_MAX,
    SETTINGS_NAMES,
    FeatureSample,
    MonitorInfo,
    Page,
    PanelInfo,
    Phase,
    ScreenState,
    StatusKind,
    feature_sample,
    power_name,
)

MIN_COLS = 60
MIN_ROWS = 16

TOO_SMALL_TEXT = "monitorctl: terminal too small (60x16 minimum)"

ACCENT = 36
ACTIVE = 32
BUSY = 33
ERROR = 31
MUTED = 90
RESET = 0


_ALERT_KINDS = (
    StatusKind.REJECTED,
    StatusKind.INDETERMINATE,
    StatusKind.WARN,
    StatusKind.ERROR,
)

_SGR = re.compile(r"\x1b\[[0-9;]*m")

_TITLE = "monitorctl"
_TITLE_SPAN = f" {_TITLE} "
_LAST_PREFIX = "  LAST   "
_SECTION_PREFIX = "  "
_DETAIL_SEPARATOR = " · "
_BADGE_TAIL = " "
_NO_DETAIL = "—"
_TIMESTAMP_GAP = 2
_DEGRADE_COLS = 72
_FULL_COLS = 80
_ELLIPSIS = "…"
_MARK = "●"
_CURSOR = "▸"
_MENU_TITLE = "MENU"

_FOOTER_LEAD = " "
_MIN_GAP = 1

_I2C_PREFIX = "/dev/i2c-"
_INFO_LOADING = "reading panel and features…"
_SIZE_UNIT = " cm"
_VALUE_SEPARATOR = " / "

_SETTINGS_TITLE = "SETTINGS"
_SETTINGS_LABEL_WIDTH = 13
_SETTINGS_VALUE_WIDTH = 3
_SETTINGS_WAS = "   was "
_SETTINGS_NONE = "no pending changes"
_SETTINGS_PENDING = "pending change"

_ROW_PREFIX = "   "
_ROW_LABEL_WIDTH = 14
_ROW_VALUE_WIDTH = 15
_ROW_SIZE_VALUE_WIDTH = 16
_ROW_SECOND_LABEL_WIDTH = 10

_FULL_KEYS_ON = "m menu  enter switch  o off  a auto:on  q quit"
_FULL_KEYS_OFF = "m menu  enter switch  o off  a auto:off  q quit"
_INPUT_SHORT_KEYS = "m menu  enter switch  o off  q quit"
_INFO_KEYS = "m menu  r refresh  q quit"
_SETTINGS_KEYS = "m menu  j/k row  h/l set  enter apply  q quit"
_SETTINGS_SHORT_KEYS = "m menu  j/k row  enter apply  q quit"
_NO_MONITOR_KEYS = "m menu  r retry  q quit"
_HELP_KEYS = "m menu  esc back  q quit"
_MENU_PAGE_KEYS = "j/k move  enter open  esc/m back  q quit"
_BUSY_KEYS = "q quit"
_LOADING_KEYS = "m menu  q quit"
_CONFIRM_KEYS = "y confirm  any other key cancels"
_PANEL_OFF_KEYS = "r reconnect  q quit"

_LOADING_STATUS = "reading…"
_CONFIRM_PROMPT = "power off the panel?  y confirm; any other key cancels"
_PANEL_OFF_REMEDY = "press r to reconnect; the monitor's power button turns it back on"
_RECONNECTING = "reconnecting…"
_PANEL_OFF_STATUS = "panel off"
_RECONNECT = "reconnect"
_NO_MONITOR_LINES = (
    "no display answered on any DDC bus",
    "",
    "check the cable and power, or run:  monitorctl detect",
    "",
    "a panel asleep on the other host needs the OSD joystick",
)
_HELP_TITLE = "HELP"
_HELP_ROWS = (
    ("j / down", "move down", "r", "refresh now"),
    ("k / up", "move up", "a", "auto refresh on/off"),
    ("enter", "switch to selection", "m", "open page menu"),
    ("o", "power off panel", "y", "confirm off prompt"),
    ("h / l", "adjust a setting", "esc", "back"),
    ("?", "open this page", "q", "quit"),
)
_HELP_KEY_WIDTH = 16
_HELP_DESC_WIDTH = 21
_HELP_KEY2_WIDTH = 10


def render(state: ScreenState, cols: int, rows: int, color: bool = True) -> list[str]:
    """Return exactly `rows` frame lines, or one TOO_SMALL line."""
    if cols < MIN_COLS or rows < MIN_ROWS or state.phase is Phase.TOO_SMALL:
        return [_fit(TOO_SMALL_TEXT, max(cols, 1))]
    inner = cols - 2
    badge, badge_sgr = _badge(state)
    lines = [
        "┌" + _paint(_TITLE_SPAN, ACCENT, color) + "─" * (inner - len(_TITLE_SPAN)) + "┐",
        "│" + _fill(_header(state, inner, badge, badge_sgr, color), inner) + "│",
        "├" + "─" * inner + "┤",
    ]
    degraded = cols < _DEGRADE_COLS
    lines.extend(
        "│" + _fill(line, inner) + "│"
        for line in _body(state, inner, rows - 6, color, degraded)
    )
    lines.append("├" + "─" * inner + "┤")
    lines.append("│" + _fill(_keys(state, inner, cols, color), inner) + "│")
    lines.append("└" + "─" * inner + "┘")
    return lines


def strip_ansi(text: str) -> str:
    """Remove every SGR sequence, for the colour-equality test."""
    return _SGR.sub("", text)


def _paint(text: str, sgr: int, color: bool) -> str:
    if not color or not text:
        return text
    return f"\x1b[{sgr}m{text}\x1b[{RESET}m"


def _fit(text: str, width: int) -> str:
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width == 1:
        return _ELLIPSIS
    return text[: width - 1] + _ELLIPSIS


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - len(text))


def _fill(line: str, width: int) -> str:
    visible = len(strip_ansi(line))
    return line if visible >= width else line + " " * (width - visible)


def _model_name(model: str) -> str:
    return " ".join(part.capitalize() if part.isalpha() else part for part in model.split())


def _badge(state: ScreenState) -> tuple[str, int]:
    if state.phase is Phase.PANEL_OFF:
        if state.status_kind in _ALERT_KINDS:
            return "[?]", BUSY
        return "[off]", MUTED
    if state.phase is Phase.LOADING:
        return "[..]", MUTED
    if state.phase is Phase.BUSY:
        return "[..]", BUSY
    if state.phase is Phase.NO_MONITOR:
        return "[x]", ERROR
    if state.status_kind is StatusKind.REJECTED:
        return "[!]", BUSY
    if state.status_kind is StatusKind.INDETERMINATE:
        return "[?]", BUSY
    if state.status_kind is StatusKind.WARN:
        return "[!]", BUSY
    if state.status_kind is StatusKind.ERROR:
        return "[x]", ERROR
    return "[ok]", ACTIVE


def _header(
    state: ScreenState,
    inner: int,
    badge: str,
    badge_sgr: int,
    color: bool,
) -> str:
    right = badge + _BADGE_TAIL
    room = max(inner - len(right), 0)
    left = _fit(_identity(state), max(room - 1, 0))
    gap = " " * max(inner - len(left) - len(right), 0)
    return left + gap + _paint(right, badge_sgr, color)


def _identity(state: ScreenState) -> str:
    monitor = state.monitor
    if monitor is None:
        return ""
    return f" {_model_name(monitor.model)}{_DETAIL_SEPARATOR}{monitor.serial}"


def _keys(state: ScreenState, inner: int, cols: int, color: bool) -> str:
    hint = _hint(state, cols)
    gap = inner - len(_FOOTER_LEAD) - len(hint)
    if not hint or gap < _MIN_GAP:
        return _fill(_FOOTER_LEAD, inner)
    line = _FOOTER_LEAD + " " * gap + _paint(hint, MUTED, color)
    return _fill(line, inner)


def _hint(state: ScreenState, cols: int) -> str:
    if cols < _DEGRADE_COLS:
        return ""
    if state.confirm_power:
        return _CONFIRM_KEYS
    if state.phase is Phase.PANEL_OFF:
        return _PANEL_OFF_KEYS
    if state.phase is Phase.LOADING:
        return _LOADING_KEYS
    if state.phase is Phase.BUSY:
        return _BUSY_KEYS
    if state.page is Page.MENU:
        return _MENU_PAGE_KEYS
    if state.phase is Phase.NO_MONITOR:
        return _NO_MONITOR_KEYS
    if state.page is Page.INFO:
        return _INFO_KEYS
    if state.page is Page.HELP:
        return _HELP_KEYS
    if state.page is Page.SETTINGS:
        return _SETTINGS_KEYS if cols >= _FULL_COLS else _SETTINGS_SHORT_KEYS
    return _input_keys(state, cols)


def _input_keys(state: ScreenState, cols: int) -> str:
    if cols < _FULL_COLS:
        return _INPUT_SHORT_KEYS
    return _FULL_KEYS_ON if state.auto_refresh else _FULL_KEYS_OFF


def _body(
    state: ScreenState, inner: int, height: int, color: bool, degraded: bool
) -> list[str]:
    if state.page is Page.MENU:
        lines = _menu_body(state, inner, color)
    elif state.phase is Phase.PANEL_OFF:
        lines = _panel_off_body(state, inner, color)
    elif state.phase is Phase.BUSY and state.busy_action == _RECONNECT:
        lines = _reconnect_body(inner)
    elif state.phase is Phase.NO_MONITOR:
        lines = _no_monitor_body(inner, color)
    elif state.page is Page.INFO:
        lines = [_fit(line, inner) for line in _info_body(state)]
    elif state.page is Page.SETTINGS:
        lines = _settings_body(state, inner, color)
    elif state.page is Page.HELP:
        lines = _help_body(inner)
    else:
        lines = _list_body(state, inner, color, degraded)
    blank = " " * inner
    return [lines[i] if i < len(lines) else blank for i in range(height)]


def _menu_body(state: ScreenState, inner: int, color: bool) -> list[str]:
    lines = [" " * inner, _pad(_SECTION_PREFIX + _MENU_TITLE, inner), " " * inner]
    for index, page in enumerate(MENU_PAGES):
        label = page.name.lower()
        selected = index == state.menu_row
        if selected:
            cursor = _paint(_CURSOR, ACCENT, color)
            label_text = _paint(label, ACCENT, color)
        else:
            cursor = " "
            label_text = _paint(label, MUTED, color)
        row = f"{_ROW_PREFIX}{cursor} {label_text}"
        lines.append(_fill(row, inner))
    return lines


def _panel_off_body(state: ScreenState, inner: int, color: bool) -> list[str]:
    status = _fit(
        state.status or _PANEL_OFF_STATUS, max(inner - len(_SECTION_PREFIX), 0)
    )
    sgr = BUSY if state.status_kind in _ALERT_KINDS else MUTED
    return [
        " " * inner,
        _paint(_SECTION_PREFIX + status, sgr, color)
        + " " * max(inner - len(_SECTION_PREFIX) - len(status), 0),
        " " * inner,
        _pad(_fit(_SECTION_PREFIX + _PANEL_OFF_REMEDY, inner), inner),
    ]


def _reconnect_body(inner: int) -> list[str]:
    return [" " * inner, _SECTION_PREFIX + _RECONNECTING]


def _list_body(
    state: ScreenState, inner: int, color: bool, degraded: bool
) -> list[str]:
    lines = [" " * inner, _pad(_SECTION_PREFIX + "INPUT", inner), " " * inner]
    for index in range(len(INPUT_ROWS)):
        lines.append(_input_row(state, index, inner, color, degraded))
    lines.append(" " * inner)
    lines.append(_last_line(state, inner, color, _input_status(state)))
    return lines


def _input_row(
    state: ScreenState, index: int, inner: int, color: bool, degraded: bool
) -> str:
    row = INPUT_ROWS[index]
    selected = index == state.selected
    cursor = _CURSOR if selected else " "
    active = state.active is not None and state.active.vcp == row.vcp
    mark = _MARK if active else " "
    name = f"{row.display:<4}"
    vcp = f"0x{row.vcp:02x}"
    plain = f"   {cursor} {name} {row.label:<15} {vcp}   "
    if not degraded:
        plain += f"{row.role:<22} "
    plain += mark
    if len(plain) > inner:
        return _fit(plain, inner)
    padding = " " * (inner - len(plain))
    if not color:
        return plain + padding
    painted_name = _paint(name, ACCENT, color) if selected else name
    painted_mark = _paint(mark, ACTIVE, color) if active else mark
    body = f"   {cursor} {painted_name} {row.label:<15} {vcp}   "
    if not degraded:
        body += f"{row.role:<22} "
    return body + painted_mark + padding


def _input_status(state: ScreenState) -> str:
    if state.status is None and state.phase is Phase.LOADING:
        return _LOADING_STATUS
    return state.status or ""


def _settings_status(state: ScreenState) -> str:
    if state.pending:
        return f"{len(state.pending)} {_SETTINGS_PENDING}{'s' if len(state.pending) != 1 else ''}"
    return state.status or _SETTINGS_NONE


def _last_line(state: ScreenState, inner: int, color: bool, status: str) -> str:
    if state.confirm_power:
        text = _fit(_CONFIRM_PROMPT, max(inner - len(_LAST_PREFIX), 0))
        padding = " " * max(inner - len(_LAST_PREFIX) - len(text), 0)
        return _paint(_LAST_PREFIX, MUTED, color) + text + padding
    status = status or ""
    stamp = state.status_at or ""
    if not stamp:
        return _fit(_LAST_PREFIX + status, inner)
    column = max(inner - len(stamp) - _TIMESTAMP_GAP, len(_LAST_PREFIX))
    room = column - len(_LAST_PREFIX) - _TIMESTAMP_GAP
    text = status if len(status) <= room else _fit(status, max(room, 0))
    padding = max(column - len(_LAST_PREFIX) - len(text), 0)
    return _paint(_LAST_PREFIX, MUTED, color) + text + " " * padding + stamp


def _settings_body(state: ScreenState, inner: int, color: bool) -> list[str]:
    if state.info is None:
        return ["", _SECTION_PREFIX + _INFO_LOADING]
    lines = ["", _SECTION_PREFIX + _SETTINGS_TITLE, ""]
    for index, code in enumerate(SETTINGS_CODES):
        lines.append(_settings_row(state, index, code, color))
    lines.append("")
    lines.append(_last_line(state, inner, color, _settings_status(state)))
    return lines


def _settings_row(state: ScreenState, index: int, code: int, color: bool) -> str:
    selected = index == state.settings_row
    cursor = _CURSOR if selected else " "
    label = SETTINGS_NAMES[code]
    sample = feature_sample(state.info, code) if state.info is not None else None
    if sample is None:
        suffix = f"{_NO_DETAIL:>{_SETTINGS_VALUE_WIDTH}}"
    else:
        maximum = SETTINGS_MAX if sample.maximum is None else sample.maximum
        value = state.pending.get(code, sample.value)
        suffix = f"{value:>{_SETTINGS_VALUE_WIDTH}}{_VALUE_SEPARATOR}{maximum}"
        if value != sample.value:
            suffix += f"{_SETTINGS_WAS}{sample.value}"
    if not color:
        return f"{_ROW_PREFIX}{cursor} {label:<{_SETTINGS_LABEL_WIDTH}}{suffix}"
    painted_label = _paint(label, ACCENT, color) if selected else label
    return (
        f"{_ROW_PREFIX}{_paint(cursor, ACCENT, color)} {painted_label}"
        f"{' ' * (_SETTINGS_LABEL_WIDTH - len(label))}{suffix}"
    )


def _no_monitor_body(inner: int, color: bool) -> list[str]:
    lines = [" " * inner]
    for text in _NO_MONITOR_LINES:
        if not text:
            lines.append(" " * inner)
            continue
        padding = " " * max(inner - len(_SECTION_PREFIX) - len(text), 0)
        lines.append(_SECTION_PREFIX + _paint(text, ERROR, color) + padding)
    return lines


def _help_body(inner: int) -> list[str]:
    lines = [" " * inner, _pad(_SECTION_PREFIX + _HELP_TITLE, inner), " " * inner]
    for first_key, first_desc, second_key, second_desc in _HELP_ROWS:
        row = (
            f"   {first_key:<{_HELP_KEY_WIDTH}}{first_desc:<{_HELP_DESC_WIDTH}}"
            f"{second_key:<{_HELP_KEY2_WIDTH}}{second_desc}"
        )
        lines.append(_fit(row, inner))
    return lines


def _info_body(state: ScreenState) -> list[str]:
    if state.info is None:
        return ["", _SECTION_PREFIX + _INFO_LOADING]
    info = state.info
    panel = info.panel
    link = info.link
    monitor = state.monitor or info.monitor
    return [
        "",
        _SECTION_PREFIX + "PANEL",
        _field_row(
            "manufacturer",
            _text(panel.manufacturer if panel else None),
            "product",
            _text(panel.product if panel else None),
        ),
        _field_row(
            "made",
            _text(panel.made if panel else None),
            "EDID",
            _text(panel.edid if panel else None),
        ),
        _field_row(
            "size",
            _panel_size(panel),
            "MCCS",
            _text(info.mccs),
            first_width=_ROW_SIZE_VALUE_WIDTH,
        ),
        "",
        _SECTION_PREFIX + "LINK",
        _field_row(
            "connector",
            _text(monitor.connector if monitor else None),
            "bus",
            _bus(monitor),
        ),
        _field_row(
            "status",
            _text(link.status if link else None),
            "dpms",
            _text(link.dpms if link else None),
        ),
        _field_row(
            "preferred",
            _text(link.preferred if link else None),
            "features",
            _text(info.features),
        ),
        "",
        _SECTION_PREFIX + "FEATURES",
        _field_row(
            "brightness",
            _sample(info.brightness),
            "contrast",
            _sample(info.contrast),
        ),
        _field_row(
            "volume",
            _sample(info.volume),
            "power",
            _power(info.power),
        ),
    ]


def _field_row(
    first_label: str,
    first_value: str,
    second_label: str,
    second_value: str,
    *,
    first_width: int = _ROW_VALUE_WIDTH,
) -> str:
    return (
        _ROW_PREFIX
        + f"{first_label:<{_ROW_LABEL_WIDTH}}{first_value:<{first_width}}"
        + f"{second_label:<{_ROW_SECOND_LABEL_WIDTH}}{second_value}"
    )


def _text(value: str | int | None) -> str:
    return _NO_DETAIL if value is None else str(value)


def _panel_size(panel: PanelInfo | None) -> str:
    if panel is None or panel.size is None:
        return _NO_DETAIL
    return f"{panel.size}{_SIZE_UNIT}"


def _bus(monitor: MonitorInfo | None) -> str:
    return _NO_DETAIL if monitor is None else f"{_I2C_PREFIX}{monitor.bus}"


def _sample(sample: FeatureSample | None) -> str:
    if sample is None:
        return _NO_DETAIL
    if sample.maximum is None:
        return str(sample.value)
    return f"{sample.value}{_VALUE_SEPARATOR}{sample.maximum}"


def _power(sample: FeatureSample | None) -> str:
    return _NO_DETAIL if sample is None else power_name(sample.value)
