**English** | [Русский](README.ru.md)

# AFKAccept

A lightweight console utility for automatic match acceptance in online games (**Windows**, **Linux X11**, and **macOS**).

No third-party Python packages are required on **Windows** — pure Python standard library + native Win32 API.

## Supported Games

- **Counter-Strike 2** (`cs2`)
- **Dota 2** (`dota2`)

> More popular games will be added over time.

## Features

- Simple interactive game menu (the list keeps growing).
- **External & non-intrusive**: never reads game memory, never injects DLLs, and never modifies game files — only screen capture and regular mouse clicks.
- Works across resolutions and aspect ratios (**16:9**, **16:10**, **21:9**, **4:3 stretched**) and Windows DPI scaling (125%, 150%, 200%).
- **28 supported interface languages** (English, Russian, Simplified & Traditional Chinese, Korean, Japanese, German, French, Spanish incl. LatAm, Portuguese incl. Brazilian, Ukrainian, Polish, Turkish, Italian, Czech, Swedish, Finnish, Danish, Norwegian, Dutch, Greek, Hungarian, Romanian, Bulgarian, Thai, Vietnamese, Indonesian, Malay).
- Multi-layer false-positive protection:
  - scans only the selected game window;
  - validates button shape, edges, corners, background contrast, and horizontal centering;
  - rejects rows of sibling green buttons (e.g., store/armory cards and waiting-for-players icon rows);
  - verifies button text via **Windows OCR** (built into Windows 10/11) or **Tesseract OCR** (optional on Linux/macOS);
  - confirms the button across consecutive frames before clicking and verifies it disappears afterward.
- **Background mode** (Windows `HSHELL_FLASH` / Linux X11 urgency hint): while watching YouTube or browsing, AFKAccept detects the game flashing, briefly focuses the game to check via OCR whether it is actually a match popup (ignoring chat/party invites), accepts, and switches right back to your previous window.
- Built-in settings menu (saved to `config.json`), including **sound/log-only mode (no click)** and **close program after a match is found**.
- Hotkeys: **`F8`** — global pause/resume (Windows), **`Q`** (`Й`) — stop (inside the console window).

## Safety Notice & SmartScreen / Antivirus Warnings

AFKAccept is purely an external screen-based clicker: it **does not touch game memory, processes, or files**. Still, any automation in online games is used at your own risk.

**Why might Windows show a SmartScreen / antivirus warning when launching `.exe`?**
- Prebuilt releases are **not signed with a paid Code Signing certificate** and start with no download reputation, so Windows SmartScreen may warn about an unknown publisher.
- Single-file **PyInstaller** binaries (`--onefile`) unpack into `%TEMP%` and call standard screen-capture / mouse-input APIs (`BitBlt`, `SendInput`, `GetAsyncKeyState`), which heuristics sometimes flag as a false positive.
- For fewer false positives, prefer the **portable `--onedir` `.zip`** archive (no self-extraction into `%TEMP%`).
- **All source code is completely open in this repository** — you can audit every file yourself, verify release hashes via `SHA256SUMS.txt` or VirusTotal, or simply run `python main.py` directly from source (zero third-party dependencies on Windows).

## Requirements

- **Python 3.10+**

### Windows 10 / 11
- **No extra installs required** (Win32 capture, input, taskbar flash hook, and Windows OCR are all built in).

### Linux (X11)
- `xdotool` (window lookup & clicking) and `xprop` (minimized state & urgency hints).
- `mss` (`pip install mss`) or `import` (ImageMagick) or `scrot` + `pillow` for screen capture.
- Optional: `tesseract-ocr` (+ language packs) for OCR text verification.
- *Note:* Wayland restricts global screen capture and synthetic clicks by design; use an **X11** session for reliable operation.

### macOS
- `cliclick` (`brew install cliclick`) for mouse clicks (`screencapture` and `afplay` are built in).
- Optional: `tesseract` (`brew install tesseract tesseract-lang`) for OCR text verification.
- Grant **Screen Recording** and **Accessibility** permissions to Terminal/Python in *System Settings → Privacy & Security*.

## Download (Ready-to-Use)

Download the latest prebuilt binary (**Windows `.exe` / portable `.zip`**, **Linux `tar.gz`**, **macOS `tar.gz`**) from [GitHub Releases](https://github.com/F1arLesss/AFKAccept/releases/latest) — no Python installation required.

## Quick Start (From Source)

```bash
git clone https://github.com/F1arLesss/AFKAccept.git
cd AFKAccept
python3 main.py   # or `python main.py` on Windows
```

Main menu:

```text
[1] Counter-Strike 2
[2] Dota 2
[3] Settings
[0] Exit
```

## CLI Flags

```bash
python main.py --game cs2              # start monitoring CS2 directly
python main.py --game dota2            # start monitoring Dota 2 directly
python main.py --game both             # monitor all registered game windows
python main.py --game dota2 --dry-run  # detect without clicking
python main.py --diagnose              # inspect game windows and OCR status
python main.py --config my.json        # custom config file path
python main.py --no-color              # disable ANSI colors
```

## Configuration (`config.json`)

Toggle common options right inside **`[3] Settings`**. For advanced tuning, copy [config.example.json](config.example.json) (includes inline `//` English comments for every key) to `config.json`.

| Key | Default | Description |
| --- | --- | --- |
| `scan_interval_sec` | `0.35` | Seconds between screen scans |
| `confirm_frames` | `2` | Consecutive frames required before acting |
| `accept_cooldown_sec` | `6.0` | Cooldown after accepting or notifying (sec) |
| `click_hold_sec` | `0.06` | Mouse button hold duration during a click |
| `pre_click_delay_sec` | `0.05` | Delay after moving the cursor before clicking |
| `restore_cursor` | `true` | Return cursor to its previous position after clicking |
| `sound_alert` | `true` | Play a short sound when a match is found/accepted |
| `click_on_match` | `true` | Auto-click Accept (`false` = notify only via sound/log) |
| `stop_after_accept` | `false` | Close the program after the first match is found/accepted |
| `auto_focus_on_flash` | `true` | Focus minimized/unfocused game on flash signal, verify, accept, and return |
| `verify_disappear_sec` | `1.6` | Wait time after clicking to verify the popup disappeared |
| `max_clicks_per_popup` | `3` | Maximum retry clicks on the same popup |
| `verify_button_text` | `true` | Verify button text via OCR |
| `accept_keywords` | *(28 languages)* | Allowed localized Accept labels for OCR matching |
| `profile_overrides` | `{}` | Optional per-game color/geometry overrides |

## FAQ

**Does it work while minimized or watching YouTube?**
Yes on Windows (and X11 with urgency hints) when `auto_focus_on_flash` is enabled. The taskbar does not need to be visible. If the game flashed because of chat or a party invite, OCR rejects it and immediately switches back to your previous window. If `click_on_match` is disabled, the game stays open so you can click Accept yourself. **Borderless Windowed** mode is recommended.

**Do I need to install extra language packs for Chinese, Japanese, Korean, or Thai?**
Yes — on Windows, install the corresponding language pack in *Settings → Time & Language → Language & region* (on Linux/macOS, install the matching Tesseract language data). Latin-alphabet languages generally work out of the box with English OCR.

**Can I build a standalone executable?**
```bash
pip install pyinstaller
pyinstaller --onefile --name AFKAccept main.py
```
The built binary will be written to `dist/`.

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## Project Structure

```text
main.py                 # Entry point and CLI arguments
afkaccept/
  config.py             # Game profiles and JSON/JSONC config loader/saver
  detector.py           # RGB/HSV button detector with geometry validation
  ocr.py                # Cross-platform OCR (Windows OCR / Tesseract)
  platform_api.py       # Unified OS adapter (Windows / Linux / macOS)
  winapi.py             # Pure-ctypes Win32 backend + HSHELL_FLASH monitor
  posix_api.py          # Linux X11 & macOS backend
  runner.py             # Monitoring loop, auto-focus peek, and hotkeys
  ui.py                 # Console menus, settings editor, and diagnostics
tests/
  test_detector.py      # Unit tests for detector, OCR, config, BMP, and CLI
config.example.json     # Commented example configuration
LICENSE                 # MIT License
```

## License

Licensed under the [MIT License](LICENSE).
