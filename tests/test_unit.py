"""Cross-platform unit tests for win-gui-cli (runs on Linux, macOS, and Windows)."""

from __future__ import annotations

import ctypes
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
from PIL import Image

from win_gui_cli import _win32 as w32
from win_gui_cli.a11y import control_type_name, node_matches_filters
from win_gui_cli.cli import build_parser, main
from win_gui_cli.input_ctl import parse_key_chords, resolve_vk
from win_gui_cli.screen import clamp_box_to_bounds, diff_percent, draw_coordinate_grid, parse_region
from win_gui_cli.skill_cmd import get_bundled_skill_path, install_skill, read_bundled_skill
from win_gui_cli.windows import find_window_at_point, match_window_in_list


class TestWin32StructsAndMath(unittest.TestCase):
    def test_input_struct_size_matches_win32_abi(self) -> None:
        expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
        self.assertEqual(ctypes.sizeof(w32.INPUT), expected)

    def test_normalize_virtual_screen_coords_single_monitor(self) -> None:
        self.assertEqual(w32.normalize_virtual_screen_coords(0, 0, 0, 0, 1920, 1080), (0, 0))
        self.assertEqual(w32.normalize_virtual_screen_coords(1919, 1079, 0, 0, 1920, 1080), (65535, 65535))
        nx, ny = w32.normalize_virtual_screen_coords(960, 540, 0, 0, 1920, 1080)
        self.assertAlmostEqual(nx, 32785, delta=30)
        self.assertAlmostEqual(ny, 32798, delta=40)

    def test_normalize_virtual_screen_coords_negative_left_monitor(self) -> None:
        # Dual 1920x1080 monitors: left monitor [-1920, 0), primary [0, 1920)
        self.assertEqual(w32.normalize_virtual_screen_coords(-1920, 0, -1920, 0, 3840, 1080), (0, 0))
        self.assertEqual(w32.normalize_virtual_screen_coords(1919, 1079, -1920, 0, 3840, 1080), (65535, 65535))
        # Out-of-bounds clamping
        self.assertEqual(w32.normalize_virtual_screen_coords(-5000, -100, -1920, 0, 3840, 1080), (0, 0))
        self.assertEqual(w32.normalize_virtual_screen_coords(9999, 9999, -1920, 0, 3840, 1080), (65535, 65535))


class TestScreenHelpers(unittest.TestCase):
    def test_parse_region_positive_and_negative(self) -> None:
        self.assertEqual(parse_region("100, 200, 800, 600"), (100, 200, 800, 600))
        self.assertEqual(parse_region("-1200,-50,640,480"), (-1200, -50, 640, 480))
        with self.assertRaises(ValueError):
            parse_region("0,0,0,100")
        with self.assertRaises(ValueError):
            parse_region("10,20,30")

    def test_clamp_box_to_bounds(self) -> None:
        bounds = {"x": -1920, "y": 0, "width": 3840, "height": 1080}
        self.assertEqual(clamp_box_to_bounds(-2000, -50, 500, 500, bounds), (-1920, 0, 420, 450))
        with self.assertRaises(ValueError):
            clamp_box_to_bounds(5000, 0, 100, 100, bounds)

    def test_draw_coordinate_grid_positive_and_negative_origin(self) -> None:
        img = Image.new("RGB", (600, 400), (30, 30, 30))
        out_pos = draw_coordinate_grid(img, origin_x=200, origin_y=100, step=100)
        self.assertEqual(out_pos.size, (600, 400))
        self.assertEqual(out_pos.mode, "RGB")

        out_neg = draw_coordinate_grid(img, origin_x=-550, origin_y=-150, step=100)
        self.assertEqual(out_neg.size, (600, 400))
        # Ensure grid actually drew pixels over the uniform background
        self.assertGreater(diff_percent(np.asarray(img, dtype=np.int16), np.asarray(out_neg, dtype=np.int16)), 0.1)

    def test_diff_percent(self) -> None:
        a = np.zeros((100, 100, 3), dtype=np.int16)
        b = a.copy()
        self.assertEqual(diff_percent(a, b), 0.0)
        b[:10, :10, 0] = 255  # 100 pixels out of 10000 = 1.0%
        self.assertAlmostEqual(diff_percent(a, b), 1.0, places=4)
        c = np.zeros((50, 50, 3), dtype=np.int16)
        self.assertEqual(diff_percent(a, c), 100.0)


class TestKeyboardParsing(unittest.TestCase):
    def test_resolve_vk_and_extended_flags(self) -> None:
        self.assertEqual(resolve_vk("enter"), (0x0D, False))
        self.assertEqual(resolve_vk("Return"), (0x0D, False))
        self.assertEqual(resolve_vk("ctrl"), (0x11, False))
        self.assertEqual(resolve_vk("left"), (0x25, True))
        self.assertEqual(resolve_vk("del"), (0x2E, True))
        self.assertEqual(resolve_vk("win"), (0x5B, True))
        self.assertEqual(resolve_vk("F12"), (0x7B, False))
        self.assertEqual(resolve_vk("v"), (ord("V"), False))
        with self.assertRaises(ValueError):
            resolve_vk("not_a_real_key_xyz")

    def test_parse_key_chords(self) -> None:
        parsed = parse_key_chords("ctrl+shift+v, enter")
        self.assertEqual(len(parsed), 2)
        self.assertEqual([vk for _, vk, _ in parsed[0]], [0x11, 0x10, ord("V")])
        self.assertEqual([vk for _, vk, _ in parsed[1]], [0x0D])
        with self.assertRaises(ValueError):
            parse_key_chords("   ,  ")


class TestWindowMatching(unittest.TestCase):
    def setUp(self) -> None:
        self.windows = [
            {
                "id": 1001,
                "hex_id": hex(1001),
                "title": "Document.txt - Notepad",
                "class_name": "Notepad",
                "process_name": "notepad.exe",
                "pid": 111,
                "x": 100,
                "y": 100,
                "width": 800,
                "height": 600,
                "minimized": False,
                "active": True,
                "z_order": 0,
            },
            {
                "id": 2002,
                "hex_id": hex(2002),
                "title": "Settings",
                "class_name": "ApplicationFrameWindow",
                "process_name": "ApplicationFrameHost.exe",
                "pid": 222,
                "x": 50,
                "y": 50,
                "width": 1000,
                "height": 800,
                "minimized": True,
                "active": False,
                "z_order": 1,
            },
            {
                "id": 3003,
                "hex_id": hex(3003),
                "title": "Google Chrome",
                "class_name": "Chrome_WidgetWin_1",
                "process_name": "chrome.exe",
                "pid": 333,
                "x": 0,
                "y": 0,
                "width": 1920,
                "height": 1080,
                "minimized": False,
                "active": False,
                "z_order": 2,
            },
        ]

    def test_match_by_id_hex_title_process_class(self) -> None:
        self.assertEqual(match_window_in_list("1001", self.windows)["id"], 1001)
        self.assertEqual(match_window_in_list(hex(3003), self.windows)["id"], 3003)
        self.assertEqual(match_window_in_list("settings", self.windows)["id"], 2002)
        self.assertEqual(match_window_in_list("notepad", self.windows)["id"], 1001)
        self.assertEqual(match_window_in_list("chrome.exe", self.windows)["id"], 3003)
        self.assertEqual(match_window_in_list("Chrome_WidgetWin", self.windows)["id"], 3003)
        self.assertIsNone(match_window_in_list("nonexistent_app", self.windows))

    def test_find_window_at_point_respects_z_order_and_minimized(self) -> None:
        # Inside Notepad (topmost)
        self.assertEqual(find_window_at_point(200, 200, self.windows)["id"], 1001)
        # Outside Notepad, inside minimized Settings -> should skip Settings and hit Chrome
        self.assertEqual(find_window_at_point(60, 60, self.windows)["id"], 3003)
        # Outside all windows
        self.assertIsNone(find_window_at_point(3000, 3000, self.windows))


class TestA11yHelpers(unittest.TestCase):
    def test_control_type_and_filters(self) -> None:
        self.assertEqual(control_type_name(50000), "button")
        self.assertEqual(control_type_name(50004), "edit")
        self.assertEqual(control_type_name(99999), "control_99999")

        self.assertTrue(
            node_matches_filters("Save", "btnSave", "button", [10, 20, 80, 30], clickable_only=True, search="save")
        )
        # Search matches automation_id too
        self.assertTrue(
            node_matches_filters("", "btnSave", "button", [10, 20, 80, 30], clickable_only=True, search="btnsave")
        )
        # Non-clickable role filtered out when clickable_only=True
        self.assertFalse(
            node_matches_filters("Heading", "", "text", [10, 20, 80, 30], clickable_only=True)
        )


class TestBundledSkillAndCLI(unittest.TestCase):
    def test_bundled_skill_matches_repo_skill_file(self) -> None:
        repo_skill = Path(__file__).resolve().parent.parent / "skills" / "win-gui" / "SKILL.md"
        bundled_path = get_bundled_skill_path()
        self.assertTrue(bundled_path.exists())
        if repo_skill.exists():
            self.assertEqual(read_bundled_skill(), repo_skill.read_text(encoding="utf-8"))
        content = read_bundled_skill()
        self.assertIn("name: win-gui", content)
        self.assertIn("win-gui screenshot", content)

    def test_skill_install_and_cli_commands(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = install_skill(td)
            self.assertTrue(res["ok"])
            installed = Path(res["installed_path"])
            self.assertTrue(installed.exists())
            self.assertEqual(installed.name, "SKILL.md")
            self.assertEqual(installed.parent.name, "win-gui")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["skill", "--pretty"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["skill_name"], "win-gui")

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = main(["skill", "--print"])
            self.assertEqual(rc2, 0)
            self.assertIn("name: win-gui", buf2.getvalue())

    def test_cli_parser_accepts_core_commands(self) -> None:
        parser = build_parser()
        args = parser.parse_args(["click", "--button", "right", "--double", "--", "-500", "300"])
        self.assertEqual((args.x, args.y, args.button, args.double), (-500, 300, "right", True))

        largs = parser.parse_args(["launch", "--wait-window", "Notepad", "--", "notepad.exe", "test.txt"])
        self.assertEqual(largs.wait_window, "Notepad")
        self.assertEqual(largs.cmd, ["--", "notepad.exe", "test.txt"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
