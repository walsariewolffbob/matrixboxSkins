"""Berlin-style amber U-Bahn departure board. Uses the selected host station and shared departure formatting; native 12px destination font and vertically enlarged line IDs."""
import time, json
import varinit
import functions
from functions import cls, get_departure

with open("skins/ubahn/ubahn_font.json") as f:
    _LOCAL_FONT = json.load(f)

_last_render = 0

# --- layout constants -----------------------------------------------------
_LINE_X = 1              # line-ID column start
_LINE_SCALE_TARGET = 1.3 # desired line-ID enlargement ratio (see module docstring)
_LINE_MIN_ROWS = 2       # always keep at least this many departure rows visible
_DEST_GAP = 5            # px between the line-ID column and the destination text
_TAIL_GAP = 2            # px kept clear between destination text and the countdown
_ROW_GAP = 2             # px between one row's text and the next row's
_CENTER_NUDGE = 1        # extra px to shift destination/countdown text down,
                         # beyond plain box-centering against the line-ID badge -
                         # a pure center lands a touch high since the font's
                         # glyphs aren't perfectly symmetric top/bottom; bump
                         # to 2 if it still looks high on the real panel.


def _font():
    return _LOCAL_FONT


def _fontheight():
    return _font()["fontheight"]


def _line_scale():
    # Shrinks _LINE_SCALE_TARGET (down to 1.0, i.e. no enlargement at all)
    # as needed so _LINE_MIN_ROWS rows always still fit the active panel
    # height - a flat target ratio alone could still blow up on very short
    # panels the way an unconditional 2x did on a 32px-tall one.
    fontheight = _fontheight()
    min_rows = 4 if varinit.if_tall >= 64 else _LINE_MIN_ROWS
    max_h = (varinit.if_tall + _ROW_GAP) // min_rows - _ROW_GAP
    max_scale = max(1.0, max_h / fontheight)
    return min(_LINE_SCALE_TARGET, max_scale)


def _badge_height():
    return max(_fontheight(), round(_fontheight() * _line_scale()))


def _row_pitch():
    return _badge_height() + _ROW_GAP


def _line_col_w():
    # worst-case line ID width: Berlin U-Bahn is "U1".."U9" (2 chars), S-Bahn
    # runs up to "S41"/"S85" (3 chars) - size the column for the latter.
    # Width is always drawn at the font's native pixel widths (only height
    # is stretched - see _draw()), so this doesn't depend on badge height.
    return _width("S41") + _DEST_GAP


def _max_rows():
    return max(1, (varinit.if_tall + _ROW_GAP) // _row_pitch())


def _width(text):
    # always the font's native (unscaled) glyph widths - only height is
    # ever stretched (see _draw()), so column count/stroke width never
    # changes and layout math stays simple.
    f = _font()
    total = 0
    for c in str(text):
        if c not in f: c = "_"
        glyph = f[c]
        total += glyph[0] if isinstance(glyph[1], int) else len(glyph[1])
    return total


def _draw(text, x, y, dst_h=None):
    # always the host's accent LED tone (palette index 1) - this skin has no
    # per-line colors, matching the real board's single-color LED matrix.
    # dst_h stretches the glyph vertically to that many pixels tall via
    # nearest-neighbor row mapping (duplicates only some source rows, not
    # every one, so non-integer ratios like 1.25x are possible, not just
    # 2x). Width is always drawn at the font's native pixel widths - also
    # stretching columns made some glyph strokes end up a different pixel
    # width than others (e.g. "M"'s two legs), which looked uneven/wrong.
    font = _font()
    src_h = font["fontheight"]
    dst_h = src_h if dst_h is None else dst_h
    pixwidth = x
    for character in str(text):
        if character not in font: character = "_"
        glyph = font[character]
        src_w = glyph[0]
        for col in range(src_w):
            for row in range(dst_h):
                src_row = min(src_h - 1, (row * src_h) // dst_h)
                bit = 1 if glyph[src_row + 1][col] == "1" else 0
                try:
                    if 0 <= pixwidth + col < varinit.if_long and 0 <= y + row < varinit.if_tall:
                        varinit.topbottom[pixwidth + col, y + row] = bit
                except Exception:
                    pass
        pixwidth += src_w
    return pixwidth


def _abbreviate_destination(value, max_width):
    value = str(value)
    if _width(value) <= max_width:
        return value
    original = value
    for pairs in (varinit.settings.get('dest_abbrev', []),):
        for pair in pairs:
            if isinstance(pair, (list, tuple)) and len(pair) == 2 and pair[0]:
                value = value.replace(pair[0], pair[1])
                if _width(value) <= max_width:
                    return value
    value = functions.dicts.station_names_dict.get(value, functions.dicts.station_names_dict.get(original, value))
    for long_name, short_name in functions.dicts.replace_list_destinations:
        if _width(value) <= max_width:
            break
        value = value.replace(long_name, short_name)
    return value


def _truncate(text, max_w):
    while text and _width(text) > max_w:
        text = text[:-1]
    return text


# --- row drawing ------------------------------------------------------------
def _draw_row(row, y):
    line = str(row[1]).strip().upper()
    dest = str(row[2])
    mins = str(row[3]).strip()
    meta = row[5] if len(row) > 5 and isinstance(row[5], dict) else {}
    raw_delay = _delay_text(meta.get("delay"))

    line_col_w = min(max(_line_col_w(), _width(line) + _DEST_GAP + _LINE_X), varinit.if_long // 3)
    dest_x = line_col_w
    badge_h = _badge_height()
    line = _truncate(line, line_col_w - _DEST_GAP - _LINE_X)

    verbose = int(varinit.settings.get("ubahn_countdown_style", 0))
    if mins.isdigit():
        tail = ("in " + mins + " min") if verbose else (mins + "'")
    else:
        tail = mins
    if raw_delay and raw_delay[0] in ("+", "-") and raw_delay != "+0":
        tail += raw_delay

    tail_w = _width(tail)
    tail_x = max(0, varinit.if_long - tail_w - 1)
    max_dest_w = max(0, tail_x - _TAIL_GAP - dest_x)
    dest = _truncate(_abbreviate_destination(dest, max_dest_w), max_dest_w)

    # destination/countdown stay at the font's native size, vertically
    # centered against the (modestly) taller line-ID badge on the same row.
    text_y = y + min(max(0, badge_h - _fontheight()), (badge_h - _fontheight()) // 2 + _CENTER_NUDGE)

    line = _truncate(line, max(0, tail_x - _TAIL_GAP - _LINE_X))
    _draw(line, _LINE_X, y, badge_h)
    _draw(dest, dest_x, text_y)
    _draw(tail, tail_x, text_y)


# --- contract ---------------------------------------------------------------
def render():
    global _last_render
    varinit.tg1.y = varinit.tg2.y = varinit.if_tall
    varinit.tg3.x = varinit.tg3.y = 0
    rows = get_departure(num="1")
    cls(varinit.topbottom)
    status = _status_text(rows)
    functions._update_nightcount(status if status is not None else "departures")
    if status is not None:
        _draw(_truncate(status, varinit.if_long), 0, 0)
    else:
        for i, row in enumerate(rows[:_max_rows()]):
            _draw_row(row, i * _row_pitch())
    _last_render = time.monotonic()


def animate_tick():
    if time.monotonic() >= _last_render + float(functions.updatedelay):
        return "rebuild"
    return False


def message_active():
    return False


def refresh_settings():
    pass


def on_enter():
    pass

def _delay_text(value):
    try:
        n = int(value)
        return ("+" if n > 0 else "") + str(n) if n else ""
    except (ValueError, TypeError):
        return ""


def _status_text(rows):
    if isinstance(rows, str):
        return rows
    if not rows:
        return functions.dicts.language[varinit.settings["language"]]["display"]["no_more_departures"]
    if str(rows[0][0]) == "1":
        return str(rows[0][1])
    return None


def on_exit():
    pass
