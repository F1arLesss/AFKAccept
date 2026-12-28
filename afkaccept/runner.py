"""Live monitoring loop with confirmation frames, verification, and hotkeys."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
import os
import sys
import time

from .config import AppSettings, DEFAULT_PROFILES, GameProfile, get_profile
from .detector import DetectionCandidate, FrameInspection, compute_roi_rect, inspect_frame
from .ocr import OcrCheckResult, get_ocr_languages, verify_button_text
from .platform_api import (
    ConsoleStopListener,
    FlashMonitor,
    IS_WINDOWS,
    VK_F8,
    WindowInfo,
    activate_window,
    capture_region,
    click_screen,
    find_game_windows,
    get_foreground_window,
    is_key_pressed,
    is_window_foreground,
    play_match_sound,
    restore_previous_window,
    supports_global_pause,
)


def _timestamp() -> str:
    return datetime.now().strftime("%H:%M:%S")


class Theme:
    """Minimal ANSI color helper that degrades cleanly when colors are disabled."""

    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        if not self.enabled:
            return text
        return f"\033[{code}m{text}\033[0m"

    def bold(self, text: str) -> str:
        return self._wrap("1", text)

    def dim(self, text: str) -> str:
        return self._wrap("2", text)

    def green(self, text: str) -> str:
        return self._wrap("92", text)

    def yellow(self, text: str) -> str:
        return self._wrap("93", text)

    def red(self, text: str) -> str:
        return self._wrap("91", text)

    def cyan(self, text: str) -> str:
        return self._wrap("96", text)


@dataclass
class _ConfirmState:
    game_key: str = ""
    count: int = 0
    click_x: int = 0
    click_y: int = 0

    def reset(self) -> None:
        self.game_key = ""
        self.count = 0
        self.click_x = 0
        self.click_y = 0

    def update(self, game_key: str, candidate: DetectionCandidate, client_w: int, client_h: int) -> int:
        tol_x = max(12, int(client_w * 0.04))
        tol_y = max(12, int(client_h * 0.04))
        same_spot = (
            self.game_key == game_key
            and abs(candidate.click_x - self.click_x) <= tol_x
            and abs(candidate.click_y - self.click_y) <= tol_y
        )
        if same_spot:
            self.count += 1
        else:
            self.game_key = game_key
            self.count = 1
        self.click_x = candidate.click_x
        self.click_y = candidate.click_y
        return self.count


class _EdgeKey:
    def __init__(self, vk_code: int) -> None:
        self.vk_code = vk_code
        self._was_down = False

    def triggered(self) -> bool:
        down = is_key_pressed(self.vk_code)
        pressed = down and not self._was_down
        self._was_down = down
        return pressed


def resolve_target_profiles(mode: str, settings: AppSettings) -> list[GameProfile]:
    """Return active GameProfile list for a game key or 'both'."""
    if mode == "both":
        return [get_profile(key, settings) for key in DEFAULT_PROFILES]
    return [get_profile(mode, settings)]


def find_active_game(profiles: list[GameProfile]) -> tuple[GameProfile | None, WindowInfo | None, str]:
    """Return (profile, window, state_key) choosing foreground game first."""
    found: list[tuple[GameProfile, WindowInfo]] = []
    for profile in profiles:
        for win in find_game_windows(profile.exe_names):
            found.append((profile, win))

    if not found:
        return None, None, "waiting"

    found.sort(key=lambda item: (item[1].is_foreground, not item[1].is_minimized), reverse=True)
    profile, win = found[0]
    if win.is_minimized:
        return profile, win, "minimized"
    if not win.is_foreground:
        return profile, win, "unfocused"
    return profile, win, "active"


def capture_and_inspect(
    window: WindowInfo,
    profile: GameProfile,
) -> tuple[FrameInspection | None, bytes | None, tuple[int, int, int, int] | None]:
    """Capture game ROI and analyze it."""
    roi_left, roi_top, roi_w, roi_h = compute_roi_rect(
        window.client_left,
        window.client_top,
        window.client_width,
        window.client_height,
        profile,
    )
    captured = capture_region(roi_left, roi_top, roi_w, roi_h)
    if captured is None:
        return None, None, (roi_left, roi_top, roi_w, roi_h)

    inspection = inspect_frame(
        bgra=captured.bgra,
        width=captured.width,
        height=captured.height,
        client_left=window.client_left,
        client_top=window.client_top,
        client_width=window.client_width,
        client_height=window.client_height,
        roi_left=captured.left,
        roi_top=captured.top,
        profile=profile,
    )
    return inspection, captured.bgra, (roi_left, roi_top, roi_w, roi_h)


def clear_screen(theme: Theme, clear_scrollback: bool = False) -> None:
    """Clear the terminal screen without affecting piped/non-TTY output."""
    if not sys.stdout.isatty():
        return
    if theme.enabled:
        seq = "\033[2J\033[3J\033[H" if clear_scrollback else "\033[H\033[J"
        sys.stdout.write(seq)
        sys.stdout.flush()
    elif IS_WINDOWS:
        os.system("cls")


def _clear_status_line(last_len: int) -> None:
    if last_len > 0 and sys.stdout.isatty():
        sys.stdout.write("\r" + " " * last_len + "\r")
        sys.stdout.flush()


def _log_event(message: str, last_status_len: int) -> int:
    _clear_status_line(last_status_len)
    print(f"[{_timestamp()}] {message}", flush=True)
    return 0


def _update_status_line(text: str, last_len: int) -> int:
    if not sys.stdout.isatty():
        return last_len
    padded = text
    if len(text) < last_len:
        padded += " " * (last_len - len(text))
    sys.stdout.write("\r" + padded)
    sys.stdout.flush()
    return len(text)


def _sleep_interruptible(seconds: float, f8: _EdgeKey, console_keys: ConsoleStopListener) -> tuple[bool, bool]:
    """Sleep in short slices while reacting to global F8 (Windows) and console-only Q."""
    deadline = time.monotonic() + max(0.0, seconds)
    toggled_pause = False
    while True:
        if console_keys.stop_pressed():
            return toggled_pause, True
        if supports_global_pause() and f8.triggered():
            toggled_pause = True
            return toggled_pause, False
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return toggled_pause, False
        time.sleep(min(0.08, remaining))


def run_monitor(
    mode: str,
    settings: AppSettings,
    theme: Theme,
    dry_run: bool = False,
) -> int:
    """Run the auto-accept loop until user exits or stop_after_accept triggers."""
    profiles = resolve_target_profiles(mode, settings)
    mode_label = " + ".join(p.display_name for p in profiles)
    confirm = _ConfirmState()
    f8 = _EdgeKey(VK_F8)

    ocr_langs = get_ocr_languages() if settings.verify_button_text else []
    flash_monitor = FlashMonitor()
    flash_active = flash_monitor.start() if settings.auto_focus_on_flash else False
    header_lines: list[str] = ["", theme.bold(f"  Запущен мониторинг: {mode_label}")]
    if dry_run:
        header_lines.append(theme.yellow("  Режим проверки (--dry-run): кнопка определяется, но клик НЕ выполняется."))
    elif not settings.click_on_match:
        sound_hint = "будет звуковой сигнал" if settings.sound_alert else "звук тоже выключен — только лог в консоли"
        header_lines.append(theme.yellow(f"  Клик выключен в настройках: при обнаружении кнопки {sound_hint}."))
    if settings.verify_button_text and not ocr_langs:
        ocr_name = "Windows OCR" if IS_WINDOWS else "Tesseract OCR"
        header_lines.append(
            theme.yellow(f"  [!] {ocr_name} не найден — проверка текста кнопки отключена.")
        )
    if settings.auto_focus_on_flash and not flash_active:
        header_lines.append(
            theme.yellow("  [!] Перехват сигнала панели задач недоступен — работает только для активного окна.")
        )
    hotkey_hint = "[F8] пауза  [Q] стоп (в окне консоли)" if supports_global_pause() else "[Q] стоп (в окне консоли)"
    header_lines.append(theme.cyan(f"  Горячие клавиши: {hotkey_hint}"))
    header_lines.append("")

    in_place_tty = sys.stdout.isatty() and theme.enabled
    state_line = ""
    recent_events: deque[str] = deque(maxlen=6)

    def render_header(full_clear: bool = False) -> None:
        clear_screen(theme, clear_scrollback=full_clear)
        sys.stdout.write("\n".join(header_lines) + "\n")
        if state_line:
            sys.stdout.write(state_line + "\n")
        for line in recent_events:
            sys.stdout.write(line + "\n")
        sys.stdout.flush()

    def set_state(message: str, status_len: int) -> int:
        nonlocal state_line
        entry = f"[{_timestamp()}] {message}"
        if in_place_tty:
            state_line = entry
            render_header(full_clear=False)
            return 0
        return _log_event(message, status_len)

    def log_event(message: str, status_len: int) -> int:
        entry = f"[{_timestamp()}] {message}"
        if in_place_tty:
            recent_events.append(entry)
            render_header(full_clear=False)
            return 0
        return _log_event(message, status_len)

    render_header(full_clear=True)

    paused = False
    last_state = ""
    last_status_len = 0
    popup_clicks = 0
    cooldown_until = 0.0
    flash_cooldown_until = 0.0
    peek_prev_hwnd = 0
    peek_game_hwnd = 0
    peek_was_minimized = False
    peek_deadline = 0.0
    ocr_reject_cache: dict[tuple[str, int, int], float] = {}
    ocr_warned = False

    def clear_peek() -> None:
        nonlocal peek_prev_hwnd, peek_game_hwnd, peek_was_minimized, peek_deadline
        peek_prev_hwnd = 0
        peek_game_hwnd = 0
        peek_was_minimized = False
        peek_deadline = 0.0

    def finish_peek(reason_msg: str, cooldown_sec: float) -> None:
        nonlocal last_status_len, flash_cooldown_until
        prev_h = peek_prev_hwnd
        game_h = peek_game_hwnd
        was_min = peek_was_minimized
        clear_peek()
        restore_previous_window(prev_h, game_h, was_min)
        flash_cooldown_until = time.monotonic() + cooldown_sec
        if reason_msg:
            last_status_len = log_event(reason_msg, last_status_len)

    console_keys = ConsoleStopListener()
    console_keys.__enter__()
    try:
        while True:
            try:
                if console_keys.stop_pressed():
                    last_status_len = log_event(theme.dim("Мониторинг остановлен (Q)."), last_status_len)
                    return 0

                if supports_global_pause() and f8.triggered():
                    paused = not paused
                    confirm.reset()
                    clear_peek()
                    if flash_active:
                        flash_monitor.drain_flashes()
                    label = theme.yellow("Пауза включена (F8 для продолжения).") if paused else theme.green("Мониторинг продолжен.")
                    last_status_len = log_event(label, last_status_len)
                    last_state = "paused" if paused else ""

                if paused:
                    if flash_active:
                        flash_monitor.drain_flashes()
                    last_status_len = _update_status_line(
                        "  [ПАУЗА] нажмите F8 для продолжения...",
                        last_status_len,
                    )
                    time.sleep(0.1)
                    continue

                now = time.monotonic()
                if now < cooldown_until:
                    if flash_active:
                        flash_monitor.drain_flashes()
                    left_sec = cooldown_until - now
                    last_status_len = _update_status_line(
                        f"  Пауза после клика: {left_sec:.1f}с",
                        last_status_len,
                    )
                    toggled, should_stop = _sleep_interruptible(min(0.2, left_sec), f8, console_keys)
                    if should_stop:
                        last_status_len = log_event(theme.dim("Мониторинг остановлен (Q)."), last_status_len)
                        return 0
                    if toggled:
                        paused = True
                        confirm.reset()
                        clear_peek()
                        last_status_len = log_event(theme.yellow("Пауза включена (F8 для продолжения)."), last_status_len)
                    continue

                profile, window, state = find_active_game(profiles)
                if state == "waiting" or profile is None or window is None:
                    confirm.reset()
                    clear_peek()
                    popup_clicks = 0
                    if flash_active:
                        flash_monitor.drain_flashes()
                    if last_state != "waiting":
                        exe_hint = ", ".join(exe for p in profiles for exe in p.exe_names)
                        last_status_len = set_state(f"Ожидание запуска игры ({exe_hint})...", last_status_len)
                        last_state = "waiting"
                    toggled, should_stop = _sleep_interruptible(max(0.5, settings.scan_interval_sec), f8, console_keys)
                    if should_stop:
                        last_status_len = log_event(theme.dim("Мониторинг остановлен (Q)."), last_status_len)
                        return 0
                    if toggled:
                        paused = True
                        last_status_len = log_event(theme.yellow("Пауза включена (F8 для продолжения)."), last_status_len)
                    continue

                if state in ("minimized", "unfocused"):
                    confirm.reset()
                    clear_peek()
                    if flash_active:
                        flashed = flash_monitor.drain_flashes()
                        if window.hwnd in flashed and time.monotonic() >= flash_cooldown_until:
                            prev_hwnd = get_foreground_window()
                            if prev_hwnd == window.hwnd:
                                prev_hwnd = 0
                            was_min = state == "minimized"
                            if activate_window(window.hwnd):
                                peek_prev_hwnd = prev_hwnd
                                peek_game_hwnd = window.hwnd
                                peek_was_minimized = was_min
                                peek_deadline = time.monotonic() + 1.8
                                last_status_len = log_event(
                                    theme.cyan(f"Сигнал от {profile.display_name} — проверяю окно..."),
                                    last_status_len,
                                )
                                time.sleep(0.35)
                                continue
                            flash_cooldown_until = time.monotonic() + 8.0
                            last_status_len = log_event(
                                theme.yellow("Не удалось автоматически открыть окно игры (Windows не отдала фокус)."),
                                last_status_len,
                            )

                    state_tag = f"{state}:{profile.key}"
                    if last_state != state_tag:
                        if state == "minimized":
                            hint = "" if flash_active else " Открой окно игры или включи перевод на передний план."
                            msg = f"{profile.display_name} запущена, но свёрнута.{hint}"
                        else:
                            msg = f"{profile.display_name} запущена, но не в фокусе..."
                        last_status_len = set_state(theme.yellow(msg), last_status_len)
                        last_state = state_tag
                    bg_status = "ожидание кнопки..." if flash_active else "ожидание окна..."
                    last_status_len = _update_status_line(
                        f"  [{profile.key.upper()}] {bg_status}",
                        last_status_len,
                    )
                    toggled, should_stop = _sleep_interruptible(max(0.25, min(0.4, settings.scan_interval_sec)), f8, console_keys)
                    if should_stop:
                        last_status_len = log_event(theme.dim("Мониторинг остановлен (Q)."), last_status_len)
                        return 0
                    if toggled:
                        paused = True
                        last_status_len = log_event(theme.yellow("Пауза включена (F8 для продолжения)."), last_status_len)
                    continue

                if flash_active:
                    flash_monitor.drain_flashes()

                in_peek = peek_deadline > 0 and window.hwnd == peek_game_hwnd
                active_tag = f"active:{profile.key}:{window.client_width}x{window.client_height}"
                if last_state != active_tag:
                    last_status_len = set_state(
                        theme.green(f"Активна {profile.display_name} ({window.client_width}x{window.client_height}) — сканирую экран."),
                        last_status_len,
                    )
                    last_state = active_tag

                inspection, frame_bgra, roi_rect = capture_and_inspect(window, profile)

                if inspection is None or frame_bgra is None or roi_rect is None:
                    confirm.reset()
                    if in_peek and time.monotonic() >= peek_deadline:
                        finish_peek(theme.dim("Не удалось захватить окно после сигнала — возвращаю обратно."), 8.0)
                        continue
                    last_status_len = log_event(theme.red("Не удалось захватить область экрана игры."), last_status_len)
                    time.sleep(0.5)
                    continue

                match = inspection.best_match
                if match is None:
                    confirm.reset()
                    popup_clicks = 0
                    if in_peek and time.monotonic() >= peek_deadline:
                        finish_peek(
                            theme.dim("Окно принятия матча не найдено (чат/лобби) — возвращаю предыдущее окно."),
                            8.0,
                        )
                        continue
                    last_status_len = _update_status_line(
                        f"  [{profile.key.upper()}] {window.client_width}x{window.client_height} | ожидание кнопки...",
                        last_status_len,
                    )
                    toggled, should_stop = _sleep_interruptible(settings.scan_interval_sec, f8, console_keys)
                    if should_stop:
                        last_status_len = log_event(theme.dim("Мониторинг остановлен (Q)."), last_status_len)
                        return 0
                    if toggled:
                        paused = True
                        clear_peek()
                        last_status_len = log_event(theme.yellow("Пауза включена (F8 для продолжения)."), last_status_len)
                    continue

                hits = confirm.update(profile.key, match, window.client_width, window.client_height)
                if hits < settings.confirm_frames:
                    last_status_len = _update_status_line(
                        f"  Кандидат {profile.key.upper()} — подтверждение {hits}/{settings.confirm_frames}...",
                        last_status_len,
                    )
                    toggled, should_stop = _sleep_interruptible(settings.scan_interval_sec, f8, console_keys)
                    if should_stop:
                        last_status_len = log_event(theme.dim("Мониторинг остановлен (Q)."), last_status_len)
                        return 0
                    if toggled:
                        paused = True
                        clear_peek()
                        last_status_len = log_event(theme.yellow("Пауза включена (F8 для продолжения)."), last_status_len)
                    continue

                if settings.verify_button_text and ocr_langs:
                    spot_key = (profile.key, match.click_x // 24, match.click_y // 24)
                    now_mono = time.monotonic()
                    if ocr_reject_cache.get(spot_key, 0.0) > now_mono:
                        confirm.reset()
                        if in_peek and time.monotonic() >= peek_deadline:
                            finish_peek(
                                theme.dim("Окно принятия матча не найдено (чат/лобби) — возвращаю предыдущее окно."),
                                8.0,
                            )
                            continue
                        last_status_len = _update_status_line(
                            f"  [{profile.key.upper()}] {window.client_width}x{window.client_height} | ожидание кнопки...",
                            last_status_len,
                        )
                        toggled, should_stop = _sleep_interruptible(settings.scan_interval_sec, f8, console_keys)
                        if should_stop:
                            last_status_len = log_event(theme.dim("Мониторинг остановлен (Q)."), last_status_len)
                            return 0
                        if toggled:
                            paused = True
                            clear_peek()
                            last_status_len = log_event(theme.yellow("Пауза включена (F8 для продолжения)."), last_status_len)
                        continue

                    ocr_res: OcrCheckResult = verify_button_text(
                        frame_bgra,
                        roi_rect[2],
                        roi_rect[3],
                        match.roi_x,
                        match.roi_y,
                        match.width,
                        match.height,
                        keywords=settings.accept_keywords,
                    )
                    if not ocr_res.available:
                        if not ocr_warned:
                            ocr_warned = True
                            last_status_len = log_event(
                                theme.yellow(f"OCR временно недоступен ({ocr_res.error}) — проверяю только по геометрии."),
                                last_status_len,
                            )
                    elif not ocr_res.matched:
                        ocr_reject_cache[spot_key] = time.monotonic() + 2.5
                        confirm.reset()
                        last_status_len = _update_status_line(
                            f"  [{profile.key.upper()}] {window.client_width}x{window.client_height} | ожидание кнопки...",
                            last_status_len,
                        )
                        if in_peek and time.monotonic() >= peek_deadline:
                            finish_peek(
                                theme.dim("Окно принятия матча не найдено — возвращаю предыдущее окно."),
                                8.0,
                            )
                        continue
                    else:
                        ocr_reject_cache.pop(spot_key, None)

                if dry_run:
                    last_status_len = log_event(
                        theme.yellow(
                            f"[DRY-RUN] Найдена кнопка {profile.display_name} "
                            f"(размер {match.width}x{match.height}, заполнение {match.fill_ratio:.0%})."
                        ),
                        last_status_len,
                    )
                    confirm.reset()
                    if in_peek:
                        finish_peek("", 3.0)
                    cooldown_until = time.monotonic() + 3.0
                    continue

                if not settings.click_on_match:
                    if settings.sound_alert:
                        play_match_sound()
                    last_status_len = log_event(
                        theme.bold(
                            theme.green(
                                f"Найдена кнопка {profile.display_name}! (клик выключен — только уведомление)."
                            )
                        ),
                        last_status_len,
                    )
                    confirm.reset()
                    if settings.stop_after_accept:
                        log_event(theme.dim("Игра найдена — закрываю программу."), 0)
                        raise SystemExit(0)
                    if in_peek:
                        # Leave the game visible so the user can accept manually when clicking is disabled.
                        clear_peek()
                        flash_cooldown_until = time.monotonic() + settings.accept_cooldown_sec
                    cooldown_until = time.monotonic() + settings.accept_cooldown_sec
                    continue

                if not is_window_foreground(window.hwnd):
                    confirm.reset()
                    clear_peek()
                    last_status_len = log_event(
                        theme.yellow("Окно игры потеряло фокус перед кликом — отменяю нажатие."),
                        last_status_len,
                    )
                    continue

                last_status_len = log_event(
                    theme.green(f"Найдена кнопка {profile.display_name}!"),
                    last_status_len,
                )
                click_screen(
                    match.click_x,
                    match.click_y,
                    pre_click_delay_sec=settings.pre_click_delay_sec,
                    hold_sec=settings.click_hold_sec,
                    restore_cursor=settings.restore_cursor,
                )
                popup_clicks += 1
                confirm.reset()

                toggled, should_stop = _sleep_interruptible(settings.verify_disappear_sec, f8, console_keys)
                if should_stop:
                    last_status_len = log_event(theme.dim("Мониторинг остановлен (Q)."), last_status_len)
                    return 0
                if toggled:
                    paused = True
                    clear_peek()
                    last_status_len = log_event(theme.yellow("Пауза включена (F8 для продолжения)."), last_status_len)

                # Verify whether the button vanished after clicking.
                still_visible = False
                if is_window_foreground(window.hwnd):
                    verify_inspection, verify_bgra, verify_roi = capture_and_inspect(window, profile)
                    if verify_inspection is not None and verify_inspection.best_match is not None:
                        if settings.verify_button_text and ocr_langs and verify_bgra is not None and verify_roi is not None:
                            vm = verify_inspection.best_match
                            v_ocr = verify_button_text(
                                verify_bgra,
                                verify_roi[2],
                                verify_roi[3],
                                vm.roi_x,
                                vm.roi_y,
                                vm.width,
                                vm.height,
                                keywords=settings.accept_keywords,
                            )
                            still_visible = (not v_ocr.available) or v_ocr.matched
                        else:
                            still_visible = True

                if not still_visible:
                    popup_clicks = 0
                    if settings.sound_alert:
                        play_match_sound()
                    last_status_len = log_event(
                        theme.bold(theme.green("Матч принят!")),
                        last_status_len,
                    )
                    if settings.stop_after_accept:
                        log_event(theme.dim("Матч принят — закрываю программу."), 0)
                        raise SystemExit(0)
                    if in_peek:
                        finish_peek(theme.dim("Возвращаю предыдущее окно."), settings.accept_cooldown_sec)
                    cooldown_until = time.monotonic() + settings.accept_cooldown_sec
                elif popup_clicks >= settings.max_clicks_per_popup:
                    popup_clicks = 0
                    last_status_len = log_event(
                        theme.yellow(
                            f"Кнопка не исчезла после {settings.max_clicks_per_popup} кликов. "
                            f"Пауза {settings.accept_cooldown_sec:.0f}с."
                        ),
                        last_status_len,
                    )
                    if in_peek:
                        finish_peek(theme.dim("Возвращаю предыдущее окно."), settings.accept_cooldown_sec)
                    cooldown_until = time.monotonic() + settings.accept_cooldown_sec
                else:
                    last_status_len = log_event(
                        theme.yellow(
                            f"Кнопка всё ещё видна — повторная попытка ({popup_clicks}/{settings.max_clicks_per_popup})."
                        ),
                        last_status_len,
                    )
            except KeyboardInterrupt:
                last_status_len = log_event(theme.dim("Для остановки переключитесь на консоль и нажмите Q."), last_status_len)
    finally:
        console_keys.__exit__(None, None, None)
        flash_monitor.stop()
