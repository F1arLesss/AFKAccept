"""Interactive console menus, settings editor, and diagnostic mode."""

from __future__ import annotations

from pathlib import Path
import sys

from . import __app_name__, __version__
from .config import AppSettings, DEFAULT_PROFILES, get_profile, save_settings
from .ocr import get_ocr_languages, verify_button_text
from .runner import Theme, capture_and_inspect, clear_screen, run_monitor
from .platform_api import IS_WINDOWS, find_game_windows, get_runtime_warnings


def print_banner(theme: Theme) -> None:
    title = f"  {__app_name__}  v{__version__}  "
    line = "═" * max(44, len(title))
    subtitle = "Внешнее автоподтверждение матчей"
    print()
    print(theme.cyan(f"  ╔{line}╗"))
    print(theme.cyan("  ║") + theme.bold(title.center(len(line))) + theme.cyan("║"))
    print(theme.cyan("  ║") + subtitle.center(len(line)) + theme.cyan("║"))
    print(theme.cyan(f"  ╚{line}╝"))
    print(theme.dim("  Работает только по изображению экрана и кликам мыши."))
    print(theme.dim("  Не читает память игры и не изменяет её файлы."))
    print()


def _prompt(text: str) -> str:
    try:
        return input(text).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return "0"


def run_diagnostics(settings: AppSettings, theme: Theme) -> int:
    """Inspect supported game windows and test button detection without clicking."""
    print()
    print(theme.bold("  === Диагностика окон и захвата экрана ==="))
    for warning in get_runtime_warnings():
        print(theme.yellow(f"  [!] {warning}"))

    ocr_langs = get_ocr_languages() if settings.verify_button_text else []
    if settings.verify_button_text:
        ocr_label = "Windows OCR" if IS_WINDOWS else "Tesseract OCR"
        lang_text = ", ".join(ocr_langs) if ocr_langs else "не найден (работает только геометрия)"
        print(f"  {ocr_label}: {lang_text}")
    else:
        print("  OCR: отключён в настройках")

    any_found = False
    for game_key in DEFAULT_PROFILES:
        profile = get_profile(game_key, settings)
        windows = find_game_windows(profile.exe_names)
        print()
        print(theme.cyan(f"  • {profile.display_name} ({', '.join(profile.exe_names)})"))
        if not windows:
            print(theme.dim("    Статус: процесс не запущен или окно скрыто."))
            continue

        any_found = True
        win = windows[0]
        state_bits = []
        state_bits.append("свёрнуто" if win.is_minimized else "развёрнуто")
        state_bits.append("в фокусе" if win.is_foreground else "не в фокусе")
        print(f"    Окно: {win.title or '(без заголовка)'} | {', '.join(state_bits)}")
        print(f"    Размер клиентской области: {win.client_width}x{win.client_height} (pos {win.client_left}, {win.client_top})")

        if win.is_minimized:
            print(theme.yellow("    Совет: разверните окно игры, чтобы проверить захват кадра."))
            continue

        if not win.is_foreground:
            print(theme.yellow("    Внимание: окно сейчас не в фокусе — BitBlt захватит то, что находится поверх него."))

        inspection, frame_bgra, roi = capture_and_inspect(win, profile)
        if inspection is None or frame_bgra is None or roi is None:
            print(theme.red("    Ошибка захвата области ROI."))
            continue

        print(
            f"    ROI: x={roi[0]}, y={roi[1]}, {roi[2]}x{roi[3]} | "
            f"шаг сканирования: {inspection.step}px | зелёных ячеек: {inspection.total_green_cells}"
        )
        if inspection.best_match is not None:
            m = inspection.best_match
            print(
                theme.green(
                    f"    Кнопка НАЙДЕНА: центр ({m.click_x}, {m.click_y}), "
                    f"{m.width}x{m.height}, заполнение {m.fill_ratio:.0%}, "
                    f"пропорции {m.aspect_ratio}, уверенность {m.confidence:.0f}%."
                )
            )
            if settings.verify_button_text and ocr_langs:
                ocr_res = verify_button_text(
                    frame_bgra, roi[2], roi[3], m.roi_x, m.roi_y, m.width, m.height,
                    keywords=settings.accept_keywords,
                )
                seen = ", ".join(ocr_res.texts) if ocr_res.texts else "(пусто)"
                if ocr_res.available and ocr_res.matched:
                    print(theme.green(f"    OCR подтвердил кнопку: [{seen}] (ключ: {ocr_res.matched_keyword})."))
                elif ocr_res.available:
                    print(theme.yellow(f"    OCR отклонил кнопку: [{seen}] (не похоже на «Принять»/«Accept»)."))
                else:
                    print(theme.yellow(f"    OCR недоступен: {ocr_res.error}"))
        elif inspection.best_rejected is not None:
            r = inspection.best_rejected
            print(
                theme.yellow(
                    f"    Кнопка НЕ подтверждена. Крупнейший блок: {r.width}x{r.height}, "
                    f"центр X={r.center_x_ratio:.1%}, заполнение {r.fill_ratio:.0%}, "
                    f"причина: {r.reject_reason}."
                )
            )
        else:
            print(theme.dim("    Кнопка не обнаружена (если сейчас нет окна «Принять», это нормально)."))

    if not any_found:
        print()
        print(theme.dim("  Подсказка: запустите поддерживаемую игру и повторите диагностику."))

    print()
    return 0


def settings_menu(settings: AppSettings, config_path: Path, theme: Theme) -> tuple[AppSettings, str]:
    """Interactive settings editor persisted to config.json."""
    notice = ""
    while True:
        clear_screen(theme)
        print()
        print(theme.bold("  === Настройки ==="))
        print(f"  [1] Возвращать курсор на место:             {'да' if settings.restore_cursor else 'нет'}")
        print(f"  [2] Звуковой сигнал при принятии:           {'да' if settings.sound_alert else 'нет'}")
        click_label = "да" if settings.click_on_match else ("нет (только звук/лог)" if settings.sound_alert else "нет (только лог)")
        print(f"  [3] Кликать по кнопке «Принять»:            {click_label}")
        print(f"  [4] Закрыть программу после найденной игры: {'да' if settings.stop_after_accept else 'нет'}")
        print(f"  [5] Авторазворот по сигналу и возврат окна: {'да' if settings.auto_focus_on_flash else 'нет'}")
        print("  [6] Сбросить настройки по умолчанию")
        print("  [0] Назад (и сохранить)")
        if notice:
            print()
            print(f"  {notice}")
            notice = ""
        choice = _prompt("\n  Выберите пункт: ")

        if choice == "1":
            settings.restore_cursor = not settings.restore_cursor
        elif choice == "2":
            settings.sound_alert = not settings.sound_alert
        elif choice == "3":
            settings.click_on_match = not settings.click_on_match
        elif choice == "4":
            settings.stop_after_accept = not settings.stop_after_accept
        elif choice == "5":
            settings.auto_focus_on_flash = not settings.auto_focus_on_flash
        elif choice == "6":
            settings = AppSettings()
            notice = theme.yellow("Настройки сброшены к значениям по умолчанию.")
        elif choice == "0":
            try:
                save_settings(settings, config_path)
                return settings, theme.green("Настройки сохранены.")
            except OSError as exc:
                return settings, theme.red(f"Не удалось сохранить настройки: {exc}")
        else:
            notice = theme.yellow("Неизвестный пункт, попробуйте ещё раз.")


def interactive_menu(settings: AppSettings, config_path: Path, theme: Theme, warnings: list[str]) -> int:
    """Main console menu loop."""
    notice = ""
    pending_warnings = list(warnings) + get_runtime_warnings()

    while True:
        clear_screen(theme)
        print_banner(theme)
        if pending_warnings:
            for warning in pending_warnings:
                print(theme.yellow(f"  [!] {warning}"))
            print()
            pending_warnings.clear()

        if notice:
            print(f"  {notice}")
            print()
            notice = ""

        print(theme.bold("  Выберите режим:"))
        print(f"    [1] {DEFAULT_PROFILES['cs2'].display_name}")
        print(f"    [2] {DEFAULT_PROFILES['dota2'].display_name}")
        print("    [3] Настройки")
        print("    [0] Выход")
        choice = _prompt("\n  Ваш выбор: ")

        if choice in ("1", "2"):
            mode = {"1": "cs2", "2": "dota2"}[choice]
            run_monitor(mode=mode, settings=settings, theme=theme, dry_run=False)
        elif choice == "3":
            settings, notice = settings_menu(settings, config_path, theme)
        elif choice == "0":
            print(theme.dim("  До встречи и лёгких каток!\n"))
            return 0
        else:
            notice = theme.yellow("Введите цифру от 0 до 3.")
        sys.stdout.flush()
