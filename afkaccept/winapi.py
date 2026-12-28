"""Pure-ctypes Win32 helpers for DPI awareness, window lookup, capture, and input."""

from __future__ import annotations

from dataclasses import dataclass
import os
import queue
import sys
import threading
import time
from typing import Iterable

IS_WINDOWS = sys.platform == "win32"


@dataclass(frozen=True)
class WindowInfo:
    """Metadata and screen-space client rectangle for a game window."""

    hwnd: int
    pid: int
    exe_name: str
    title: str
    client_left: int
    client_top: int
    client_width: int
    client_height: int
    is_foreground: bool
    is_minimized: bool


@dataclass(frozen=True)
class CapturedRegion:
    """Raw 32-bit BGRA top-down image buffer captured from screen coordinates."""

    left: int
    top: int
    width: int
    height: int
    bgra: bytes


# Virtual key codes for global runtime hotkeys.
VK_F8 = 0x77

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes
    import winsound

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
    STD_OUTPUT_HANDLE = -11
    SRCCOPY = 0x00CC0020
    CAPTUREBLT = 0x40000000
    DIB_RGB_COLORS = 0
    BI_RGB = 0

    INPUT_MOUSE = 0
    MOUSEEVENTF_MOVE = 0x0001
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_ABSOLUTE = 0x8000
    MOUSEEVENTF_VIRTUALDESK = 0x4000

    SM_XVIRTUALSCREEN = 76
    SM_YVIRTUALSCREEN = 77
    SM_CXVIRTUALSCREEN = 78
    SM_CYVIRTUALSCREEN = 79

    DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)

    class POINT(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [
            ("bmiHeader", BITMAPINFOHEADER),
            ("bmiColors", wintypes.DWORD * 3),
        ]

    ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.GetClientRect.restype = wintypes.BOOL
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(POINT)]
    user32.ClientToScreen.restype = wintypes.BOOL
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.SetCursorPos.restype = wintypes.BOOL
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = wintypes.SHORT

    LRESULT = ctypes.c_int64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_int32
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    WM_CLOSE = 0x0010
    WM_DESTROY = 0x0002
    WS_OVERLAPPED = 0x00000000
    SW_MINIMIZE = 6
    SW_RESTORE = 9
    HSHELL_FLASH = 0x8006

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]

    class MSG(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("message", wintypes.UINT),
            ("wParam", wintypes.WPARAM),
            ("lParam", wintypes.LPARAM),
            ("time", wintypes.DWORD),
            ("pt", POINT),
        ]

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    user32.UnregisterClassW.restype = wintypes.BOOL
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    user32.RegisterShellHookWindow.argtypes = [wintypes.HWND]
    user32.RegisterShellHookWindow.restype = wintypes.BOOL
    user32.DeregisterShellHookWindow.argtypes = [wintypes.HWND]
    user32.DeregisterShellHookWindow.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = ctypes.c_int
    user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
    user32.DispatchMessageW.restype = LRESULT
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL

    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.BitBlt.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.DWORD,
    ]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC,
        wintypes.HBITMAP,
        wintypes.UINT,
        wintypes.UINT,
        wintypes.LPVOID,
        ctypes.POINTER(BITMAPINFO),
        wintypes.UINT,
    ]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
    kernel32.GetStdHandle.restype = wintypes.HANDLE
    kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetConsoleMode.restype = wintypes.BOOL
    kernel32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.SetConsoleMode.restype = wintypes.BOOL

    def enable_dpi_awareness() -> None:
        """Ensure screen coordinates match physical pixels under Windows scaling."""
        try:
            setter = user32.SetProcessDpiAwarenessContext
            setter.argtypes = [ctypes.c_void_p]
            setter.restype = wintypes.BOOL
            if setter(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2):
                return
        except AttributeError:
            pass
        try:
            shcore = ctypes.WinDLL("shcore", use_last_error=True)
            shcore.SetProcessDpiAwareness(2)
            return
        except (OSError, AttributeError):
            pass
        try:
            user32.SetProcessDPIAware()
        except AttributeError:
            pass

    def enable_ansi_colors() -> bool:
        """Enable VT100 escape sequences in Windows 10/11 consoles."""
        if not sys.stdout.isatty():
            return False
        handle = kernel32.GetStdHandle(STD_OUTPUT_HANDLE)
        if not handle or handle == wintypes.HANDLE(-1).value:
            return False
        mode = wintypes.DWORD()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        if mode.value & ENABLE_VIRTUAL_TERMINAL_PROCESSING:
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING))

    def _get_process_exe_name(pid: int) -> str:
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            buf_len = wintypes.DWORD(1024)
            buf = ctypes.create_unicode_buffer(buf_len.value)
            if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
                return ""
            return os.path.basename(buf.value).lower()
        finally:
            kernel32.CloseHandle(handle)

    def _get_window_title(hwnd: int) -> str:
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value

    def find_game_windows(exe_names: Iterable[str]) -> list[WindowInfo]:
        """Find visible top-level windows belonging to any of the given exe names."""
        target_exes = {name.lower() for name in exe_names}
        fg_hwnd = int(user32.GetForegroundWindow() or 0)
        exe_cache: dict[int, str] = {}
        results: list[WindowInfo] = []

        @WNDENUMPROC
        def callback(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd):
                return True
            pid_val = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
            pid = int(pid_val.value)
            if pid <= 0:
                return True
            if pid not in exe_cache:
                exe_cache[pid] = _get_process_exe_name(pid)
            exe_name = exe_cache[pid]
            if exe_name not in target_exes:
                return True

            minimized = bool(user32.IsIconic(hwnd))
            rect = RECT()
            origin = POINT(0, 0)
            width = 0
            height = 0
            if not minimized and user32.GetClientRect(hwnd, ctypes.byref(rect)):
                width = int(rect.right - rect.left)
                height = int(rect.bottom - rect.top)
                user32.ClientToScreen(hwnd, ctypes.byref(origin))

            if not minimized and (width < 200 or height < 150):
                return True

            results.append(
                WindowInfo(
                    hwnd=int(hwnd),
                    pid=pid,
                    exe_name=exe_name,
                    title=_get_window_title(hwnd),
                    client_left=int(origin.x),
                    client_top=int(origin.y),
                    client_width=width,
                    client_height=height,
                    is_foreground=(int(hwnd) == fg_hwnd),
                    is_minimized=minimized,
                )
            )
            return True

        user32.EnumWindows(callback, 0)
        # Prefer foreground window first, then largest client area.
        results.sort(key=lambda w: (w.is_foreground, w.client_width * w.client_height), reverse=True)
        return results

    def is_window_foreground(hwnd: int) -> bool:
        return int(user32.GetForegroundWindow() or 0) == int(hwnd)

    def capture_region(left: int, top: int, width: int, height: int) -> CapturedRegion | None:
        """Capture a screen rectangle using Win32 GDI BitBlt into a BGRA byte buffer."""
        if width <= 0 or height <= 0:
            return None

        screen_dc = user32.GetDC(None)
        if not screen_dc:
            return None

        mem_dc = None
        bitmap = None
        old_obj = None
        try:
            mem_dc = gdi32.CreateCompatibleDC(screen_dc)
            if not mem_dc:
                return None
            bitmap = gdi32.CreateCompatibleBitmap(screen_dc, width, height)
            if not bitmap:
                return None
            old_obj = gdi32.SelectObject(mem_dc, bitmap)
            if not gdi32.BitBlt(mem_dc, 0, 0, width, height, screen_dc, left, top, SRCCOPY | CAPTUREBLT):
                # Fallback without CAPTUREBLT if driver rejects layered blit.
                if not gdi32.BitBlt(mem_dc, 0, 0, width, height, screen_dc, left, top, SRCCOPY):
                    return None

            bmi = BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = width
            bmi.bmiHeader.biHeight = -height  # negative height => top-down rows
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = BI_RGB

            buf_size = width * height * 4
            buf = (ctypes.c_ubyte * buf_size)()
            rows = gdi32.GetDIBits(mem_dc, bitmap, 0, height, buf, ctypes.byref(bmi), DIB_RGB_COLORS)
            if rows != height:
                return None
            return CapturedRegion(left=left, top=top, width=width, height=height, bgra=bytes(buf))
        finally:
            if old_obj and mem_dc:
                gdi32.SelectObject(mem_dc, old_obj)
            if bitmap:
                gdi32.DeleteObject(bitmap)
            if mem_dc:
                gdi32.DeleteDC(mem_dc)
            user32.ReleaseDC(None, screen_dc)

    def _send_mouse_input(flags: int, dx: int = 0, dy: int = 0) -> None:
        inp = INPUT(
            type=INPUT_MOUSE,
            union=_INPUT_UNION(mi=MOUSEINPUT(dx=dx, dy=dy, mouseData=0, dwFlags=flags, time=0, dwExtraInfo=0)),
        )
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def _to_virtual_abs(x: int, y: int) -> tuple[int, int]:
        vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        vw = max(1, user32.GetSystemMetrics(SM_CXVIRTUALSCREEN) - 1)
        vh = max(1, user32.GetSystemMetrics(SM_CYVIRTUALSCREEN) - 1)
        ax = int(round(((x - vx) * 65535.0) / vw))
        ay = int(round(((y - vy) * 65535.0) / vh))
        return max(0, min(65535, ax)), max(0, min(65535, ay))

    def click_screen(
        x: int,
        y: int,
        pre_click_delay_sec: float = 0.05,
        hold_sec: float = 0.06,
        restore_cursor: bool = True,
    ) -> None:
        """Move pointer to (x, y) and send a realistic left mouse click."""
        prev = POINT(0, 0)
        had_prev = bool(user32.GetCursorPos(ctypes.byref(prev))) if restore_cursor else False

        ax, ay = _to_virtual_abs(x, y)
        user32.SetCursorPos(int(x), int(y))
        _send_mouse_input(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, ax, ay)
        if pre_click_delay_sec > 0:
            time.sleep(pre_click_delay_sec)

        _send_mouse_input(MOUSEEVENTF_LEFTDOWN)
        if hold_sec > 0:
            time.sleep(hold_sec)
        _send_mouse_input(MOUSEEVENTF_LEFTUP)

        if had_prev:
            time.sleep(0.05)
            user32.SetCursorPos(int(prev.x), int(prev.y))

    def is_key_pressed(vk_code: int) -> bool:
        return bool(user32.GetAsyncKeyState(vk_code) & 0x8000)

    def play_match_sound() -> None:
        """Play a short unobtrusive double-beep."""
        try:
            winsound.Beep(880, 90)
            winsound.Beep(1175, 130)
        except RuntimeError:
            pass

    def get_foreground_window() -> int:
        return int(user32.GetForegroundWindow() or 0)

    def activate_window(hwnd: int) -> bool:
        """Bring a window to foreground, restoring it only if minimized."""
        if not hwnd or not user32.IsWindow(hwnd):
            return False
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)

        fg_hwnd = int(user32.GetForegroundWindow() or 0)
        if fg_hwnd == int(hwnd):
            return True

        cur_tid = int(kernel32.GetCurrentThreadId())
        fg_tid = int(user32.GetWindowThreadProcessId(fg_hwnd, None)) if fg_hwnd else 0
        target_tid = int(user32.GetWindowThreadProcessId(hwnd, None))

        attached_fg = False
        attached_target = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            if target_tid and target_tid != cur_tid and target_tid != fg_tid:
                attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached_target:
                user32.AttachThreadInput(cur_tid, target_tid, False)
            if attached_fg:
                user32.AttachThreadInput(cur_tid, fg_tid, False)

        return int(user32.GetForegroundWindow() or 0) == int(hwnd)

    def restore_previous_window(prev_hwnd: int, game_hwnd: int, minimize_game: bool) -> None:
        """Optionally minimize the game back down and return focus to prev_hwnd."""
        if minimize_game and game_hwnd and user32.IsWindow(game_hwnd):
            user32.ShowWindow(game_hwnd, SW_MINIMIZE)
        if prev_hwnd and prev_hwnd != game_hwnd and user32.IsWindow(prev_hwnd):
            activate_window(prev_hwnd)

    class FlashMonitor:
        """Listens for Windows HSHELL_FLASH taskbar notifications via a hidden window."""

        def __init__(self) -> None:
            self._queue: queue.SimpleQueue[int] = queue.SimpleQueue()
            self._ready = threading.Event()
            self._hwnd: int = 0
            self._active = False
            self._thread: threading.Thread | None = None
            self._wndproc_ref = None
            self._class_name = f"AFKAcceptShellHook_{os.getpid()}_{id(self)}"

        def start(self) -> bool:
            if self._thread is not None:
                return self._active
            self._thread = threading.Thread(target=self._run_loop, name="AFKAcceptFlashHook", daemon=True)
            self._thread.start()
            self._ready.wait(timeout=2.0)
            return self._active

        def stop(self) -> None:
            hwnd = self._hwnd
            if hwnd:
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            if self._thread is not None:
                self._thread.join(timeout=2.0)
                self._thread = None
            self._active = False

        def drain_flashes(self) -> set[int]:
            hwnds: set[int] = set()
            while True:
                try:
                    hwnds.add(self._queue.get_nowait())
                except queue.Empty:
                    return hwnds

        def _run_loop(self) -> None:
            shellhook_msg = int(user32.RegisterWindowMessageW("SHELLHOOK"))
            hinst = kernel32.GetModuleHandleW(None)
            registered_hook = False
            registered_class = False

            def wndproc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
                if msg == shellhook_msg and int(wparam) == HSHELL_FLASH and lparam:
                    self._queue.put(int(lparam))
                    return 0
                if msg == WM_CLOSE:
                    user32.DestroyWindow(hwnd)
                    return 0
                if msg == WM_DESTROY:
                    if registered_hook:
                        user32.DeregisterShellHookWindow(hwnd)
                    user32.PostQuitMessage(0)
                    return 0
                return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

            self._wndproc_ref = WNDPROC(wndproc)
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = hinst
            wc.lpszClassName = self._class_name

            try:
                if not user32.RegisterClassExW(ctypes.byref(wc)):
                    return
                registered_class = True
                # Top-level hidden window is required for RegisterShellHookWindow.
                hwnd = user32.CreateWindowExW(
                    0,
                    self._class_name,
                    "AFKAcceptShellHook",
                    WS_OVERLAPPED,
                    0,
                    0,
                    0,
                    0,
                    None,
                    None,
                    hinst,
                    None,
                )
                if not hwnd:
                    return
                self._hwnd = int(hwnd)
                if not user32.RegisterShellHookWindow(hwnd):
                    user32.DestroyWindow(hwnd)
                    self._hwnd = 0
                    return
                registered_hook = True
                self._active = True
                self._ready.set()

                msg = MSG()
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
            finally:
                if registered_hook and self._hwnd:
                    user32.DeregisterShellHookWindow(self._hwnd)
                self._hwnd = 0
                self._active = False
                if registered_class:
                    user32.UnregisterClassW(self._class_name, hinst)
                self._ready.set()

else:
    def enable_dpi_awareness() -> None:
        return None

    def enable_ansi_colors() -> bool:
        return sys.stdout.isatty()

    def find_game_windows(_exe_names: Iterable[str]) -> list[WindowInfo]:
        return []

    def is_window_foreground(_hwnd: int) -> bool:
        return False

    def capture_region(_left: int, _top: int, _width: int, _height: int) -> CapturedRegion | None:
        return None

    def click_screen(
        _x: int,
        _y: int,
        pre_click_delay_sec: float = 0.05,
        hold_sec: float = 0.06,
        restore_cursor: bool = True,
    ) -> None:
        raise RuntimeError("Симуляция клика доступна только на Windows.")

    def is_key_pressed(_vk_code: int) -> bool:
        return False

    def play_match_sound() -> None:
        return None

    def get_foreground_window() -> int:
        return 0

    def activate_window(_hwnd: int) -> bool:
        return False

    def restore_previous_window(_prev_hwnd: int, _game_hwnd: int, _minimize_game: bool) -> None:
        return None

    class FlashMonitor:  # type: ignore[no-redef]
        def start(self) -> bool:
            return False

        def stop(self) -> None:
            return None

        def drain_flashes(self) -> set[int]:
            return set()
