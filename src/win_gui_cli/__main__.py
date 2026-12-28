"""Allow running via `python -m win_gui_cli` (helpful when Scripts/ is not on PATH)."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
