---
name: win-gui
description: "Control and automate the Windows 10/11 desktop without Administrator privileges using the `win-gui` CLI. Use whenever launching Windows GUI apps, taking screenshots with global coordinate grids, clicking, dragging, scrolling, typing Unicode text, pressing hotkeys, managing windows, waiting for screen changes, or inspecting Windows UI Automation (UIA) widget trees."
---

# Windows GUI Control (`win-gui`)

Use the `win-gui` CLI (from the `win-gui-cli` Python package) to observe and automate the interactive Windows desktop purely in user space — **zero Administrator privileges required**.

All commands return structured JSON to stdout. Pass `--pretty` for indented output or `--monitor N` (`0` = full virtual desktop across all monitors, `1` = primary monitor, `2..N` = secondary monitors). Coordinates are always physical virtual-screen pixels (Per-Monitor DPI Aware v2).

---

## Standard Observe -> Act -> Verify Loop

1. **Inspect open windows and capture a coordinate-grid screenshot:**
   ```powershell
   win-gui windows --pretty
   win-gui screenshot --grid 200 -o "$env:TEMP\win-gui\screen.png"
   ```
   Open the PNG image to read exact global `(x, y)` coordinates from the grid overlay.
   - Need finer precision on a small button or dialog? Crop that region with a finer grid (labels stay in **global screen coordinates**, ready to pass directly to `click`):
     ```powershell
     win-gui screenshot --region 800,300,600,400 --grid 100 -o "$env:TEMP\win-gui\crop.png"
     ```
   - Or crop directly to a specific window:
     ```powershell
     win-gui screenshot --window Notepad --grid 100 -o "$env:TEMP\win-gui\app.png"
     ```

2. **Prefer UI Automation (`ui-tree`) when targeting standard Windows / Electron / Edge / Chrome controls:**
   ```powershell
   win-gui ui-tree --window Notepad --clickable --pretty
   ```
   Each matching node returns `bbox` (`[x, y, w, h]`) and `center` (`[cx, cy]`) ready to pass to `win-gui click`.

3. **Perform an action and capture a post-action verification screenshot in one call:**
   ```powershell
   win-gui click 960 540 --after-ms 500 --screenshot "$env:TEMP\win-gui\after.png"
   ```
   `click` automatically brings the topmost window under `(x, y)` to the foreground (handling Windows foreground lock) before clicking.

4. **Wait for slow UI transitions instead of fixed sleeps:**
   ```powershell
   win-gui wait-change --timeout 10 --settle-ms 600 --screenshot "$env:TEMP\win-gui\loaded.png"
   ```

---

## Command Reference

### Display & Health
- `win-gui status [--monitor 0] [--gpu] [--pretty]`
  - Returns monitor list, DPI scale factors, virtual screen bounds, cursor `(x, y)`, elevation status (`elevated: false` for standard user), and optional GPU info via PowerShell CIM.

### Screenshots & Screen Diff
- `win-gui screenshot [-o PATH] [--monitor N] [--region X,Y,W,H] [--window TARGET] [--grid [STEP]] [--scale FLOAT]`
- `win-gui wait-change [--timeout 10] [--threshold 0.3] [--interval-ms 250] [--settle-ms 500] [--monitor N] [--region X,Y,W,H] [--window TARGET] [--screenshot [PATH]]`

### Mouse Actions
- `win-gui click X Y [--button left|middle|right] [--double|--triple] [--window TARGET] [--no-auto-focus] [--delay-ms 40] [--after-ms 350] [--screenshot [PATH]] [--grid [STEP]]`
- `win-gui move X Y`
- `win-gui drag X1 Y1 X2 Y2 [--button left] [--steps 12] [--duration-ms 300] [--window TARGET] [--screenshot [PATH]]`
- `win-gui scroll X Y -d up|down|left|right [-n 3] [--window TARGET] [--screenshot [PATH]]`
- **Multi-monitor negative coordinates:** Prefix coordinates with `--` if `X` or `Y` is negative (e.g., `win-gui click -- -500 300`).

### Keyboard, Unicode Typing & Clipboard
- `win-gui type "Hello — tiếng Việt 日本語" [--method paste|keys] [--paste-key ctrl+v] [--window TARGET] [--clear] [--enter] [--delay-ms 12] [--restore-clipboard] [--screenshot [PATH]]`
  - Default `--method paste` writes UTF-16 text to the Win32 clipboard (`CF_UNICODETEXT`) and pastes via `Ctrl+V` (fastest for multiline and rich Unicode text). Pass `--restore-clipboard` to preserve prior clipboard contents.
  - `--method keys` (or `--method unicode`) sends native Win32 `SendInput` `KEYEVENTF_UNICODE` events (supports full Unicode without touching the clipboard).
  - For Windows Terminal / PowerShell consoles, use `--method keys` or `--paste-key ctrl+shift+v`.
- `win-gui press KEYS [--window TARGET] [--repeat 1] [--delay-ms 50] [--screenshot [PATH]]`
  - Supported aliases: `enter`, `esc`, `tab`, `space`, `backspace`, `del`, `ins`, `home`, `end`, `pgup`, `pgdn`, `up/down/left/right`, `ctrl`, `alt`, `shift`, `win`/`super`, `apps`, `printscreen`, `f1..f24`, `a..z`, `0..9`.
  - Comma-separated sequences supported: `win-gui press "ctrl+l,ctrl+c"` or `win-gui press "ctrl+a,backspace"`.
- `win-gui clipboard get` / `win-gui clipboard set "text"`

### Window Management & App Launching
- `win-gui windows [--all]` — List visible top-level windows ordered topmost-first (`id`, `hex_id`, `title`, `class_name`, `process_name`, `pid`, `x`, `y`, `width`, `height`, `active`, `minimized`, `maximized`, `z_order`).
- `win-gui focus TARGET [--screenshot [PATH]]` — Restore if minimized and bring window to foreground by decimal/hex HWND or case-insensitive title, process name, or class substring.
- `win-gui window-move TARGET [--x X] [--y Y] [--width W] [--height H] [--maximize|--minimize|--restore] [--screenshot [PATH]]`
- `win-gui window-close TARGET [--force]` — Sends `WM_CLOSE` by default; `--force` terminates the owning user process.
- `win-gui launch [--cwd DIR] [--wait-window PATTERN] [--timeout 15] [--screenshot [PATH]] -- <command...>` — Launches a Windows GUI app detached so it stays running after the CLI exits.

### Windows UI Automation Tree Inspection
- `win-gui ui-tree [--window TARGET] [--app NAME] [--search TEXT] [--role ROLE] [--clickable] [--include-offscreen] [--max-depth 8] [--limit 80]`
  - Always pass `--window TARGET` when you already know the target window — it queries only that window's UIA subtree and returns in milliseconds.
  - Returns matching widgets with `role`, `name`, `automation_id`, `bbox`, `center`, and `enabled`.

### Bundled Skill Management
- `win-gui skill` — Print JSON with path to the bundled `SKILL.md`.
- `win-gui skill --print` — Output raw `SKILL.md` Markdown.
- `win-gui skill --install [DIR]` — Install `SKILL.md` into an agent skills directory (defaults to `~/.agents/skills/win-gui/SKILL.md`).

---

## Operational Notes & Constraints (No-Admin Windows)

- **Windows UIPI (User Interface Privilege Isolation):** Without Administrator rights (`elevated: false`), Windows blocks `SendInput`, `MoveWindow`, and `WM_CLOSE` against windows running "As Administrator" or UAC prompts. If an action fails on an elevated window, ask the user to interact with that prompt directly.
- **Interactive Desktop Requirement:** Automation runs on the active unlocked Windows desktop session (sharing the mouse and keyboard). Actions cannot capture or click while the workstation is locked or an RDP session is disconnected/minimized.
- **Never bypass human verification / CAPTCHAs / 2FA:** If a GUI flow presents a CAPTCHA, MFA prompt, or unfamiliar account consent screen, take a cropped screenshot and ask the user to complete that step.
