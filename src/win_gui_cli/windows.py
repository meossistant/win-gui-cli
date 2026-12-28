"""Windows window enumeration, resolution, focusing, resizing, closing, and detached app launching."""

from __future__ import annotations

import ctypes
import os
import subprocess
import time
from pathlib import Path
from typing import Any

from . import _win32 as w32


IGNORED_CLASSES = {
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow",
    "EdgeUiInputTopWndClass",
    "MultitaskingViewFrame",
}


def _get_process_name(pid: int) -> str:
    """Resolve executable basename for a PID using zero-admin limited query rights."""
    if pid <= 0:
        return ""
    handle = w32.kernel32.OpenProcess(w32.PROCESS_QUERY_LIMITED_INFORMATION, 0, pid)
    if not handle:
        return ""
    try:
        buf_len = ctypes.c_uint32(1024)
        buf = ctypes.create_unicode_buffer(buf_len.value)
        if w32.kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
            return Path(buf.value).name
        return ""
    finally:
        w32.kernel32.CloseHandle(handle)


def _is_cloaked(hwnd: int) -> bool:
    """Return True if a UWP/DWM window is cloaked (hidden on another desktop or suspended)."""
    if w32.dwmapi is None:
        return False
    cloaked = ctypes.c_uint32(0)
    hr = w32.dwmapi.DwmGetWindowAttribute(
        hwnd,
        w32.DWMWA_CLOAKED,
        ctypes.byref(cloaked),
        ctypes.sizeof(cloaked),
    )
    return hr == 0 and cloaked.value != 0


def get_window_rect(hwnd: int, visible_bounds: bool = True) -> dict[str, int]:
    """Return {x, y, width, height} for an HWND (using shadow-free DWM bounds when available)."""
    w32.init_win32()
    rect = w32.RECT()
    got = False
    if visible_bounds and w32.dwmapi is not None:
        hr = w32.dwmapi.DwmGetWindowAttribute(
            hwnd,
            w32.DWMWA_EXTENDED_FRAME_BOUNDS,
            ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        if hr == 0 and (rect.right - rect.left) > 0 and (rect.bottom - rect.top) > 0:
            got = True
    if not got:
        w32.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return {
        "x": int(rect.left),
        "y": int(rect.top),
        "width": int(max(0, rect.right - rect.left)),
        "height": int(max(0, rect.bottom - rect.top)),
    }


def _inspect_hwnd(hwnd: int, active_hwnd: int | None = None, z_order: int = 0) -> dict[str, Any]:
    """Read title, class, process, geometry, and window states for a single HWND."""
    title_len = w32.user32.GetWindowTextLengthW(hwnd)
    if title_len > 0:
        tbuf = ctypes.create_unicode_buffer(title_len + 1)
        w32.user32.GetWindowTextW(hwnd, tbuf, title_len + 1)
        title = tbuf.value
    else:
        title = ""

    cbuf = ctypes.create_unicode_buffer(256)
    w32.user32.GetClassNameW(hwnd, cbuf, 256)
    class_name = cbuf.value

    pid = ctypes.c_uint32(0)
    w32.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    pid_int = int(pid.value)
    proc_name = _get_process_name(pid_int)

    minimized = bool(w32.user32.IsIconic(hwnd))
    maximized = bool(w32.user32.IsZoomed(hwnd))
    geom = get_window_rect(hwnd, visible_bounds=not minimized)

    return {
        "id": int(hwnd),
        "hex_id": hex(int(hwnd)),
        "title": title,
        "class_name": class_name,
        "process_name": proc_name,
        "pid": pid_int,
        "minimized": minimized,
        "maximized": maximized,
        "active": bool(active_hwnd is not None and int(hwnd) == int(active_hwnd)),
        "z_order": int(z_order),
        **geom,
    }


def list_windows(include_all: bool = False) -> list[dict[str, Any]]:
    """List top-level visible Windows windows ordered topmost-first (z_order=0 is frontmost)."""
    w32.init_win32()
    fg = w32.user32.GetForegroundWindow()
    active_hwnd = int(fg) if fg else None

    hwnds: list[int] = []
    cb_type = ctypes.WINFUNCTYPE(ctypes.c_int, w32.HWND, ctypes.c_ssize_t)

    def _cb(hwnd: int, _lparam: int) -> int:
        if hwnd:
            hwnds.append(int(hwnd))
        return 1

    enum_fn = w32.user32.EnumWindows
    enum_fn.argtypes = [cb_type, ctypes.c_ssize_t]
    enum_fn.restype = ctypes.c_int
    enum_fn(cb_type(_cb), 0)

    results: list[dict[str, Any]] = []
    for hwnd in hwnds:
        if not w32.user32.IsWindowVisible(hwnd):
            continue
        if not include_all:
            if _is_cloaked(hwnd):
                continue
            ex_style = w32.user32.GetWindowLongW(hwnd, w32.GWL_EXSTYLE)
            if ex_style & w32.WS_EX_TOOLWINDOW:
                continue

        info = _inspect_hwnd(hwnd, active_hwnd=active_hwnd, z_order=len(results))
        if not include_all:
            if info["class_name"] in IGNORED_CLASSES:
                continue
            if not info["title"].strip():
                continue
            if not info["minimized"] and (info["width"] <= 0 or info["height"] <= 0):
                continue
        results.append(info)

    return results


def match_window_in_list(target: str | int, windows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Resolve a window target (HWND, hex HWND, title, process, or class) from a topmost-first list."""
    raw = str(target).strip()
    if not raw:
        return None

    target_id: int | None = None
    if raw.lower().startswith("0x"):
        try:
            target_id = int(raw, 16)
        except ValueError:
            target_id = None
    elif raw.isdigit():
        target_id = int(raw)

    if target_id is not None:
        for w in windows:
            if int(w["id"]) == target_id:
                return w
        return None

    needle = raw.lower()
    normal = [w for w in windows if w.get("class_name") not in IGNORED_CLASSES]
    candidates = normal or windows

    # Priority: exact title -> title substring -> process_name substring -> class_name substring (topmost first)
    for w in candidates:
        if w.get("title", "").lower() == needle:
            return w
    for w in candidates:
        if needle in w.get("title", "").lower():
            return w
    for w in candidates:
        if needle in w.get("process_name", "").lower():
            return w
    for w in candidates:
        if needle in w.get("class_name", "").lower():
            return w
    return None


def resolve_window(target: str | int) -> dict[str, Any]:
    """Resolve a window by HWND, hex ID, or case-insensitive title/process/class substring."""
    w32.init_win32()
    raw = str(target).strip()
    windows = list_windows(include_all=True)
    matched = match_window_in_list(raw, windows)
    if matched is not None:
        return matched

    # Direct HWND fallback even if hidden/unlisted
    target_id: int | None = None
    if raw.lower().startswith("0x"):
        try:
            target_id = int(raw, 16)
        except ValueError:
            target_id = None
    elif raw.isdigit():
        target_id = int(raw)

    if target_id is not None and w32.user32.IsWindow(target_id):
        fg = w32.user32.GetForegroundWindow()
        return _inspect_hwnd(target_id, active_hwnd=int(fg) if fg else None)

    raise LookupError(f"No visible window matching {target!r}")


def find_window_at_point(x: int, y: int, windows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Pure helper: return the topmost non-minimized window containing (x, y)."""
    for w in windows:
        if w.get("minimized"):
            continue
        if w["x"] <= x < w["x"] + w["width"] and w["y"] <= y < w["y"] + w["height"]:
            return w
    return None


def window_at_point(x: int, y: int) -> dict[str, Any] | None:
    """Return the topmost visible normal window containing global (x, y), or None."""
    return find_window_at_point(int(x), int(y), list_windows(include_all=False))


def focus_window(target: str | int, settle_ms: int = 120) -> dict[str, Any]:
    """Activate and bring a window to the foreground (handles Windows foreground lock)."""
    w32.init_win32()
    win = resolve_window(target)
    hwnd = int(win["id"])

    if w32.user32.IsIconic(hwnd):
        w32.user32.ShowWindow(hwnd, w32.SW_RESTORE)
        time.sleep(0.05)

    fg_before = w32.user32.GetForegroundWindow()
    if not fg_before or int(fg_before) != hwnd:
        w32.user32.AllowSetForegroundWindow(w32.ASFW_ANY)
        w32.user32.SetForegroundWindow(hwnd)

        fg_after = w32.user32.GetForegroundWindow()
        if not fg_after or int(fg_after) != hwnd:
            # AttachThreadInput workaround for Windows foreground activation lock
            cur_tid = w32.kernel32.GetCurrentThreadId()
            fg_tid = w32.user32.GetWindowThreadProcessId(fg_before, None) if fg_before else 0
            target_tid = w32.user32.GetWindowThreadProcessId(hwnd, None)

            attached_fg = False
            attached_target = False
            try:
                if fg_tid and fg_tid != cur_tid:
                    attached_fg = bool(w32.user32.AttachThreadInput(cur_tid, fg_tid, 1))
                if target_tid and target_tid != cur_tid and target_tid != fg_tid:
                    attached_target = bool(w32.user32.AttachThreadInput(cur_tid, target_tid, 1))
                w32.user32.BringWindowToTop(hwnd)
                w32.user32.ShowWindow(hwnd, w32.SW_SHOW)
                w32.user32.SetForegroundWindow(hwnd)
            finally:
                if attached_target:
                    w32.user32.AttachThreadInput(cur_tid, target_tid, 0)
                if attached_fg:
                    w32.user32.AttachThreadInput(cur_tid, fg_tid, 0)

    if settle_ms > 0:
        time.sleep(settle_ms / 1000.0)

    fg_final = w32.user32.GetForegroundWindow()
    return _inspect_hwnd(hwnd, active_hwnd=int(fg_final) if fg_final else None)


def move_resize_window(
    target: str | int,
    x: int | None = None,
    y: int | None = None,
    width: int | None = None,
    height: int | None = None,
    maximize: bool = False,
    minimize: bool = False,
    restore: bool = False,
) -> dict[str, Any]:
    """Move, resize, maximize, minimize, or restore a window."""
    w32.init_win32()
    win = resolve_window(target)
    hwnd = int(win["id"])

    if maximize:
        w32.user32.ShowWindow(hwnd, w32.SW_MAXIMIZE)
    elif minimize:
        w32.user32.ShowWindow(hwnd, w32.SW_MINIMIZE)
    elif restore:
        w32.user32.ShowWindow(hwnd, w32.SW_RESTORE)
    else:
        if w32.user32.IsIconic(hwnd) or w32.user32.IsZoomed(hwnd):
            w32.user32.ShowWindow(hwnd, w32.SW_RESTORE)
            time.sleep(0.05)
        cur = get_window_rect(hwnd, visible_bounds=False)
        nx = cur["x"] if x is None else int(x)
        ny = cur["y"] if y is None else int(y)
        nw = cur["width"] if width is None else int(width)
        nh = cur["height"] if height is None else int(height)
        if not w32.user32.MoveWindow(hwnd, nx, ny, nw, nh, 1):
            err = ctypes.get_last_error()
            raise RuntimeError(
                f"MoveWindow failed for {win['title']!r} (Win32 error {err}). "
                "Elevated windows cannot be moved without Administrator rights."
            )

    time.sleep(0.12)
    fg = w32.user32.GetForegroundWindow()
    return _inspect_hwnd(hwnd, active_hwnd=int(fg) if fg else None)


def close_window(target: str | int, force: bool = False) -> dict[str, Any]:
    """Gracefully close a window (WM_CLOSE) or force-terminate its process."""
    w32.init_win32()
    win = resolve_window(target)
    hwnd = int(win["id"])

    if force:
        pid = int(win["pid"])
        if pid <= 0:
            raise RuntimeError(f"Cannot force-close {win['title']!r}: unknown PID")
        handle = w32.kernel32.OpenProcess(w32.PROCESS_TERMINATE, 0, pid)
        if not handle:
            err = ctypes.get_last_error()
            raise RuntimeError(
                f"Cannot open PID {pid} for termination (Win32 error {err}). "
                "Elevated processes cannot be force-closed without Administrator rights."
            )
        try:
            if not w32.kernel32.TerminateProcess(handle, 1):
                err = ctypes.get_last_error()
                raise RuntimeError(f"TerminateProcess failed for PID {pid} (Win32 error {err})")
        finally:
            w32.kernel32.CloseHandle(handle)
    else:
        if not w32.user32.PostMessageW(hwnd, w32.WM_CLOSE, 0, 0):
            err = ctypes.get_last_error()
            raise RuntimeError(
                f"PostMessageW(WM_CLOSE) failed for {win['title']!r} (Win32 error {err}). "
                "Elevated windows cannot be closed without Administrator rights."
            )

    return {"ok": True, "closed": win, "forced": force}


def launch_app(
    command: list[str],
    cwd: str | None = None,
    wait_window: str | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Launch a Windows GUI application detached so it persists after CLI exits."""
    w32.require_windows("launch")
    if not command:
        raise ValueError("Empty command")

    creationflags = (
        getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    )
    proc = subprocess.Popen(
        command,
        cwd=cwd or os.getcwd(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
        close_fds=True,
    )

    matched_win: dict[str, Any] | None = None
    if wait_window:
        deadline = time.monotonic() + float(timeout)
        while time.monotonic() < deadline:
            try:
                matched_win = resolve_window(wait_window)
                break
            except LookupError:
                time.sleep(0.35)

    return {
        "ok": True,
        "pid": proc.pid,
        "command": command,
        "window": matched_win,
    }
