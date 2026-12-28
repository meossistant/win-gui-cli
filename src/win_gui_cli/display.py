"""Windows display, multi-monitor geometry, DPI, cursor, elevation, and GPU inspection."""

from __future__ import annotations

import ctypes
import json
import platform
import subprocess
from typing import Any

from . import _win32 as w32


def get_virtual_screen() -> dict[str, int]:
    """Return the bounding rectangle of the full Windows virtual screen."""
    w32.init_win32()
    vx = w32.user32.GetSystemMetrics(w32.SM_XVIRTUALSCREEN)
    vy = w32.user32.GetSystemMetrics(w32.SM_YVIRTUALSCREEN)
    vw = w32.user32.GetSystemMetrics(w32.SM_CXVIRTUALSCREEN)
    vh = w32.user32.GetSystemMetrics(w32.SM_CYVIRTUALSCREEN)
    if vw <= 0 or vh <= 0:
        vx, vy = 0, 0
        vw = w32.user32.GetSystemMetrics(w32.SM_CXSCREEN)
        vh = w32.user32.GetSystemMetrics(w32.SM_CYSCREEN)
    return {"x": int(vx), "y": int(vy), "width": int(vw), "height": int(vh)}


def list_monitors() -> list[dict[str, Any]]:
    """Enumerate all active Windows monitors with physical geometry and DPI scale."""
    w32.init_win32()
    monitors: list[dict[str, Any]] = []

    cb_type = ctypes.WINFUNCTYPE(
        ctypes.c_int,
        w32.HMONITOR,
        ctypes.c_void_p,
        ctypes.POINTER(w32.RECT),
        ctypes.c_ssize_t,
    )

    def _callback(hmon: int, _hdc: int, _lprect: Any, _lparam: int) -> int:
        info = w32.MONITORINFO()
        info.cbSize = ctypes.sizeof(w32.MONITORINFO)
        if not w32.user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return 1

        rc = info.rcMonitor
        wk = info.rcWork
        primary = bool(info.dwFlags & w32.MONITORINFOF_PRIMARY)

        dpi_x = ctypes.c_uint(96)
        dpi_y = ctypes.c_uint(96)
        if w32.shcore is not None:
            try:
                w32.shcore.GetDpiForMonitor(
                    hmon,
                    w32.MDT_EFFECTIVE_DPI,
                    ctypes.byref(dpi_x),
                    ctypes.byref(dpi_y),
                )
            except Exception:
                pass

        monitors.append(
            {
                "x": int(rc.left),
                "y": int(rc.top),
                "width": int(rc.right - rc.left),
                "height": int(rc.bottom - rc.top),
                "work_area": [
                    int(wk.left),
                    int(wk.top),
                    int(wk.right - wk.left),
                    int(wk.bottom - wk.top),
                ],
                "primary": primary,
                "dpi": int(dpi_x.value),
                "scale_factor": round(dpi_x.value / 96.0, 2),
            }
        )
        return 1

    enum_fn = w32.user32.EnumDisplayMonitors
    enum_fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, cb_type, ctypes.c_ssize_t]
    enum_fn.restype = ctypes.c_int
    enum_fn(None, None, cb_type(_callback), 0)

    # Place primary monitor first (index 1) for deterministic ordering
    monitors.sort(key=lambda m: (not m["primary"], m["x"], m["y"]))
    for idx, mon in enumerate(monitors, start=1):
        mon["index"] = idx

    if not monitors:
        vs = get_virtual_screen()
        monitors.append(
            {
                "index": 1,
                "x": vs["x"],
                "y": vs["y"],
                "width": vs["width"],
                "height": vs["height"],
                "work_area": [vs["x"], vs["y"], vs["width"], vs["height"]],
                "primary": True,
                "dpi": 96,
                "scale_factor": 1.0,
            }
        )

    return monitors


def get_monitor_bounds(monitor: int = 0) -> dict[str, int]:
    """Return {x, y, width, height} for monitor 0 (virtual desktop) or 1..N."""
    if monitor == 0:
        return get_virtual_screen()
    mons = list_monitors()
    if monitor < 1 or monitor > len(mons):
        raise ValueError(f"Invalid monitor index {monitor}; available monitors: 1..{len(mons)} (or 0 for all)")
    m = mons[monitor - 1]
    return {"x": m["x"], "y": m["y"], "width": m["width"], "height": m["height"]}


def get_cursor_position() -> dict[str, int]:
    """Return current global cursor position {x, y}."""
    w32.init_win32()
    pt = w32.POINT()
    if not w32.user32.GetCursorPos(ctypes.byref(pt)):
        return {}
    return {"x": int(pt.x), "y": int(pt.y)}


def get_gpu_info() -> list[dict[str, Any]]:
    """Query installed display adapters via PowerShell CIM (zero admin required)."""
    ps_cmd = (
        "Get-CimInstance Win32_VideoController | "
        "Select-Object Name,AdapterCompatibility,DriverVersion,CurrentHorizontalResolution,"
        "CurrentVerticalResolution,Status | ConvertTo-Json -Compress"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if res.returncode != 0 or not res.stdout.strip():
            return [{"error": res.stderr.strip() or "PowerShell CIM query returned no data"}]
        raw = json.loads(res.stdout)
        return raw if isinstance(raw, list) else [raw]
    except Exception as exc:
        return [{"error": str(exc)}]


def get_display_status(monitor: int = 0, check_gpu: bool = False) -> dict[str, Any]:
    """Return display geometry, monitors, DPI mode, cursor, elevation, and optional GPU info."""
    w32.init_win32()
    dpi_mode = w32.enable_dpi_awareness()
    vs = get_virtual_screen()
    monitors = list_monitors()
    bounds = get_monitor_bounds(monitor) if monitor != 0 else vs

    status: dict[str, Any] = {
        "ok": True,
        "platform": "windows",
        "windows_version": platform.version(),
        "elevated": w32.is_process_elevated(),
        "dpi_awareness": dpi_mode,
        "monitor": monitor,
        "width": bounds["width"],
        "height": bounds["height"],
        "virtual_screen": vs,
        "monitors": monitors,
        "cursor": get_cursor_position(),
    }

    if check_gpu:
        status["gpu"] = get_gpu_info()

    return status
