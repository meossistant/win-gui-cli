"""Low-level user-space Win32 ctypes definitions and DPI-awareness helpers.

All APIs used here operate strictly in user space and require zero
Administrator privileges. On non-Windows hosts this module still imports
cleanly so cross-platform unit tests and CLI inspection work anywhere.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Any

IS_WINDOWS = sys.platform == "win32"

# Fixed-width Win32 primitive types (safe across Windows LLP64 & Linux LP64)
ULONG_PTR = ctypes.c_size_t
HWND = ctypes.c_void_p
HMONITOR = ctypes.c_void_p
HANDLE = ctypes.c_void_p

# System metrics
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
SM_CXSCREEN = 0
SM_CYSCREEN = 1

# Monitor flags / DPI
MONITORINFOF_PRIMARY = 0x00000001
MDT_EFFECTIVE_DPI = 0

# Window styles / messages / ShowWindow commands
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
SW_HIDE = 0
SW_SHOWNORMAL = 1
SW_SHOWMINIMIZED = 2
SW_MAXIMIZE = 3
SW_SHOW = 5
SW_MINIMIZE = 6
SW_RESTORE = 9
WM_CLOSE = 0x0010
ASFW_ANY = 0xFFFFFFFF

# DWM attributes
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14

# Process access rights (no admin required for user-owned / limited queries)
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001

# SendInput types & flags
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
INPUT_HARDWARE = 2

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
WHEEL_DELTA = 120

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

# Clipboard & global memory
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


class POINT(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_int32),
        ("y", ctypes.c_int32),
    ]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_int32),
        ("top", ctypes.c_int32),
        ("right", ctypes.c_int32),
        ("bottom", ctypes.c_int32),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", ctypes.c_uint32),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_int32),
        ("dy", ctypes.c_int32),
        ("mouseData", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_uint16),
        ("wScan", ctypes.c_uint16),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_uint32),
        ("wParamL", ctypes.c_uint16),
        ("wParamH", ctypes.c_uint16),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("union",)
    _fields_ = [
        ("type", ctypes.c_uint32),
        ("union", _INPUT_UNION),
    ]


_dpi_mode: str | None = None
_dlls_configured = False
user32: Any = None
kernel32: Any = None
dwmapi: Any = None
shcore: Any = None
shell32: Any = None


def require_windows(feature: str = "win-gui") -> None:
    """Raise a clear error when Win32 operations are invoked on non-Windows OS."""
    if not IS_WINDOWS:
        raise RuntimeError(f"{feature} requires Microsoft Windows (current platform: {sys.platform})")


def init_win32() -> None:
    """Configure Win32 DLL function signatures and enable per-monitor DPI awareness."""
    global _dlls_configured, user32, kernel32, dwmapi, shcore, shell32
    require_windows()
    if _dlls_configured:
        return

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    try:
        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    except OSError:
        dwmapi = None
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
    except OSError:
        shcore = None

    # user32 display & cursor
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int

    user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    user32.GetCursorPos.restype = ctypes.c_int

    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.SetCursorPos.restype = ctypes.c_int

    user32.GetMonitorInfoW.argtypes = [HMONITOR, ctypes.POINTER(MONITORINFO)]
    user32.GetMonitorInfoW.restype = ctypes.c_int

    # user32 windows
    user32.IsWindow.argtypes = [HWND]
    user32.IsWindow.restype = ctypes.c_int

    user32.IsWindowVisible.argtypes = [HWND]
    user32.IsWindowVisible.restype = ctypes.c_int

    user32.IsIconic.argtypes = [HWND]
    user32.IsIconic.restype = ctypes.c_int

    user32.IsZoomed.argtypes = [HWND]
    user32.IsZoomed.restype = ctypes.c_int

    user32.GetWindowTextLengthW.argtypes = [HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int

    user32.GetWindowTextW.argtypes = [HWND, ctypes.c_wchar_p, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int

    user32.GetClassNameW.argtypes = [HWND, ctypes.c_wchar_p, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int

    user32.GetWindowRect.argtypes = [HWND, ctypes.POINTER(RECT)]
    user32.GetWindowRect.restype = ctypes.c_int

    user32.GetWindowLongW.argtypes = [HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_int32

    user32.GetWindowThreadProcessId.argtypes = [HWND, ctypes.POINTER(ctypes.c_uint32)]
    user32.GetWindowThreadProcessId.restype = ctypes.c_uint32

    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = HWND

    user32.SetForegroundWindow.argtypes = [HWND]
    user32.SetForegroundWindow.restype = ctypes.c_int

    user32.BringWindowToTop.argtypes = [HWND]
    user32.BringWindowToTop.restype = ctypes.c_int

    user32.ShowWindow.argtypes = [HWND, ctypes.c_int]
    user32.ShowWindow.restype = ctypes.c_int

    user32.MoveWindow.argtypes = [HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    user32.MoveWindow.restype = ctypes.c_int

    user32.PostMessageW.argtypes = [HWND, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.PostMessageW.restype = ctypes.c_int

    user32.AttachThreadInput.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int]
    user32.AttachThreadInput.restype = ctypes.c_int

    user32.AllowSetForegroundWindow.argtypes = [ctypes.c_uint32]
    user32.AllowSetForegroundWindow.restype = ctypes.c_int

    # user32 input
    user32.SendInput.argtypes = [ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = ctypes.c_uint

    user32.VkKeyScanW.argtypes = [ctypes.c_wchar]
    user32.VkKeyScanW.restype = ctypes.c_short

    user32.MapVirtualKeyW.argtypes = [ctypes.c_uint, ctypes.c_uint]
    user32.MapVirtualKeyW.restype = ctypes.c_uint

    # user32 clipboard
    user32.OpenClipboard.argtypes = [HWND]
    user32.OpenClipboard.restype = ctypes.c_int

    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_int

    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = ctypes.c_int

    user32.IsClipboardFormatAvailable.argtypes = [ctypes.c_uint]
    user32.IsClipboardFormatAvailable.restype = ctypes.c_int

    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = HANDLE

    user32.SetClipboardData.argtypes = [ctypes.c_uint, HANDLE]
    user32.SetClipboardData.restype = HANDLE

    # kernel32
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = HANDLE

    kernel32.GlobalLock.argtypes = [HANDLE]
    kernel32.GlobalLock.restype = ctypes.c_void_p

    kernel32.GlobalUnlock.argtypes = [HANDLE]
    kernel32.GlobalUnlock.restype = ctypes.c_int

    kernel32.GlobalFree.argtypes = [HANDLE]
    kernel32.GlobalFree.restype = HANDLE

    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = ctypes.c_uint32

    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel32.OpenProcess.restype = HANDLE

    kernel32.QueryFullProcessImageNameW.argtypes = [
        HANDLE,
        ctypes.c_uint32,
        ctypes.c_wchar_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    kernel32.QueryFullProcessImageNameW.restype = ctypes.c_int

    kernel32.TerminateProcess.argtypes = [HANDLE, ctypes.c_uint]
    kernel32.TerminateProcess.restype = ctypes.c_int

    kernel32.CloseHandle.argtypes = [HANDLE]
    kernel32.CloseHandle.restype = ctypes.c_int

    # dwmapi
    if dwmapi is not None:
        dwmapi.DwmGetWindowAttribute.argtypes = [HWND, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_int32

    # shcore
    if shcore is not None:
        try:
            shcore.GetDpiForMonitor.argtypes = [
                HMONITOR,
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_uint),
                ctypes.POINTER(ctypes.c_uint),
            ]
            shcore.GetDpiForMonitor.restype = ctypes.c_int32
        except AttributeError:
            pass

    # shell32
    try:
        shell32.IsUserAnAdmin.argtypes = []
        shell32.IsUserAnAdmin.restype = ctypes.c_int
    except AttributeError:
        pass

    _dlls_configured = True
    enable_dpi_awareness()


def enable_dpi_awareness() -> str:
    """Enable per-monitor DPI awareness v2 so all coordinates match physical pixels."""
    global _dpi_mode
    if _dpi_mode is not None:
        return _dpi_mode
    if not IS_WINDOWS:
        _dpi_mode = "non_windows"
        return _dpi_mode

    if not _dlls_configured:
        init_win32()
        if _dpi_mode is not None:
            return _dpi_mode

    # 1. Per-Monitor V2 (Windows 10 1703+)
    try:
        fn = user32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = ctypes.c_int
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = (DPI_AWARENESS_CONTEXT)-4
        if fn(ctypes.c_void_p(-4)):
            _dpi_mode = "per_monitor_v2"
            return _dpi_mode
    except Exception:
        pass

    # 2. Per-Monitor (Windows 8.1+)
    if shcore is not None:
        try:
            fn = shcore.SetProcessDpiAwareness
            fn.argtypes = [ctypes.c_int]
            fn.restype = ctypes.c_int32
            hr = fn(2)  # PROCESS_PER_MONITOR_DPI_AWARE
            # S_OK (0) or E_ACCESSDENIED (already set)
            if hr in (0, -2147024891):
                _dpi_mode = "per_monitor"
                return _dpi_mode
        except Exception:
            pass

    # 3. System DPI aware (Vista+)
    try:
        fn = user32.SetProcessDPIAware
        fn.argtypes = []
        fn.restype = ctypes.c_int
        if fn():
            _dpi_mode = "system"
            return _dpi_mode
    except Exception:
        pass

    _dpi_mode = "unaware"
    return _dpi_mode


def is_process_elevated() -> bool:
    """Return True if the current process is running with Administrator rights."""
    if not IS_WINDOWS:
        return False
    init_win32()
    try:
        return bool(shell32.IsUserAnAdmin())
    except Exception:
        return False


def send_inputs(inputs: list[INPUT]) -> int:
    """Dispatch a batch of Win32 INPUT events via SendInput."""
    init_win32()
    if not inputs:
        return 0
    arr = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    if sent != len(inputs):
        err = ctypes.get_last_error()
        raise RuntimeError(
            f"SendInput sent {sent}/{len(inputs)} events (Win32 error {err}). "
            "If targeting an elevated (Administrator) window without admin rights, Windows UIPI blocks input."
        )
    return int(sent)


def normalize_virtual_screen_coords(
    x: int,
    y: int,
    vleft: int,
    vtop: int,
    vwidth: int,
    vheight: int,
) -> tuple[int, int]:
    """Map global virtual-screen pixel coordinates (x, y) to Win32 [0..65535] space."""
    nx = int(round((int(x) - int(vleft)) * 65535.0 / max(1, int(vwidth) - 1)))
    ny = int(round((int(y) - int(vtop)) * 65535.0 / max(1, int(vheight) - 1)))
    return max(0, min(65535, nx)), max(0, min(65535, ny))
