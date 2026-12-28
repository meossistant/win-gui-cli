"""Windows mouse, keyboard, hotkey, Unicode typing, and clipboard control via user-space Win32 APIs."""

from __future__ import annotations

import ctypes
import time
from typing import Any

from . import _win32 as w32
from .display import get_virtual_screen
from .windows import focus_window, window_at_point


BUTTON_FLAGS: dict[str, tuple[int, int]] = {
    "left": (w32.MOUSEEVENTF_LEFTDOWN, w32.MOUSEEVENTF_LEFTUP),
    "1": (w32.MOUSEEVENTF_LEFTDOWN, w32.MOUSEEVENTF_LEFTUP),
    "middle": (w32.MOUSEEVENTF_MIDDLEDOWN, w32.MOUSEEVENTF_MIDDLEUP),
    "2": (w32.MOUSEEVENTF_MIDDLEDOWN, w32.MOUSEEVENTF_MIDDLEUP),
    "right": (w32.MOUSEEVENTF_RIGHTDOWN, w32.MOUSEEVENTF_RIGHTUP),
    "3": (w32.MOUSEEVENTF_RIGHTDOWN, w32.MOUSEEVENTF_RIGHTUP),
}

# Win32 Virtual-Key codes
VK_MAP: dict[str, int] = {
    "backspace": 0x08,
    "bs": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "lshift": 0xA0,
    "rshift": 0xA1,
    "ctrl": 0x11,
    "control": 0x11,
    "lctrl": 0xA2,
    "rctrl": 0xA3,
    "cmd": 0x11,
    "alt": 0x12,
    "lalt": 0xA4,
    "ralt": 0xA5,
    "altgr": 0xA5,
    "pause": 0x13,
    "capslock": 0x14,
    "caps": 0x14,
    "esc": 0x1B,
    "escape": 0x1B,
    "space": 0x20,
    "pgup": 0x21,
    "pageup": 0x21,
    "page_up": 0x21,
    "prior": 0x21,
    "pgdn": 0x22,
    "pagedown": 0x22,
    "page_down": 0x22,
    "next": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "prtsc": 0x2C,
    "ins": 0x2D,
    "insert": 0x2D,
    "del": 0x2E,
    "delete": 0x2E,
    "win": 0x5B,
    "lwin": 0x5B,
    "super": 0x5B,
    "meta": 0x5B,
    "rwin": 0x5C,
    "apps": 0x5D,
    "menu": 0x5D,
    "numlock": 0x90,
    "scrolllock": 0x91,
    # Common OEM punctuation (US layout VK codes)
    "semicolon": 0xBA,
    ";": 0xBA,
    "equal": 0xBB,
    "plus": 0xBB,
    "=": 0xBB,
    "comma": 0xBC,
    ",": 0xBC,
    "minus": 0xBD,
    "-": 0xBD,
    "period": 0xBE,
    "dot": 0xBE,
    ".": 0xBE,
    "slash": 0xBF,
    "/": 0xBF,
    "grave": 0xC0,
    "backtick": 0xC0,
    "`": 0xC0,
    "bracketleft": 0xDB,
    "[": 0xDB,
    "backslash": 0xDC,
    "\\": 0xDC,
    "bracketright": 0xDD,
    "]": 0xDD,
    "quote": 0xDE,
    "'": 0xDE,
}

# Add F1..F24
for _fi in range(1, 25):
    VK_MAP[f"f{_fi}"] = 0x6F + _fi

# Add 0..9 and a..z
for _d in range(10):
    VK_MAP[str(_d)] = 0x30 + _d
for _c in range(ord("a"), ord("z") + 1):
    VK_MAP[chr(_c)] = ord(chr(_c).upper())

EXTENDED_VKS = {
    0x21,  # PGUP
    0x22,  # PGDN
    0x23,  # END
    0x24,  # HOME
    0x25,  # LEFT
    0x26,  # UP
    0x27,  # RIGHT
    0x28,  # DOWN
    0x2C,  # PRINTSCREEN
    0x2D,  # INSERT
    0x2E,  # DELETE
    0x5B,  # LWIN
    0x5C,  # RWIN
    0x5D,  # APPS
    0xA3,  # RCTRL
    0xA5,  # RALT
}


def resolve_vk(token: str) -> tuple[int, bool]:
    """Resolve a friendly key token (e.g. 'ctrl', 'enter', 'f5', 'v') to (vk_code, is_extended)."""
    t = token.strip()
    if not t:
        raise ValueError("Empty key token")
    low = t.lower()
    if low in VK_MAP:
        vk = VK_MAP[low]
        return vk, vk in EXTENDED_VKS
    if len(t) == 1 and w32.IS_WINDOWS:
        w32.init_win32()
        res = w32.user32.VkKeyScanW(t)
        if res != -1:
            vk = res & 0xFF
            return vk, vk in EXTENDED_VKS
    raise ValueError(f"Unknown key token: {token!r}")


def parse_key_chords(keys: str) -> list[list[tuple[str, int, bool]]]:
    """Parse comma-separated key chords (e.g. 'ctrl+a,backspace') into [(label, vk, ext), ...]."""
    chords: list[list[tuple[str, int, bool]]] = []
    for raw_chord in keys.split(","):
        raw_chord = raw_chord.strip()
        if not raw_chord:
            continue
        parts = [p.strip() for p in raw_chord.split("+") if p.strip()]
        if not parts:
            continue
        resolved: list[tuple[str, int, bool]] = []
        for p in parts:
            vk, ext = resolve_vk(p)
            resolved.append((p.lower(), vk, ext))
        chords.append(resolved)
    if not chords:
        raise ValueError("Empty keys argument")
    return chords


def _make_mouse_input(dx: int = 0, dy: int = 0, mouse_data: int = 0, flags: int = 0) -> w32.INPUT:
    inp = w32.INPUT()
    inp.type = w32.INPUT_MOUSE
    inp.mi = w32.MOUSEINPUT(
        dx=int(dx),
        dy=int(dy),
        mouseData=int(mouse_data) & 0xFFFFFFFF,
        dwFlags=int(flags),
        time=0,
        dwExtraInfo=0,
    )
    return inp


def _make_key_input(vk: int = 0, scan: int = 0, flags: int = 0) -> w32.INPUT:
    inp = w32.INPUT()
    inp.type = w32.INPUT_KEYBOARD
    inp.ki = w32.KEYBDINPUT(
        wVk=int(vk),
        wScan=int(scan),
        dwFlags=int(flags),
        time=0,
        dwExtraInfo=0,
    )
    return inp


def _ensure_focus(
    window: str | int | None = None,
    point: tuple[int, int] | None = None,
    auto_focus: bool = True,
) -> dict[str, Any] | None:
    if window is not None:
        return focus_window(window, settle_ms=100)
    if auto_focus and point is not None:
        win = window_at_point(point[0], point[1])
        if win is not None and not win.get("active"):
            return focus_window(win["id"], settle_ms=80)
        return win
    return None


def move_mouse(x: int, y: int) -> dict[str, Any]:
    """Move cursor to global virtual-screen coordinates (x, y)."""
    w32.init_win32()
    vs = get_virtual_screen()
    nx, ny = w32.normalize_virtual_screen_coords(
        x, y, vs["x"], vs["y"], vs["width"], vs["height"]
    )
    flags = w32.MOUSEEVENTF_MOVE | w32.MOUSEEVENTF_ABSOLUTE | w32.MOUSEEVENTF_VIRTUALDESK
    w32.send_inputs([_make_mouse_input(dx=nx, dy=ny, flags=flags)])
    # Ensure pixel-exact placement across multi-monitor DPI setups
    w32.user32.SetCursorPos(int(x), int(y))
    return {"ok": True, "x": int(x), "y": int(y)}


def click(
    x: int,
    y: int,
    button: str = "left",
    clicks: int = 1,
    window: str | int | None = None,
    auto_focus: bool = True,
    delay_ms: int = 40,
) -> dict[str, Any]:
    """Move cursor to (x, y), ensure focus, and click reliably."""
    btn_flags = BUTTON_FLAGS.get(str(button).lower())
    if not btn_flags:
        raise ValueError(f"Unsupported mouse button: {button!r}")
    down_flag, up_flag = btn_flags

    focused = _ensure_focus(window=window, point=(int(x), int(y)), auto_focus=auto_focus)
    move_mouse(int(x), int(y))
    time.sleep(max(0.02, delay_ms / 1000.0))

    n_clicks = max(1, int(clicks))
    for i in range(n_clicks):
        w32.send_inputs([_make_mouse_input(flags=down_flag)])
        time.sleep(0.035)
        w32.send_inputs([_make_mouse_input(flags=up_flag)])
        if i + 1 < n_clicks:
            time.sleep(0.06)

    return {
        "ok": True,
        "action": "click",
        "x": int(x),
        "y": int(y),
        "button": button,
        "clicks": n_clicks,
        "focused_window": focused["title"] if focused else None,
    }


def drag(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    button: str = "left",
    steps: int = 12,
    duration_ms: int = 300,
    window: str | int | None = None,
    auto_focus: bool = True,
) -> dict[str, Any]:
    """Smooth interpolated drag from (x1, y1) to (x2, y2)."""
    btn_flags = BUTTON_FLAGS.get(str(button).lower())
    if not btn_flags:
        raise ValueError(f"Unsupported mouse button: {button!r}")
    down_flag, up_flag = btn_flags

    _ensure_focus(window=window, point=(int(x1), int(y1)), auto_focus=auto_focus)
    move_mouse(int(x1), int(y1))
    time.sleep(0.05)
    w32.send_inputs([_make_mouse_input(flags=down_flag)])
    try:
        n_steps = max(2, int(steps))
        step_sleep = max(0.01, (duration_ms / 1000.0) / n_steps)
        for i in range(1, n_steps + 1):
            t = i / n_steps
            cx = int(round(x1 + (x2 - x1) * t))
            cy = int(round(y1 + (y2 - y1) * t))
            move_mouse(cx, cy)
            time.sleep(step_sleep)
    finally:
        w32.send_inputs([_make_mouse_input(flags=up_flag)])

    return {
        "ok": True,
        "action": "drag",
        "from": [int(x1), int(y1)],
        "to": [int(x2), int(y2)],
        "button": button,
    }


def scroll(
    x: int,
    y: int,
    direction: str = "down",
    amount: int = 3,
    window: str | int | None = None,
    auto_focus: bool = True,
) -> dict[str, Any]:
    """Scroll mouse wheel vertically or horizontally at (x, y)."""
    d = direction.lower()
    if d == "up":
        flag, delta = w32.MOUSEEVENTF_WHEEL, w32.WHEEL_DELTA
    elif d == "down":
        flag, delta = w32.MOUSEEVENTF_WHEEL, -w32.WHEEL_DELTA
    elif d == "right":
        flag, delta = w32.MOUSEEVENTF_HWHEEL, w32.WHEEL_DELTA
    elif d == "left":
        flag, delta = w32.MOUSEEVENTF_HWHEEL, -w32.WHEEL_DELTA
    else:
        raise ValueError(f"Unsupported scroll direction: {direction!r}")

    _ensure_focus(window=window, point=(int(x), int(y)), auto_focus=auto_focus)
    move_mouse(int(x), int(y))
    time.sleep(0.04)

    n = max(1, int(amount))
    for i in range(n):
        w32.send_inputs([_make_mouse_input(mouse_data=delta, flags=flag)])
        if i + 1 < n:
            time.sleep(0.03)

    return {
        "ok": True,
        "action": "scroll",
        "x": int(x),
        "y": int(y),
        "direction": d,
        "amount": n,
    }


def press_keys(
    keys: str,
    window: str | int | None = None,
    repeat: int = 1,
    delay_ms: int = 50,
) -> dict[str, Any]:
    """Press a key/hotkey or comma-separated sequence of key chords via SendInput."""
    w32.init_win32()
    chords = parse_key_chords(keys)
    if window is not None:
        focus_window(window, settle_ms=80)

    n_repeat = max(1, int(repeat))
    chord_labels = ["+".join(lbl for lbl, _, _ in ch) for ch in chords]

    for _ in range(n_repeat):
        for chord in chords:
            pressed: list[tuple[int, int, int]] = []
            try:
                for _lbl, vk, ext in chord:
                    scan = w32.user32.MapVirtualKeyW(vk, 0) & 0xFF
                    down_flags = w32.KEYEVENTF_EXTENDEDKEY if ext else 0
                    w32.send_inputs([_make_key_input(vk=vk, scan=scan, flags=down_flags)])
                    pressed.append((vk, scan, down_flags))
                    time.sleep(0.015)
                time.sleep(max(0.025, delay_ms / 1000.0))
            finally:
                for vk, scan, down_flags in reversed(pressed):
                    up_flags = down_flags | w32.KEYEVENTF_KEYUP
                    try:
                        w32.send_inputs([_make_key_input(vk=vk, scan=scan, flags=up_flags)])
                    except Exception:
                        pass
                    time.sleep(0.01)
            if len(chords) > 1:
                time.sleep(max(0.04, delay_ms / 1000.0))

    return {"ok": True, "action": "press", "chords": chord_labels, "repeat": n_repeat}


def _open_clipboard_with_retry(attempts: int = 10, delay_sec: float = 0.015) -> None:
    w32.init_win32()
    for _ in range(attempts):
        if w32.user32.OpenClipboard(None):
            return
        time.sleep(delay_sec)
    err = ctypes.get_last_error()
    raise RuntimeError(f"OpenClipboard failed after {attempts} attempts (Win32 error {err})")


def clipboard_get() -> str:
    """Read current Windows clipboard text as UTF-8/Unicode."""
    _open_clipboard_with_retry()
    try:
        if not w32.user32.IsClipboardFormatAvailable(w32.CF_UNICODETEXT):
            return ""
        handle = w32.user32.GetClipboardData(w32.CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = w32.kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr)
        finally:
            w32.kernel32.GlobalUnlock(handle)
    finally:
        w32.user32.CloseClipboard()


def clipboard_set(text: str) -> dict[str, Any]:
    """Write Unicode text directly to the Windows clipboard (CF_UNICODETEXT)."""
    data = (text + "\x00").encode("utf-16-le")
    _open_clipboard_with_retry()
    try:
        if not w32.user32.EmptyClipboard():
            err = ctypes.get_last_error()
            raise RuntimeError(f"EmptyClipboard failed (Win32 error {err})")

        hmem = w32.kernel32.GlobalAlloc(w32.GMEM_MOVEABLE, len(data))
        if not hmem:
            err = ctypes.get_last_error()
            raise RuntimeError(f"GlobalAlloc failed (Win32 error {err})")

        ptr = w32.kernel32.GlobalLock(hmem)
        if not ptr:
            w32.kernel32.GlobalFree(hmem)
            raise RuntimeError("GlobalLock failed")

        try:
            ctypes.memmove(ptr, data, len(data))
        finally:
            w32.kernel32.GlobalUnlock(hmem)

        if not w32.user32.SetClipboardData(w32.CF_UNICODETEXT, hmem):
            err = ctypes.get_last_error()
            w32.kernel32.GlobalFree(hmem)
            raise RuntimeError(f"SetClipboardData failed (Win32 error {err})")
    finally:
        w32.user32.CloseClipboard()

    return {"ok": True, "length": len(text)}


def _send_unicode_text(text: str, delay_ms: int = 12) -> None:
    """Type arbitrary Unicode text via SendInput KEYEVENTF_UNICODE (handles UTF-16 surrogates)."""
    w32.init_win32()
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    per_char_sleep = max(0.0, delay_ms / 1000.0)

    for ch in normalized:
        if ch == "\n":
            w32.send_inputs(
                [
                    _make_key_input(vk=0x0D, flags=0),
                    _make_key_input(vk=0x0D, flags=w32.KEYEVENTF_KEYUP),
                ]
            )
        elif ch == "\t":
            w32.send_inputs(
                [
                    _make_key_input(vk=0x09, flags=0),
                    _make_key_input(vk=0x09, flags=w32.KEYEVENTF_KEYUP),
                ]
            )
        else:
            raw = ch.encode("utf-16-le")
            units = [int.from_bytes(raw[i : i + 2], "little") for i in range(0, len(raw), 2)]
            events: list[w32.INPUT] = []
            for code_unit in units:
                events.append(_make_key_input(vk=0, scan=code_unit, flags=w32.KEYEVENTF_UNICODE))
            for code_unit in units:
                events.append(
                    _make_key_input(
                        vk=0,
                        scan=code_unit,
                        flags=w32.KEYEVENTF_UNICODE | w32.KEYEVENTF_KEYUP,
                    )
                )
            w32.send_inputs(events)
        if per_char_sleep > 0:
            time.sleep(per_char_sleep)


def type_text(
    text: str,
    method: str = "paste",
    window: str | int | None = None,
    clear: bool = False,
    enter: bool = False,
    paste_key: str = "ctrl+v",
    delay_ms: int = 12,
    restore_clipboard: bool = False,
) -> dict[str, Any]:
    """Type Unicode text via clipboard paste (default) or native Win32 KEYEVENTF_UNICODE keystrokes."""
    w32.init_win32()
    if window is not None:
        focus_window(window, settle_ms=100)

    if clear:
        press_keys("ctrl+a,backspace", delay_ms=40)
        time.sleep(0.06)

    if method == "paste":
        prev_clip: str | None = None
        if restore_clipboard:
            try:
                prev_clip = clipboard_get()
            except Exception:
                prev_clip = None
        clipboard_set(text)
        time.sleep(0.04)
        press_keys(paste_key, delay_ms=40)
        time.sleep(0.10)
        if restore_clipboard and prev_clip is not None:
            try:
                clipboard_set(prev_clip)
            except Exception:
                pass
    elif method in ("keys", "unicode"):
        _send_unicode_text(text, delay_ms=delay_ms)
    else:
        raise ValueError(f"Unsupported type method: {method!r} (expected 'paste' or 'keys')")

    if enter:
        time.sleep(0.05)
        press_keys("enter", delay_ms=40)

    return {
        "ok": True,
        "action": "type",
        "method": method,
        "length": len(text),
        "cleared": clear,
        "pressed_enter": enter,
    }
