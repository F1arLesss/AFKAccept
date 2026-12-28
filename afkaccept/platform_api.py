"""Unified cross-platform OS adapter (Windows, Linux X11, macOS)."""

from __future__ import annotations

import sys

from .winapi import CapturedRegion, WindowInfo

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")
PLATFORM_NAME = "Windows" if IS_WINDOWS else ("macOS" if IS_MACOS else ("Linux" if IS_LINUX else sys.platform))

if IS_WINDOWS:
    import msvcrt

    from .winapi import (
        FlashMonitor,
        VK_F8,
        activate_window,
        capture_region,
        click_screen,
        enable_ansi_colors,
        enable_dpi_awareness,
        find_game_windows,
        get_foreground_window,
        is_key_pressed,
        is_window_foreground,
        play_match_sound,
        restore_previous_window,
    )

    def get_runtime_warnings() -> list[str]:
        return []

    def supports_global_pause() -> bool:
        return True

    class ConsoleStopListener:
        """Reads console-only Q/Й presses on Windows via msvcrt."""

        def __enter__(self) -> "ConsoleStopListener":
            return self

        def __exit__(self, _exc_type, _exc, _tb) -> None:
            return None

        def stop_pressed(self) -> bool:
            stopped = False
            while msvcrt.kbhit():
                ch = msvcrt.getwch()
                if ch in ("\x00", "\xe0"):
                    if msvcrt.kbhit():
                        msvcrt.getwch()
                    continue
                if ch.lower() in ("q", "й"):
                    stopped = True
            return stopped

else:
    from .posix_api import (
        ConsoleStopListener,
        FlashMonitor,
        activate_window,
        capture_region,
        click_screen,
        find_game_windows,
        get_foreground_window,
        get_runtime_warnings,
        is_window_foreground,
        play_match_sound,
        restore_previous_window,
    )

    VK_F8 = 0

    def enable_dpi_awareness() -> None:
        return None

    def enable_ansi_colors() -> bool:
        return sys.stdout.isatty()

    def is_key_pressed(_vk_code: int) -> bool:
        return False

    def supports_global_pause() -> bool:
        return False


__all__ = [
    "CapturedRegion",
    "ConsoleStopListener",
    "FlashMonitor",
    "IS_LINUX",
    "IS_MACOS",
    "IS_WINDOWS",
    "PLATFORM_NAME",
    "VK_F8",
    "WindowInfo",
    "activate_window",
    "capture_region",
    "click_screen",
    "enable_ansi_colors",
    "enable_dpi_awareness",
    "find_game_windows",
    "get_foreground_window",
    "get_runtime_warnings",
    "is_key_pressed",
    "is_window_foreground",
    "play_match_sound",
    "restore_previous_window",
    "supports_global_pause",
]
