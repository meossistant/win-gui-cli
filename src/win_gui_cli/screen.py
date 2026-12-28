"""Screenshot capture, region/window cropping, global coordinate grid overlay, and screen diff waiting."""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import _win32 as w32
from .display import get_monitor_bounds, get_virtual_screen
from .windows import resolve_window


DEFAULT_SHOT_DIR = Path(tempfile.gettempdir()) / "win-gui"


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    win_dir = os.environ.get("WINDIR", r"C:\Windows")
    candidates = [
        os.path.join(win_dir, "Fonts", "consolab.ttf"),
        os.path.join(win_dir, "Fonts", "lucon.ttf"),
        os.path.join(win_dir, "Fonts", "arialbd.ttf"),
        os.path.join(win_dir, "Fonts", "segoeui.ttf"),
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    ]
    for fp in candidates:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _grab_region_image(x: int, y: int, width: int, height: int) -> Image.Image:
    """Capture a screen rectangle in global virtual-screen coordinates using mss."""
    w32.init_win32()
    if width <= 0 or height <= 0:
        raise ValueError(f"Capture region must have positive dimensions, got {width}x{height}")
    try:
        import mss

        with mss.mss() as sct:
            raw = sct.grab({"left": int(x), "top": int(y), "width": int(width), "height": int(height)})
            return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    except ImportError:
        from PIL import ImageGrab

        return ImageGrab.grab(bbox=(int(x), int(y), int(x + width), int(y + height)), all_screens=True).convert("RGB")


def draw_coordinate_grid(
    img: Image.Image,
    origin_x: int = 0,
    origin_y: int = 0,
    step: int = 200,
) -> Image.Image:
    """Overlay crisp global-coordinate grid lines and readable labels onto an image."""
    step = max(50, int(step))
    base = img.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = base.size

    font_axis = _load_font(15)
    font_node = _load_font(12)

    line_major = (0, 220, 255, 115)
    line_minor = (0, 220, 255, 48)
    pill_bg = (10, 14, 22, 205)
    pill_fg = (255, 240, 120, 255)
    node_bg = (10, 14, 22, 175)
    node_fg = (120, 235, 255, 240)

    # Minor grid lines at half-step
    minor = step // 2
    first_mx = ((origin_x + minor - 1) // minor) * minor
    for gx in range(first_mx, origin_x + w, minor):
        if gx % step == 0:
            continue
        lx = gx - origin_x
        draw.line([(lx, 0), (lx, h)], fill=line_minor, width=1)

    first_my = ((origin_y + minor - 1) // minor) * minor
    for gy in range(first_my, origin_y + h, minor):
        if gy % step == 0:
            continue
        ly = gy - origin_y
        draw.line([(0, ly), (w, ly)], fill=line_minor, width=1)

    # Major grid lines + ruler ticks
    first_x = ((origin_x + step - 1) // step) * step
    first_y = ((origin_y + step - 1) // step) * step

    major_xs = list(range(first_x, origin_x + w, step))
    major_ys = list(range(first_y, origin_y + h, step))

    for gx in major_xs:
        lx = gx - origin_x
        draw.line([(lx, 0), (lx, h)], fill=line_major, width=1)
        label = str(gx)
        bbox = draw.textbbox((0, 0), label, font=font_axis)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        tx = min(max(lx + 3, 2), max(2, w - tw - 8))
        draw.rectangle([tx - 2, 2, tx + tw + 4, th + 6], fill=pill_bg)
        draw.text((tx + 1, 3), label, fill=pill_fg, font=font_axis)

    for gy in major_ys:
        ly = gy - origin_y
        draw.line([(0, ly), (w, ly)], fill=line_major, width=1)
        label = str(gy)
        bbox = draw.textbbox((0, 0), label, font=font_axis)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        ty = min(max(ly + 3, 26), max(26, h - th - 8))
        draw.rectangle([2, ty - 2, tw + 8, ty + th + 4], fill=pill_bg)
        draw.text((5, ty), label, fill=pill_fg, font=font_axis)

    # Subtle intersection tags at every 2nd major intersection (or every major if cropped small)
    stride = 1 if max(w, h) <= 1200 else 2
    for xi, gx in enumerate(major_xs):
        if xi % stride != 0:
            continue
        lx = gx - origin_x
        if lx < 60 or lx > w - 85:
            continue
        for yi, gy in enumerate(major_ys):
            if yi % stride != 0:
                continue
            ly = gy - origin_y
            if ly < 35 or ly > h - 30:
                continue
            tag = f"{gx},{gy}"
            bbox = draw.textbbox((0, 0), tag, font=font_node)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            draw.ellipse([lx - 2, ly - 2, lx + 2, ly + 2], fill=(255, 90, 90, 230))
            draw.rectangle([lx + 4, ly + 3, lx + tw + 8, ly + th + 7], fill=node_bg)
            draw.text((lx + 6, ly + 4), tag, fill=node_fg, font=font_node)

    return Image.alpha_composite(base, overlay).convert("RGB")


def parse_region(region_str: str) -> tuple[int, int, int, int]:
    """Parse 'x,y,w,h' string into integer tuple (x and y may be negative on multi-monitor setups)."""
    parts = [int(p.strip()) for p in region_str.split(",")]
    if len(parts) != 4 or parts[2] <= 0 or parts[3] <= 0:
        raise ValueError("Region must be 'x,y,w,h' with positive width and height")
    return (parts[0], parts[1], parts[2], parts[3])


def clamp_box_to_bounds(
    x: int,
    y: int,
    w: int,
    h: int,
    bounds: dict[str, int],
) -> tuple[int, int, int, int]:
    """Clamp rectangle (x, y, w, h) to virtual screen bounds and return (x, y, width, height)."""
    bx1, by1 = bounds["x"], bounds["y"]
    bx2, by2 = bx1 + bounds["width"], by1 + bounds["height"]
    x1 = max(bx1, int(x))
    y1 = max(by1, int(y))
    x2 = min(bx2, int(x) + int(w))
    y2 = min(by2, int(y) + int(h))
    if x2 <= x1 or y2 <= y1:
        raise ValueError(
            f"Region ({x}, {y}, {w}, {h}) does not intersect screen bounds "
            f"({bx1}, {by1}, {bounds['width']}x{bounds['height']})"
        )
    return (x1, y1, x2 - x1, y2 - y1)


def capture_screenshot(
    output: str | None = None,
    monitor: int = 0,
    region: tuple[int, int, int, int] | None = None,
    window: str | int | None = None,
    grid: int | None = None,
    scale: float | None = None,
) -> dict[str, Any]:
    """Capture screen, monitor, window, or region PNG with optional global coordinate grid."""
    w32.init_win32()
    DEFAULT_SHOT_DIR.mkdir(parents=True, exist_ok=True)
    dest = Path(output) if output else DEFAULT_SHOT_DIR / f"shot_{int(time.time() * 1000)}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)

    vs = get_virtual_screen()
    win_info: dict[str, Any] | None = None

    if region is not None:
        rx, ry, rw, rh = clamp_box_to_bounds(*region, bounds=vs)
    elif window is not None:
        win_info = resolve_window(window)
        if win_info.get("minimized"):
            raise RuntimeError(f"Window {win_info['title']!r} is minimized; focus or restore it before capturing.")
        rx, ry, rw, rh = clamp_box_to_bounds(
            win_info["x"],
            win_info["y"],
            win_info["width"],
            win_info["height"],
            bounds=vs,
        )
    else:
        mon_bounds = get_monitor_bounds(monitor)
        rx, ry, rw, rh = mon_bounds["x"], mon_bounds["y"], mon_bounds["width"], mon_bounds["height"]

    img = _grab_region_image(rx, ry, rw, rh)

    if grid is not None and grid > 0:
        img = draw_coordinate_grid(img, origin_x=rx, origin_y=ry, step=grid)

    if scale is not None and scale != 1.0:
        if scale <= 0.05 or scale > 4.0:
            raise ValueError("scale must be in (0.05, 4.0]")
        nw = max(1, int(round(img.width * scale)))
        nh = max(1, int(round(img.height * scale)))
        img = img.resize((nw, nh), Image.Resampling.LANCZOS)

    img.save(dest, format="PNG")
    return {
        "ok": True,
        "path": str(dest.resolve()),
        "screen_size": [vs["width"], vs["height"]],
        "image_size": [img.width, img.height],
        "origin": [rx, ry],
        "grid_step": grid,
        "scale": scale or 1.0,
        "window": win_info,
    }


def diff_percent(a: np.ndarray, b: np.ndarray) -> float:
    """Compute percentage of pixels whose max RGB channel diff exceeds 10."""
    if a.shape != b.shape:
        return 100.0
    delta = np.abs(a - b).max(axis=2)
    changed = np.count_nonzero(delta > 10)
    return float(changed) * 100.0 / float(delta.size)


def _grab_downsampled_array(x: int, y: int, w: int, h: int) -> np.ndarray:
    img = _grab_region_image(x, y, w, h)
    img.thumbnail((640, 360))
    return np.asarray(img, dtype=np.int16)


def wait_for_change(
    monitor: int = 0,
    timeout: float = 10.0,
    threshold_pct: float = 0.3,
    interval_ms: int = 250,
    settle_ms: int = 500,
    region: tuple[int, int, int, int] | None = None,
    window: str | int | None = None,
) -> dict[str, Any]:
    """Wait until screen pixels differ from baseline by >= threshold_pct, then wait to settle."""
    w32.init_win32()
    vs = get_virtual_screen()

    if region is not None:
        rx, ry, rw, rh = clamp_box_to_bounds(*region, bounds=vs)
    elif window is not None:
        win_info = resolve_window(window)
        rx, ry, rw, rh = clamp_box_to_bounds(
            win_info["x"], win_info["y"], win_info["width"], win_info["height"], bounds=vs
        )
    else:
        mon_bounds = get_monitor_bounds(monitor)
        rx, ry, rw, rh = mon_bounds["x"], mon_bounds["y"], mon_bounds["width"], mon_bounds["height"]

    start = time.monotonic()
    baseline = _grab_downsampled_array(rx, ry, rw, rh)
    changed = False
    max_diff = 0.0
    last_frame = baseline
    last_change_t = start

    while time.monotonic() - start < timeout:
        time.sleep(max(0.05, interval_ms / 1000.0))
        cur = _grab_downsampled_array(rx, ry, rw, rh)
        diff_base = diff_percent(baseline, cur)
        diff_prev = diff_percent(last_frame, cur)
        max_diff = max(max_diff, diff_base)
        now = time.monotonic()

        if not changed and diff_base >= threshold_pct:
            changed = True
            last_change_t = now
        elif changed:
            if diff_prev >= threshold_pct:
                last_change_t = now
            elif (now - last_change_t) * 1000.0 >= settle_ms:
                return {
                    "ok": True,
                    "changed": True,
                    "settled": True,
                    "elapsed_ms": int((now - start) * 1000),
                    "max_diff_pct": round(max_diff, 3),
                }
        last_frame = cur

    return {
        "ok": True,
        "changed": changed,
        "settled": False,
        "elapsed_ms": int((time.monotonic() - start) * 1000),
        "max_diff_pct": round(max_diff, 3),
    }
