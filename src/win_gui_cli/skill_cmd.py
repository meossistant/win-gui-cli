"""Helpers for locating, reading, and installing the bundled win-gui SKILL.md."""

from __future__ import annotations

import shutil
from importlib import resources
from pathlib import Path
from typing import Any


SKILL_NAME = "win-gui"


def get_bundled_skill_path() -> Path:
    """Return filesystem path to the SKILL.md bundled inside the win_gui_cli package."""
    pkg_file = resources.files("win_gui_cli").joinpath("data", "SKILL.md")
    path = Path(str(pkg_file))
    if not path.exists():
        raise FileNotFoundError(f"Bundled SKILL.md not found at {path}")
    return path


def read_bundled_skill() -> str:
    """Read and return the bundled SKILL.md Markdown contents."""
    return get_bundled_skill_path().read_text(encoding="utf-8")


def install_skill(dest_dir: str | Path | None = None) -> dict[str, Any]:
    """Copy the bundled SKILL.md into a target agent skills directory."""
    src = get_bundled_skill_path()
    base = Path(dest_dir).expanduser() if dest_dir else Path.home() / ".agents" / "skills"
    target_dir = base if base.name == SKILL_NAME else base / SKILL_NAME
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / "SKILL.md"
    shutil.copyfile(src, target_file)
    return {
        "ok": True,
        "skill_name": SKILL_NAME,
        "installed_path": str(target_file.resolve()),
    }
