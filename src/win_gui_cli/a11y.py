"""Windows UI Automation (UIA) accessibility tree inspection (zero admin required)."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from . import _win32 as w32
from .windows import _get_process_name, resolve_window


# Standard UIA ControlType IDs (UIAutomationClient.h)
CONTROL_TYPE_NAMES: dict[int, str] = {
    50000: "button",
    50001: "calendar",
    50002: "check box",
    50003: "combo box",
    50004: "edit",
    50005: "hyperlink",
    50006: "image",
    50007: "list item",
    50008: "list",
    50009: "menu",
    50010: "menu bar",
    50011: "menu item",
    50012: "progress bar",
    50013: "radio button",
    50014: "scroll bar",
    50015: "slider",
    50016: "spinner",
    50017: "status bar",
    50018: "tab",
    50019: "tab item",
    50020: "text",
    50021: "tool bar",
    50022: "tool tip",
    50023: "tree",
    50024: "tree item",
    50025: "custom",
    50026: "group",
    50027: "thumb",
    50028: "data grid",
    50029: "data item",
    50030: "document",
    50031: "split button",
    50032: "window",
    50033: "pane",
    50034: "header",
    50035: "header item",
    50036: "table",
    50037: "title bar",
    50038: "separator",
    50039: "semantic zoom",
    50040: "app bar",
}

CLICKABLE_ROLES: set[str] = {
    "button",
    "check box",
    "combo box",
    "edit",
    "hyperlink",
    "list item",
    "menu item",
    "radio button",
    "slider",
    "spinner",
    "split button",
    "tab item",
    "tree item",
    "data item",
    "header item",
    "thumb",
}

CLSID_CUIAutomation = "{ff48dba4-60ef-4201-aa87-54103eef594e}"


def control_type_name(control_type_id: int) -> str:
    """Convert a UIA ControlTypeId integer to a readable role name."""
    return CONTROL_TYPE_NAMES.get(int(control_type_id), f"control_{control_type_id}")


def node_matches_filters(
    name: str,
    automation_id: str,
    role: str,
    bbox: list[int] | None,
    *,
    search: str | None = None,
    role_filter: str | None = None,
    clickable_only: bool = False,
) -> bool:
    """Pure filter predicate for UIA tree nodes (used both live and in unit tests)."""
    if clickable_only and role not in CLICKABLE_ROLES:
        return False
    if role_filter and role_filter.lower() not in role.lower():
        return False
    if search:
        needle = search.lower()
        if needle not in name.lower() and needle not in automation_id.lower():
            return False
    if not search and not role_filter and not clickable_only and not name and not automation_id and bbox is None:
        return False
    return bool(name or automation_id or bbox is not None)


def _create_uia_client() -> tuple[Any, Any]:
    """Initialize comtypes UIAutomationClient using a user-writable cache directory."""
    import comtypes
    import comtypes.client

    gen_dir = Path(tempfile.gettempdir()) / "win-gui-comtypes"
    gen_dir.mkdir(parents=True, exist_ok=True)
    # Ensure comtypes can generate wrappers even when site-packages is read-only
    current_gen = getattr(comtypes.client, "gen_dir", None)
    if not current_gen or not os.access(current_gen, os.W_OK):
        comtypes.client.gen_dir = str(gen_dir)

    try:
        comtypes.CoInitialize()
    except OSError:
        pass

    uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
    uia = comtypes.client.CreateObject(CLSID_CUIAutomation, interface=uia_mod.IUIAutomation)
    return uia, uia_mod


def _extract_bbox(element: Any) -> tuple[list[int] | None, list[int] | None]:
    try:
        rect = element.CurrentBoundingRectangle
        left = int(rect.left)
        top = int(rect.top)
        width = int(rect.right - rect.left)
        height = int(rect.bottom - rect.top)
        if width > 0 and height > 0:
            return [left, top, width, height], [left + width // 2, top + height // 2]
    except Exception:
        pass
    return None, None


def inspect_ui_tree(
    window: str | int | None = None,
    app_filter: str | None = None,
    search: str | None = None,
    role_filter: str | None = None,
    clickable_only: bool = False,
    include_offscreen: bool = False,
    max_depth: int = 8,
    limit: int = 80,
) -> dict[str, Any]:
    """Query Windows UI Automation widgets with screen bounding boxes and centers."""
    w32.init_win32()
    try:
        uia, _uia_mod = _create_uia_client()
    except Exception as exc:
        return {
            "ok": False,
            "error": f"Failed to initialize Windows UI Automation: {exc}",
            "apps": [],
            "count": 0,
            "nodes": [],
        }

    walker = uia.ControlViewWalker
    apps: list[str] = []
    nodes: list[dict[str, Any]] = []
    max_children_per_node = 80

    def walk(element: Any, app_name: str, depth: int) -> None:
        if element is None or depth > max_depth or len(nodes) >= limit:
            return
        try:
            name = (element.CurrentName or "").strip()
            automation_id = (element.CurrentAutomationId or "").strip()
            role = control_type_name(element.CurrentControlType)
            try:
                is_offscreen = bool(element.CurrentIsOffscreen)
            except Exception:
                is_offscreen = False
            try:
                is_enabled = bool(element.CurrentIsEnabled)
            except Exception:
                is_enabled = True

            bbox, center = _extract_bbox(element)

            if (include_offscreen or not is_offscreen) and node_matches_filters(
                name,
                automation_id,
                role,
                bbox,
                search=search,
                role_filter=role_filter,
                clickable_only=clickable_only,
            ):
                node_obj: dict[str, Any] = {
                    "app": app_name,
                    "depth": depth,
                    "role": role,
                    "name": name[:120],
                    "bbox": bbox,
                    "center": center,
                    "enabled": is_enabled,
                }
                if automation_id:
                    node_obj["automation_id"] = automation_id[:80]
                nodes.append(node_obj)

            if depth >= max_depth or len(nodes) >= limit:
                return

            child = walker.GetFirstChildElement(element)
            seen = 0
            while child is not None and seen < max_children_per_node and len(nodes) < limit:
                walk(child, app_name, depth + 1)
                seen += 1
                try:
                    child = walker.GetNextSiblingElement(child)
                except Exception:
                    break
        except Exception:
            return

    if window is not None:
        win = resolve_window(window)
        el = uia.ElementFromHandle(int(win["id"]))
        app_label = win.get("process_name") or win.get("title") or str(win["id"])
        apps.append(app_label)
        walk(el, app_label, 0)
    else:
        root = uia.GetRootElement()
        child = walker.GetFirstChildElement(root)
        while child is not None and len(nodes) < limit:
            try:
                title = (child.CurrentName or "").strip()
                pid = int(child.CurrentProcessId or 0)
                proc = _get_process_name(pid)
                app_label = proc or title or f"pid:{pid}"
                if app_label not in apps:
                    apps.append(app_label)

                matched_app = True
                if app_filter:
                    af = app_filter.lower()
                    matched_app = af in app_label.lower() or af in title.lower()

                if matched_app:
                    walk(child, app_label, 0)
            except Exception:
                pass
            try:
                child = walker.GetNextSiblingElement(child)
            except Exception:
                break

    return {
        "ok": True,
        "apps": apps,
        "count": len(nodes),
        "nodes": nodes,
    }
