# win-gui-cli

Zero-admin Windows 10/11 desktop automation CLI and bundled Agent Skill (`SKILL.md`).

Designed for AI agents and scripts that need deterministic, structured-JSON control over Windows GUI applications without requiring Administrator privileges, C++ build tools, or external binaries.

## Key Features

- **Zero Admin Required**: Pure user-space Win32 APIs (`ctypes` + `mss` + `comtypes` UI Automation). Installable with `pip install --user` or `uv tool install`.
- **Per-Monitor DPI Aware (v2)**: Consistent physical virtual-screen coordinates across single-monitor and multi-monitor (including negative-coordinate) setups.
- **Coordinate-Grid Screenshots**: Capture full virtual desktop, specific monitor, region, or window PNGs with global coordinate grid overlays (`--grid`) and pixel-diff settlement waiting (`wait-change`).
- **Full Unicode Input**: Clipboard paste (`CF_UNICODETEXT`) or direct Win32 `SendInput` (`KEYEVENTF_UNICODE`) supporting Vietnamese, CJK, and emoji without dropping characters.
- **Window Management**: List topmost-ordered visible windows (filtering cloaked UWP background windows and invisible DWM shadow margins), focus (with foreground-lock handling), move/resize/maximize/minimize/restore, close, and detached launch.
- **Windows UI Automation (`ui-tree`)**: Inspect clickable controls with `role`, `name`, `automation_id`, `bbox`, and `center` coordinates directly from Windows' built-in `UIAutomationCore.dll`.
- **Bundled Agent Skill (`SKILL.md`)**: Ready for Antigravity, Claude Code, Codex, Cursor, and other `SKILL.md`-compatible agents, both in `skills/win-gui/SKILL.md` and packaged inside the Python wheel (`win-gui skill --install`).

## Installation (No Admin Required)

Using `uv` (recommended on restricted Windows machines):

```powershell
uv tool install git+https://github.com/meossistant/win-gui-cli.git
```

Or using `pip` (user-space):

```powershell
python -m pip install --user git+https://github.com/meossistant/win-gui-cli.git
```

### Installing the Bundled `SKILL.md`

After installing the package, install the bundled skill into your agent's skills folder:

```powershell
# Default: ~/.agents/skills/win-gui/SKILL.md
win-gui skill --install

# Or specify a custom directory (e.g. Claude Code / project skills)
win-gui skill --install "$HOME\.claude\skills"

# Or inspect / print the bundled SKILL.md directly
win-gui skill --print
```

You can also point plugin/skill loaders directly at this repository (`plugin.json` and `skills/win-gui/SKILL.md`).

## Quick Examples

```powershell
# Display, multi-monitor DPI, cursor, elevation status, and GPU adapters
win-gui status --gpu --pretty

# List visible top-level windows (topmost first)
win-gui windows --pretty

# Capture screenshot with 200px global coordinate grid
win-gui screenshot --grid 200 -o "$env:TEMP\win-gui\screen.png"

# Crop a specific window with 100px global coordinate grid
win-gui screenshot --window Notepad --grid 100 -o "$env:TEMP\win-gui\notepad.png"

# Inspect clickable UI Automation controls inside a window
win-gui ui-tree --window Notepad --clickable --pretty

# Click at (x, y) and immediately capture a post-action screenshot
win-gui click 640 420 --after-ms 400 --screenshot "$env:TEMP\win-gui\after.png"

# Launch Notepad detached, type Unicode text, press Enter, and close
win-gui launch --wait-window Notepad -- notepad.exe
win-gui type "Hello Windows — tiếng Việt!" --window Notepad --enter
win-gui press "ctrl+a,backspace" --window Notepad
win-gui window-close Notepad --force

# Wait until screen updates and settles
win-gui wait-change --timeout 10 --settle-ms 500 --screenshot "$env:TEMP\win-gui\ready.png"
```

## Constraints Without Administrator Access

- **UIPI (User Interface Privilege Isolation)**: Non-admin processes cannot send mouse/keyboard input to, move, or close elevated ("Run as Administrator") windows or UAC prompts.
- **Interactive Desktop**: Automation runs on the active unlocked Windows desktop session (not a locked screen or disconnected RDP session).

## Development & Testing

```bash
pip install -e ".[dev]"
pytest -v
```

- `tests/test_unit.py` runs cross-platform (Linux/macOS/Windows) covering coordinate math, Win32 `INPUT` struct layout, key chord parsing, window matching, UIA filter predicates, grid rendering, screen diff, CLI parsing, and `SKILL.md` sync.
- `tests/test_windows_live.py` runs live Windows integration tests (`status`, `windows`, `screenshot`, `move`, `clipboard`, `ui-tree`, `launch`/`type`/`close`) on Windows hosts and in GitHub Actions `windows-latest`.

## License

Apache-2.0
