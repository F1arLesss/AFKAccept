"""Linux (X11) and macOS backend using stdlib plus native OS utilities."""

from __future__ import annotations

import os
from pathlib import Path
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from typing import Iterable

from .winapi import CapturedRegion, WindowInfo

IS_MACOS = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

_XDOTOOL_LOC_RE = re.compile(r"X=(\d+).*?Y=(\d+)", re.DOTALL)
_XDOTOOL_GEOM_RE = re.compile(r"POSITION=(-?\d+),(-?\d+).*?GEOMETRY=(\d+)x(\d+)", re.DOTALL)


def _run_cmd(args: list[str], timeout: float = 3.0) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def parse_bmp_to_bgra(data: bytes) -> tuple[int, int, bytes] | None:
    """Parse an uncompressed 24-bit or 32-bit BMP into (width, height, top-down BGRA)."""
    if len(data) < 54 or data[:2] != b"BM":
        return None
    pixel_offset = struct.unpack_from("<I", data, 10)[0]
    dib_size = struct.unpack_from("<I", data, 14)[0]
    if dib_size < 40 or len(data) < 14 + dib_size:
        return None
    width, raw_height = struct.unpack_from("<ii", data, 18)
    bpp = struct.unpack_from("<H", data, 28)[0]
    compression = struct.unpack_from("<I", data, 30)[0]
    if width <= 0 or raw_height == 0 or bpp not in (24, 32) or compression not in (0, 3):
        return None

    top_down = raw_height < 0
    height = abs(raw_height)
    bytes_per_px = bpp // 8
    src_stride = (width * bytes_per_px + 3) & ~3
    if len(data) < pixel_offset + src_stride * height:
        return None

    out = bytearray(width * height * 4)
    for y in range(height):
        src_y = y if top_down else (height - 1 - y)
        src_row = pixel_offset + src_y * src_stride
        dst_row = y * width * 4
        if bytes_per_px == 4:
            row_bytes = data[src_row : src_row + width * 4]
            out[dst_row : dst_row + width * 4] = row_bytes
            for x in range(width):
                out[dst_row + x * 4 + 3] = 255
        else:
            for x in range(width):
                si = src_row + x * 3
                di = dst_row + x * 4
                out[di] = data[si]
                out[di + 1] = data[si + 1]
                out[di + 2] = data[si + 2]
                out[di + 3] = 255
    return width, height, bytes(out)


def _has_python_module(name: str) -> bool:
    try:
        __import__(name)
        return True
    except ImportError:
        return False


def get_runtime_warnings() -> list[str]:
    """Return helpful warnings about missing optional OS tools on Linux/macOS."""
    warnings: list[str] = []
    if IS_LINUX:
        if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
            warnings.append(
                "Обнаружен Wayland: глобальный захват экрана и клики могут блокироваться системой. "
                "Для стабильной работы рекомендуется сессия X11."
            )
        if not shutil.which("xdotool"):
            warnings.append("Не найден xdotool (нужен для поиска окон и кликов): sudo apt install xdotool")
        if not _has_python_module("mss") and not shutil.which("scrot") and not shutil.which("import"):
            warnings.append(
                "Для захвата экрана установите mss (pip install mss) или scrot (sudo apt install scrot)."
            )
    elif IS_MACOS:
        if not shutil.which("cliclick"):
            warnings.append("Не найден cliclick (нужен для кликов на macOS): brew install cliclick")
        warnings.append(
            "На macOS выдайте Terminal/Python разрешения Screen Recording и Accessibility "
            "в System Settings -> Privacy & Security."
        )
    return warnings


def _read_linux_proc_name(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/comm").read_text(encoding="utf-8", errors="ignore").strip().lower()
    except OSError:
        return ""


def _linux_find_windows(exe_names: Iterable[str]) -> list[WindowInfo]:
    if not shutil.which("xdotool"):
        return []
    targets = {name.lower() for name in exe_names}
    for name in list(targets):
        if name.endswith(".exe"):
            targets.add(name[:-4])

    fg_hwnd = get_foreground_window()
    proc = _run_cmd(["xdotool", "search", "--onlyvisible", "--name", "."])
    if proc is None or proc.returncode != 0:
        return []

    results: list[WindowInfo] = []
    for raw_id in proc.stdout.splitlines():
        raw_id = raw_id.strip()
        if not raw_id.isdigit():
            continue
        hwnd = int(raw_id)
        pid_proc = _run_cmd(["xdotool", "getwindowpid", str(hwnd)])
        pid = int(pid_proc.stdout.strip()) if pid_proc and pid_proc.returncode == 0 and pid_proc.stdout.strip().isdigit() else 0
        exe_name = _read_linux_proc_name(pid) if pid else ""
        if exe_name not in targets:
            continue

        title_proc = _run_cmd(["xdotool", "getwindowname", str(hwnd)])
        title = title_proc.stdout.strip() if title_proc and title_proc.returncode == 0 else ""

        geom_proc = _run_cmd(["xdotool", "getwindowgeometry", "--shell", str(hwnd)])
        if geom_proc is None or geom_proc.returncode != 0:
            continue
        match = _XDOTOOL_GEOM_RE.search(geom_proc.stdout)
        if not match:
            continue
        left, top, width, height = (int(v) for v in match.groups())
        if width < 200 or height < 150:
            continue

        minimized = False
        if shutil.which("xprop"):
            state_proc = _run_cmd(["xprop", "-id", str(hwnd), "_NET_WM_STATE"])
            if state_proc and state_proc.returncode == 0:
                minimized = "_NET_WM_STATE_HIDDEN" in state_proc.stdout

        results.append(
            WindowInfo(
                hwnd=hwnd,
                pid=pid,
                exe_name=exe_name,
                title=title,
                client_left=left,
                client_top=top,
                client_width=width,
                client_height=height,
                is_foreground=(hwnd == fg_hwnd),
                is_minimized=minimized,
            )
        )
    results.sort(key=lambda w: (w.is_foreground, w.client_width * w.client_height), reverse=True)
    return results


def _macos_find_windows(exe_names: Iterable[str]) -> list[WindowInfo]:
    targets = {name.lower() for name in exe_names}
    for name in list(targets):
        if name.endswith(".exe"):
            targets.add(name[:-4])

    script = (
        'tell application "System Events"\n'
        '  set out to ""\n'
        '  set frontApp to name of first application process whose frontmost is true\n'
        '  repeat with p in (every application process whose background only is false)\n'
        '    set pName to name of p\n'
        '    set pPid to unix id of p\n'
        '    if (count of windows of p) > 0 then\n'
        '      try\n'
        '        set w to window 1 of p\n'
        '        set {wx, wy} to position of w\n'
        '        set {ww, wh} to size of w\n'
        '        set wTitle to name of w\n'
        '        set isFront to (pName is frontApp)\n'
        '        set out to out & pPid & "|" & pName & "|" & wTitle & "|" & wx & "|" & wy & "|" & ww & "|" & wh & "|" & isFront & linefeed\n'
        '      end try\n'
        '    end if\n'
        '  end repeat\n'
        '  return out\n'
        'end tell'
    )
    proc = _run_cmd(["osascript", "-e", script], timeout=4.0)
    if proc is None or proc.returncode != 0:
        return []

    results: list[WindowInfo] = []
    for line in proc.stdout.splitlines():
        parts = line.split("|")
        if len(parts) != 8:
            continue
        raw_pid, p_name, title, rx, ry, rw, rh, raw_front = parts
        name_low = p_name.lower()
        title_low = title.lower()
        if not any(t in name_low or t in title_low for t in targets):
            continue
        try:
            pid = int(raw_pid)
            left, top, width, height = int(float(rx)), int(float(ry)), int(float(rw)), int(float(rh))
        except ValueError:
            continue
        if width < 200 or height < 150:
            continue
        results.append(
            WindowInfo(
                hwnd=pid,
                pid=pid,
                exe_name=name_low,
                title=title,
                client_left=left,
                client_top=top,
                client_width=width,
                client_height=height,
                is_foreground=(raw_front.strip().lower() == "true"),
                is_minimized=False,
            )
        )
    results.sort(key=lambda w: (w.is_foreground, w.client_width * w.client_height), reverse=True)
    return results


def find_game_windows(exe_names: Iterable[str]) -> list[WindowInfo]:
    if IS_LINUX:
        return _linux_find_windows(exe_names)
    if IS_MACOS:
        return _macos_find_windows(exe_names)
    return []


def get_foreground_window() -> int:
    if IS_LINUX and shutil.which("xdotool"):
        proc = _run_cmd(["xdotool", "getactivewindow"])
        if proc and proc.returncode == 0 and proc.stdout.strip().isdigit():
            return int(proc.stdout.strip())
    elif IS_MACOS:
        proc = _run_cmd(
            ["osascript", "-e", 'tell application "System Events" to unix id of first application process whose frontmost is true']
        )
        if proc and proc.returncode == 0 and proc.stdout.strip().isdigit():
            return int(proc.stdout.strip())
    return 0


def is_window_foreground(hwnd: int) -> bool:
    return bool(hwnd) and get_foreground_window() == int(hwnd)


def capture_region(left: int, top: int, width: int, height: int) -> CapturedRegion | None:
    if width <= 0 or height <= 0:
        return None

    # Preferred fast path when optional `mss` is installed (Linux/macOS).
    try:
        import mss  # type: ignore[import-not-found]

        with mss.mss() as sct:
            shot = sct.grab({"left": left, "top": top, "width": width, "height": height})
            return CapturedRegion(left=left, top=top, width=shot.width, height=shot.height, bgra=bytes(shot.raw))
    except Exception:
        pass

    tmp_path: Path | None = None
    try:
        fd, raw_path = tempfile.mkstemp(prefix="afkaccept_cap_", suffix=".bmp")
        os.close(fd)
        tmp_path = Path(raw_path)

        if IS_MACOS and shutil.which("screencapture"):
            proc = _run_cmd(
                ["screencapture", "-x", "-t", "bmp", "-R", f"{left},{top},{width},{height}", str(tmp_path)],
                timeout=4.0,
            )
            if proc and proc.returncode == 0 and tmp_path.exists():
                parsed = parse_bmp_to_bgra(tmp_path.read_bytes())
                if parsed is not None:
                    pw, ph, bgra = parsed
                    return CapturedRegion(left=left, top=top, width=pw, height=ph, bgra=bgra)
        elif IS_LINUX:
            if shutil.which("import"):
                proc = _run_cmd(
                    ["import", "-window", "root", "-crop", f"{width}x{height}+{left}+{top}", f"bmp:{tmp_path}"],
                    timeout=4.0,
                )
                if proc and proc.returncode == 0 and tmp_path.exists():
                    parsed = parse_bmp_to_bgra(tmp_path.read_bytes())
                    if parsed is not None:
                        pw, ph, bgra = parsed
                        return CapturedRegion(left=left, top=top, width=pw, height=ph, bgra=bgra)
            if shutil.which("scrot"):
                png_path = tmp_path.with_suffix(".png")
                try:
                    proc = _run_cmd(
                        ["scrot", "-o", "-a", f"{left},{top},{width},{height}", str(png_path)],
                        timeout=4.0,
                    )
                    if proc and proc.returncode == 0 and png_path.exists():
                        from PIL import Image  # type: ignore[import-not-found]

                        im = Image.open(png_path).convert("RGB")
                        r, g, b = im.split()
                        bgra = Image.merge("RGBA", (b, g, r, Image.new("L", im.size, 255))).tobytes()
                        return CapturedRegion(left=left, top=top, width=im.width, height=im.height, bgra=bgra)
                except ImportError:
                    return None
                finally:
                    png_path.unlink(missing_ok=True)
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
    return None


def click_screen(
    x: int,
    y: int,
    pre_click_delay_sec: float = 0.05,
    hold_sec: float = 0.06,
    restore_cursor: bool = True,
) -> None:
    if IS_LINUX and shutil.which("xdotool"):
        prev: tuple[int, int] | None = None
        if restore_cursor:
            loc = _run_cmd(["xdotool", "getmouselocation", "--shell"])
            if loc and loc.returncode == 0:
                m = _XDOTOOL_LOC_RE.search(loc.stdout)
                if m:
                    prev = (int(m.group(1)), int(m.group(2)))
        _run_cmd(["xdotool", "mousemove", "--sync", str(int(x)), str(int(y))])
        if pre_click_delay_sec > 0:
            time.sleep(pre_click_delay_sec)
        _run_cmd(["xdotool", "mousedown", "1"])
        if hold_sec > 0:
            time.sleep(hold_sec)
        _run_cmd(["xdotool", "mouseup", "1"])
        if prev is not None:
            time.sleep(0.05)
            _run_cmd(["xdotool", "mousemove", str(prev[0]), str(prev[1])])
        return

    if IS_MACOS and shutil.which("cliclick"):
        prev_pos = ""
        if restore_cursor:
            loc = _run_cmd(["cliclick", "p"])
            if loc and loc.returncode == 0:
                prev_pos = loc.stdout.strip()
        hold_ms = max(10, int(round(hold_sec * 1000)))
        if pre_click_delay_sec > 0:
            _run_cmd(["cliclick", f"m:{int(x)},{int(y)}"])
            time.sleep(pre_click_delay_sec)
        _run_cmd(["cliclick", f"dd:{int(x)},{int(y)}", f"w:{hold_ms}", f"du:{int(x)},{int(y)}"])
        if prev_pos and "," in prev_pos:
            time.sleep(0.05)
            _run_cmd(["cliclick", f"m:{prev_pos}"])
        return

    tool = "xdotool" if IS_LINUX else "cliclick"
    raise RuntimeError(f"Для кликов установите {tool}.")


def activate_window(hwnd: int) -> bool:
    if not hwnd:
        return False
    if IS_LINUX and shutil.which("xdotool"):
        proc = _run_cmd(["xdotool", "windowactivate", "--sync", str(hwnd)])
        return proc is not None and proc.returncode == 0
    if IS_MACOS:
        script = (
            f'tell application "System Events" to set frontmost of '
            f'first application process whose unix id is {int(hwnd)} to true'
        )
        proc = _run_cmd(["osascript", "-e", script])
        return proc is not None and proc.returncode == 0
    return False


def restore_previous_window(prev_hwnd: int, game_hwnd: int, minimize_game: bool) -> None:
    if IS_LINUX and minimize_game and game_hwnd and shutil.which("xdotool"):
        _run_cmd(["xdotool", "windowminimize", str(game_hwnd)])
    if prev_hwnd and prev_hwnd != game_hwnd:
        activate_window(prev_hwnd)


def play_match_sound() -> None:
    if IS_MACOS and shutil.which("afplay"):
        sound = Path("/System/Library/Sounds/Ping.aiff")
        if sound.exists():
            _run_cmd(["afplay", str(sound)], timeout=3.0)
            return
    if IS_LINUX:
        if shutil.which("canberra-gtk-play"):
            proc = _run_cmd(["canberra-gtk-play", "-i", "message-new-instant"], timeout=3.0)
            if proc and proc.returncode == 0:
                return
        if shutil.which("paplay"):
            for path in (
                "/usr/share/sounds/freedesktop/stereo/complete.oga",
                "/usr/share/sounds/freedesktop/stereo/message.oga",
            ):
                if Path(path).exists():
                    _run_cmd(["paplay", path], timeout=3.0)
                    return
    sys.stdout.write("\a")
    sys.stdout.flush()


class FlashMonitor:
    """Monitors X11 urgency hints (_NET_WM_STATE_DEMANDS_ATTENTION) on Linux."""

    def __init__(self) -> None:
        self._queue: queue.SimpleQueue[int] = queue.SimpleQueue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._active = False

    def start(self) -> bool:
        if not (IS_LINUX and shutil.which("xprop") and shutil.which("xdotool")):
            return False
        if self._thread is not None:
            return self._active
        self._stop.clear()
        self._active = True
        self._thread = threading.Thread(target=self._poll_loop, name="AFKAcceptX11Urgency", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None
        self._active = False

    def drain_flashes(self) -> set[int]:
        hwnds: set[int] = set()
        while True:
            try:
                hwnds.add(self._queue.get_nowait())
            except queue.Empty:
                return hwnds

    def _poll_loop(self) -> None:
        seen_urgent: set[int] = set()
        while not self._stop.is_set():
            proc = _run_cmd(["xdotool", "search", "--onlyvisible", "--name", "."], timeout=1.5)
            current_urgent: set[int] = set()
            if proc and proc.returncode == 0:
                for raw in proc.stdout.splitlines():
                    raw = raw.strip()
                    if not raw.isdigit():
                        continue
                    hwnd = int(raw)
                    st = _run_cmd(["xprop", "-id", str(hwnd), "_NET_WM_STATE"], timeout=1.0)
                    if st and st.returncode == 0 and "_NET_WM_STATE_DEMANDS_ATTENTION" in st.stdout:
                        current_urgent.add(hwnd)
                        if hwnd not in seen_urgent:
                            self._queue.put(hwnd)
            seen_urgent = current_urgent
            self._stop.wait(0.6)


class ConsoleStopListener:
    """Reads console-only Q/Й presses on POSIX terminals using non-blocking cbreak mode."""

    def __init__(self) -> None:
        self._fd: int | None = None
        self._old_attrs = None

    def __enter__(self) -> "ConsoleStopListener":
        if not sys.stdin.isatty():
            return self
        try:
            import termios
            import tty

            fd = sys.stdin.fileno()
            self._old_attrs = termios.tcgetattr(fd)
            tty.setcbreak(fd)
            self._fd = fd
        except Exception:
            self._fd = None
            self._old_attrs = None
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        if self._fd is not None and self._old_attrs is not None:
            try:
                import termios

                termios.tcsetattr(self._fd, termios.TCSADRAIN, self._old_attrs)
            except Exception:
                pass
        self._fd = None
        self._old_attrs = None

    def stop_pressed(self) -> bool:
        if self._fd is None:
            return False
        try:
            import select

            stopped = False
            while True:
                ready, _, _ = select.select([sys.stdin], [], [], 0.0)
                if not ready:
                    break
                ch = sys.stdin.read(1)
                if not ch:
                    break
                if ch.lower() in ("q", "й"):
                    stopped = True
            return stopped
        except Exception:
            return False
