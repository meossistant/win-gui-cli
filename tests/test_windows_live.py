"""Live Windows integration tests for win-gui CLI (automatically skipped on non-Windows)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image


def run_cli(*args: str) -> dict:
    cmd = [sys.executable, "-m", "win_gui_cli", *args]
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=30)
    if res.returncode != 0:
        raise AssertionError(
            f"win-gui {args} failed (rc={res.returncode}): stderr={res.stderr} stdout={res.stdout}"
        )
    return json.loads(res.stdout)


@unittest.skipUnless(sys.platform == "win32", "Live Windows integration tests only run on Windows")
class TestWindowsLiveCLI(unittest.TestCase):
    def test_status(self) -> None:
        data = run_cli("status", "--gpu")
        self.assertTrue(data["ok"])
        self.assertEqual(data["platform"], "windows")
        self.assertGreater(data["width"], 0)
        self.assertGreater(data["height"], 0)
        self.assertIsInstance(data["monitors"], list)
        self.assertGreaterEqual(len(data["monitors"]), 1)
        self.assertIn("gpu", data)

    def test_windows_list(self) -> None:
        data = run_cli("windows", "--all")
        self.assertTrue(data["ok"])
        self.assertIsInstance(data["windows"], list)

    def test_screenshot_full_grid_and_region(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            full = Path(td) / "full_grid.png"
            data = run_cli("screenshot", "--grid", "200", "-o", str(full))
            self.assertTrue(data["ok"])
            self.assertTrue(full.exists())
            with Image.open(full) as im:
                self.assertEqual(list(im.size), data["image_size"])
                self.assertGreater(im.width, 0)
                self.assertGreater(im.height, 0)

            crop = Path(td) / "crop_grid.png"
            w = min(400, data["image_size"][0])
            h = min(300, data["image_size"][1])
            ox, oy = data["origin"]
            cdata = run_cli("screenshot", "--region", f"{ox},{oy},{w},{h}", "--grid", "100", "-o", str(crop))
            self.assertTrue(cdata["ok"])
            self.assertEqual(cdata["image_size"], [w, h])
            self.assertEqual(cdata["origin"], [ox, oy])

    def test_move_mouse(self) -> None:
        data = run_cli("move", "120", "140")
        self.assertTrue(data["ok"])
        st = run_cli("status")
        self.assertEqual(st["cursor"].get("x"), 120)
        self.assertEqual(st["cursor"].get("y"), 140)

    def test_clipboard_unicode_roundtrip(self) -> None:
        sample = "Hello win-gui-cli — tiếng Việt 日本語!"
        sdata = run_cli("clipboard", "set", sample)
        self.assertTrue(sdata["ok"])
        gdata = run_cli("clipboard", "get")
        self.assertTrue(gdata["ok"])
        self.assertEqual(gdata["text"], sample)

    def test_ui_tree(self) -> None:
        data = run_cli("ui-tree", "--max-depth", "3", "--limit", "15")
        self.assertTrue(data["ok"])
        self.assertIsInstance(data["nodes"], list)


if __name__ == "__main__":
    unittest.main(verbosity=2)
