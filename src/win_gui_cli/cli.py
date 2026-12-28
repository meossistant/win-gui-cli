"""CLI entrypoint for win-gui (zero-admin Windows desktop automation CLI)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any

from . import __version__
from .a11y import inspect_ui_tree
from .display import get_display_status
from .input_ctl import click, clipboard_get, clipboard_set, drag, move_mouse, press_keys, scroll, type_text
from .screen import capture_screenshot, parse_region, wait_for_change
from .skill_cmd import SKILL_NAME, get_bundled_skill_path, install_skill, read_bundled_skill
from .windows import close_window, focus_window, launch_app, list_windows, move_resize_window


def _add_post_shot_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--after-ms", type=int, default=350, help="Wait ms before taking post-action screenshot")
    p.add_argument(
        "--screenshot",
        nargs="?",
        const="__AUTO__",
        default=None,
        metavar="PATH",
        help="Capture screenshot after action (optional explicit path)",
    )
    p.add_argument(
        "--grid",
        nargs="?",
        type=int,
        const=200,
        default=None,
        metavar="STEP",
        help="Overlay coordinate grid on post-action screenshot (default step 200px)",
    )


def _maybe_post_screenshot(args: argparse.Namespace, result: dict[str, Any]) -> dict[str, Any]:
    shot_arg = getattr(args, "screenshot", None)
    if shot_arg is not None:
        after_ms = getattr(args, "after_ms", 350)
        if after_ms > 0:
            time.sleep(after_ms / 1000.0)
        out_path = None if shot_arg == "__AUTO__" else shot_arg
        result["screenshot"] = capture_screenshot(
            output=out_path,
            monitor=args.monitor,
            grid=getattr(args, "grid", None),
        )
    return result


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--monitor",
        type=int,
        default=argparse.SUPPRESS,
        help="Target monitor index: 0 = full virtual desktop (default), 1 = primary, 2..N = secondary",
    )
    common.add_argument("--pretty", action="store_true", default=argparse.SUPPRESS, help="Pretty-print JSON output")

    parser = argparse.ArgumentParser(
        prog="win-gui",
        description="Zero-admin Windows desktop automation CLI with structured JSON output.",
    )
    parser.add_argument(
        "--monitor",
        type=int,
        default=0,
        help="Target monitor index: 0 = full virtual desktop (default), 1 = primary, 2..N = secondary",
    )
    parser.add_argument("--pretty", action="store_true", default=False, help="Pretty-print JSON output")
    parser.add_argument("--version", action="version", version=f"win-gui-cli {__version__}")

    sub = parser.add_subparsers(dest="command", required=True)

    # status
    p_status = sub.add_parser(
        "status",
        parents=[common],
        help="Show monitors, DPI mode, cursor position, elevation state, and optional GPU info",
    )
    p_status.add_argument("--gpu", action="store_true", help="Include Windows video controller details via CIM")

    # screenshot
    p_shot = sub.add_parser(
        "screenshot",
        parents=[common],
        help="Capture desktop, monitor, region, or window PNG with optional coordinate grid",
    )
    p_shot.add_argument("-o", "--output", default=None, help="Output PNG path (default: %%TEMP%%/win-gui/shot_<ts>.png)")
    p_shot.add_argument("--region", default=None, help="Crop region as 'x,y,w,h' (global virtual-screen coordinates)")
    p_shot.add_argument("--window", default=None, help="Crop to window HWND, title, process, or class substring")
    p_shot.add_argument(
        "--grid",
        nargs="?",
        type=int,
        const=200,
        default=None,
        metavar="STEP",
        help="Draw global coordinate grid overlay (default 200px)",
    )
    p_shot.add_argument("--scale", type=float, default=None, help="Resize output by scale factor (e.g. 0.5)")

    # click
    p_click = sub.add_parser("click", parents=[common], help="Click at global screen coordinates (X, Y)")
    p_click.add_argument("x", type=int)
    p_click.add_argument("y", type=int)
    p_click.add_argument("--button", default="left", choices=["left", "middle", "right"])
    p_click.add_argument("--double", action="store_true", help="Double-click")
    p_click.add_argument("--triple", action="store_true", help="Triple-click")
    p_click.add_argument("--window", default=None, help="Focus this window before clicking")
    p_click.add_argument("--no-auto-focus", action="store_true", help="Do not auto-focus topmost window under cursor")
    p_click.add_argument("--delay-ms", type=int, default=40, help="Pause between move and click")
    _add_post_shot_args(p_click)

    # move
    p_move = sub.add_parser("move", parents=[common], help="Move cursor to global (X, Y)")
    p_move.add_argument("x", type=int)
    p_move.add_argument("y", type=int)

    # drag
    p_drag = sub.add_parser("drag", parents=[common], help="Drag smoothly from (X1, Y1) to (X2, Y2)")
    p_drag.add_argument("x1", type=int)
    p_drag.add_argument("y1", type=int)
    p_drag.add_argument("x2", type=int)
    p_drag.add_argument("y2", type=int)
    p_drag.add_argument("--button", default="left", choices=["left", "middle", "right"])
    p_drag.add_argument("--steps", type=int, default=12)
    p_drag.add_argument("--duration-ms", type=int, default=300)
    p_drag.add_argument("--window", default=None)
    p_drag.add_argument("--no-auto-focus", action="store_true")
    _add_post_shot_args(p_drag)

    # scroll
    p_scroll = sub.add_parser("scroll", parents=[common], help="Scroll mouse wheel at (X, Y)")
    p_scroll.add_argument("x", type=int)
    p_scroll.add_argument("y", type=int)
    p_scroll.add_argument("--direction", "-d", default="down", choices=["up", "down", "left", "right"])
    p_scroll.add_argument("--amount", "-n", type=int, default=3)
    p_scroll.add_argument("--window", default=None)
    p_scroll.add_argument("--no-auto-focus", action="store_true")
    _add_post_shot_args(p_scroll)

    # type
    p_type = sub.add_parser("type", parents=[common], help="Type Unicode text via clipboard paste or KEYEVENTF_UNICODE")
    p_type.add_argument("text", help="Text to input (full Unicode supported)")
    p_type.add_argument("--method", default="paste", choices=["paste", "keys", "unicode"])
    p_type.add_argument("--paste-key", default="ctrl+v", help="Hotkey used when method=paste (e.g. ctrl+shift+v)")
    p_type.add_argument("--window", default=None, help="Focus window before typing")
    p_type.add_argument("--clear", action="store_true", help="Send Ctrl+A, BackSpace before typing")
    p_type.add_argument("--enter", action="store_true", help="Press Enter after typing")
    p_type.add_argument("--delay-ms", type=int, default=12, help="Per-character delay for method=keys/unicode")
    p_type.add_argument("--restore-clipboard", action="store_true", help="Restore prior clipboard text after paste")
    _add_post_shot_args(p_type)

    # press
    p_press = sub.add_parser(
        "press",
        parents=[common],
        help="Press key or hotkey (e.g. enter, esc, ctrl+l, 'ctrl+a,backspace')",
    )
    p_press.add_argument("keys", help="Key chord or comma-separated sequence")
    p_press.add_argument("--window", default=None, help="Focus window before pressing keys")
    p_press.add_argument("--repeat", type=int, default=1)
    p_press.add_argument("--delay-ms", type=int, default=50)
    _add_post_shot_args(p_press)

    # clipboard
    p_clip = sub.add_parser("clipboard", parents=[common], help="Read or write Windows clipboard (Unicode)")
    clip_sub = p_clip.add_subparsers(dest="clip_action", required=True)
    clip_sub.add_parser("get", parents=[common], help="Read current clipboard text")
    p_clip_set = clip_sub.add_parser("set", parents=[common], help="Set clipboard text")
    p_clip_set.add_argument("text")

    # windows
    p_win = sub.add_parser(
        "windows",
        parents=[common],
        help="List visible top-level windows (topmost first) with bounds, PID, and process name",
    )
    p_win.add_argument("--all", action="store_true", help="Include tool, untitled, and cloaked windows")

    # focus
    p_focus = sub.add_parser(
        "focus",
        parents=[common],
        help="Activate and bring a window to foreground by HWND, title, process, or class substring",
    )
    p_focus.add_argument("target")
    _add_post_shot_args(p_focus)

    # window-move
    p_wmove = sub.add_parser("window-move", parents=[common], help="Move, resize, maximize, minimize, or restore a window")
    p_wmove.add_argument("target")
    p_wmove.add_argument("--x", type=int, default=None)
    p_wmove.add_argument("--y", type=int, default=None)
    p_wmove.add_argument("--width", type=int, default=None)
    p_wmove.add_argument("--height", type=int, default=None)
    p_wmove.add_argument("--maximize", action="store_true")
    p_wmove.add_argument("--minimize", action="store_true")
    p_wmove.add_argument("--restore", action="store_true")
    _add_post_shot_args(p_wmove)

    # window-close
    p_wclose = sub.add_parser("window-close", parents=[common], help="Close (WM_CLOSE) or force-terminate a window")
    p_wclose.add_argument("target")
    p_wclose.add_argument("--force", action="store_true", help="Force-terminate owning user process")

    # launch
    p_launch = sub.add_parser("launch", parents=[common], help="Launch a Windows GUI app detached")
    p_launch.add_argument("--cwd", default=None, help="Working directory for launched process")
    p_launch.add_argument("--wait-window", default=None, help="Wait until a window matching this string appears")
    p_launch.add_argument("--timeout", type=float, default=15.0)
    _add_post_shot_args(p_launch)
    p_launch.add_argument("cmd", nargs=argparse.REMAINDER, help="Command to run (prefix with -- if it has flags)")

    # wait-change
    p_wait = sub.add_parser("wait-change", parents=[common], help="Wait until screen changes and settles")
    p_wait.add_argument("--timeout", type=float, default=10.0)
    p_wait.add_argument("--threshold", type=float, default=0.3, help="Changed pixel percentage threshold")
    p_wait.add_argument("--interval-ms", type=int, default=250)
    p_wait.add_argument("--settle-ms", type=int, default=500)
    p_wait.add_argument("--region", default=None, help="Watch region 'x,y,w,h'")
    p_wait.add_argument("--window", default=None, help="Watch a specific window")
    _add_post_shot_args(p_wait)

    # ui-tree
    p_tree = sub.add_parser("ui-tree", parents=[common], help="Inspect accessible UI widgets via Windows UI Automation")
    p_tree.add_argument("--window", default=None, help="Inspect only this window (fastest)")
    p_tree.add_argument("--app", default=None, help="Filter by application/process/window title substring")
    p_tree.add_argument("--search", default=None, help="Filter by widget name or AutomationId substring")
    p_tree.add_argument("--role", default=None, help="Filter by UIA control type role substring (e.g. button, edit)")
    p_tree.add_argument("--clickable", action="store_true", help="Only include interactive/clickable widget roles")
    p_tree.add_argument("--include-offscreen", action="store_true", help="Include offscreen UIA elements")
    p_tree.add_argument("--max-depth", type=int, default=8)
    p_tree.add_argument("--limit", type=int, default=80)

    # skill
    p_skill = sub.add_parser("skill", parents=[common], help="Locate, print, or install the bundled SKILL.md")
    p_skill.add_argument("--print", dest="print_skill", action="store_true", help="Print bundled SKILL.md to stdout")
    p_skill.add_argument(
        "--install",
        nargs="?",
        const="__DEFAULT__",
        default=None,
        metavar="DIR",
        help="Install SKILL.md into an agent skills directory (default: ~/.agents/skills)",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "skill":
            if args.print_skill:
                sys.stdout.write(read_bundled_skill())
                return 0
            if args.install is not None:
                dest = None if args.install == "__DEFAULT__" else args.install
                result = install_skill(dest)
            else:
                result = {
                    "ok": True,
                    "skill_name": SKILL_NAME,
                    "path": str(get_bundled_skill_path().resolve()),
                }
            indent = 2 if args.pretty else None
            print(json.dumps(result, ensure_ascii=False, indent=indent))
            return 0

        result: dict[str, Any]
        if args.command == "status":
            result = get_display_status(monitor=args.monitor, check_gpu=args.gpu)

        elif args.command == "screenshot":
            reg = parse_region(args.region) if args.region else None
            result = capture_screenshot(
                output=args.output,
                monitor=args.monitor,
                region=reg,
                window=args.window,
                grid=args.grid,
                scale=args.scale,
            )

        elif args.command == "click":
            n_clicks = 3 if args.triple else (2 if args.double else 1)
            result = click(
                x=args.x,
                y=args.y,
                button=args.button,
                clicks=n_clicks,
                window=args.window,
                auto_focus=not args.no_auto_focus,
                delay_ms=args.delay_ms,
            )
            _maybe_post_screenshot(args, result)

        elif args.command == "move":
            result = move_mouse(args.x, args.y)

        elif args.command == "drag":
            result = drag(
                x1=args.x1,
                y1=args.y1,
                x2=args.x2,
                y2=args.y2,
                button=args.button,
                steps=args.steps,
                duration_ms=args.duration_ms,
                window=args.window,
                auto_focus=not args.no_auto_focus,
            )
            _maybe_post_screenshot(args, result)

        elif args.command == "scroll":
            result = scroll(
                x=args.x,
                y=args.y,
                direction=args.direction,
                amount=args.amount,
                window=args.window,
                auto_focus=not args.no_auto_focus,
            )
            _maybe_post_screenshot(args, result)

        elif args.command == "type":
            result = type_text(
                text=args.text,
                method=args.method,
                window=args.window,
                clear=args.clear,
                enter=args.enter,
                paste_key=args.paste_key,
                delay_ms=args.delay_ms,
                restore_clipboard=args.restore_clipboard,
            )
            _maybe_post_screenshot(args, result)

        elif args.command == "press":
            result = press_keys(
                keys=args.keys,
                window=args.window,
                repeat=args.repeat,
                delay_ms=args.delay_ms,
            )
            _maybe_post_screenshot(args, result)

        elif args.command == "clipboard":
            if args.clip_action == "get":
                result = {"ok": True, "text": clipboard_get()}
            else:
                result = clipboard_set(args.text)

        elif args.command == "windows":
            wins = list_windows(include_all=args.all)
            result = {"ok": True, "count": len(wins), "windows": wins}

        elif args.command == "focus":
            win = focus_window(args.target)
            result = {"ok": True, "window": win}
            _maybe_post_screenshot(args, result)

        elif args.command == "window-move":
            win = move_resize_window(
                target=args.target,
                x=args.x,
                y=args.y,
                width=args.width,
                height=args.height,
                maximize=args.maximize,
                minimize=args.minimize,
                restore=args.restore,
            )
            result = {"ok": True, "window": win}
            _maybe_post_screenshot(args, result)

        elif args.command == "window-close":
            result = close_window(args.target, force=args.force)

        elif args.command == "launch":
            cmd = list(args.cmd)
            if cmd and cmd[0] == "--":
                cmd = cmd[1:]
            result = launch_app(
                command=cmd,
                cwd=args.cwd,
                wait_window=args.wait_window,
                timeout=args.timeout,
            )
            _maybe_post_screenshot(args, result)

        elif args.command == "wait-change":
            reg = parse_region(args.region) if args.region else None
            result = wait_for_change(
                monitor=args.monitor,
                timeout=args.timeout,
                threshold_pct=args.threshold,
                interval_ms=args.interval_ms,
                settle_ms=args.settle_ms,
                region=reg,
                window=args.window,
            )
            _maybe_post_screenshot(args, result)

        elif args.command == "ui-tree":
            result = inspect_ui_tree(
                window=args.window,
                app_filter=args.app,
                search=args.search,
                role_filter=args.role,
                clickable_only=args.clickable,
                include_offscreen=args.include_offscreen,
                max_depth=args.max_depth,
                limit=args.limit,
            )

        else:
            parser.error(f"Unknown command: {args.command}")
            return 2

        indent = 2 if args.pretty else None
        print(json.dumps(result, ensure_ascii=False, indent=indent))
        return 0 if result.get("ok", True) else 1

    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
