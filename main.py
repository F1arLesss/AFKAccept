"""CLI entry point for AFKAccept."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from afkaccept import __app_name__, __version__
from afkaccept.config import DEFAULT_CONFIG_PATH, load_settings
from afkaccept.runner import Theme, run_monitor
from afkaccept.ui import interactive_menu, print_banner, run_diagnostics
from afkaccept.platform_api import IS_WINDOWS, enable_ansi_colors, enable_dpi_awareness, get_runtime_warnings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="afkaccept",
        description="Внешнее автоподтверждение матчей для онлайн-игр (Windows / Linux X11 / macOS).",
    )
    parser.add_argument(
        "--game",
        choices=("cs2", "dota2", "both"),
        help="Сразу запустить мониторинг выбранной игры без меню.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Находить кнопку «Принять», но не кликать по ней.",
    )
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="Проверить окна поддерживаемых игр и попытку детекции кнопки без клика.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help="Путь к JSON-файлу настроек (по умолчанию: config.json).",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Отключить цветной вывод в консоли.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{__app_name__} {__version__}",
    )
    return parser


def _should_use_color(no_color_flag: bool) -> bool:
    if no_color_flag or os.environ.get("NO_COLOR"):
        return False
    return enable_ansi_colors()


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if IS_WINDOWS:
        enable_dpi_awareness()

    theme = Theme(enabled=_should_use_color(args.no_color))
    settings, warnings = load_settings(args.config)

    if args.diagnose:
        print_banner(theme)
        for warning in warnings:
            print(theme.yellow(f"  [!] {warning}"))
        return run_diagnostics(settings=settings, theme=theme)

    if args.game:
        print_banner(theme)
        for warning in warnings + get_runtime_warnings():
            print(theme.yellow(f"  [!] {warning}"))
        return run_monitor(mode=args.game, settings=settings, theme=theme, dry_run=args.dry_run)

    return interactive_menu(settings=settings, config_path=args.config, theme=theme, warnings=warnings)


if __name__ == "__main__":
    exit_code = 0
    try:
        exit_code = main()
    except Exception as exc:  # pragma: no cover - user-friendly fatal guard
        print(f"\nНеожиданная ошибка: {exc}", file=sys.stderr)
        exit_code = 1
        if sys.stdin.isatty():
            try:
                input("\nНажмите Enter, чтобы закрыть окно...")
            except (EOFError, KeyboardInterrupt):
                pass
    raise SystemExit(exit_code)
