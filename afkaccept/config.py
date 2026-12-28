"""Configuration models, built-in game profiles, and JSON persistence."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path("config.json")
DEFAULT_ACCEPT_KEYWORDS: tuple[str, ...] = (
    # Russian / English / Ukrainian / Bulgarian
    "ПРИНЯТЬ",
    "ГОТОВ",
    "ACCEPT",
    "READY",
    "ПРИЙНЯТИ",
    "ПРИЕМИ",
    "ПРИЕМАНЕ",
    # Simplified & Traditional Chinese / Korean / Japanese / Thai / Vietnamese
    "接受",
    "수락",
    "受諾",
    "承諾",
    "承認",
    "受け入れる",
    "ยอมรับ",
    "CHẤP NHẬN",
    # German / French / Spanish (incl. LatAm) / Portuguese (incl. BR) / Italian / Dutch
    "ANNEHMEN",
    "AKZEPTIEREN",
    "ACCEPTER",
    "ACEPTAR",
    "ACEITAR",
    "ACCETTA",
    "ACCEPTEREN",
    # Polish / Turkish / Czech / Swedish / Finnish / Norwegian / Greek / Hungarian / Romanian
    "AKCEPTUJ",
    "ZAAKCEPTUJ",
    "KABUL",
    "PŘIJMOUT",
    "ACCEPTERA",
    "HYVÄKSY",
    "GODTA",
    "ΑΠΟΔΟΧΗ",
    "ELFOGAD",
    "ACCEPTĂ",
    # Indonesian / Malay
    "TERIMA",
    "SIAP",
)


@dataclass
class GameProfile:
    """Detection and window-matching parameters for a single game."""

    key: str
    display_name: str
    exe_names: tuple[str, ...]
    window_titles: tuple[str, ...]
    # Normalized ROI inside the game client area: (x_min, y_min, x_max, y_max).
    roi: tuple[float, float, float, float]
    # Fast RGB pre-filter before converting matching pixels to HSV.
    min_g: int
    min_rg_diff: int
    min_gb_diff: int
    # HSV thresholds (H in [0, 360], S and V in [0.0, 1.0]).
    hue_min: float
    hue_max: float
    min_sat: float
    min_val: float
    # Geometric constraints relative to client width/height.
    min_w_ratio: float
    max_w_ratio: float
    min_h_ratio: float
    max_h_ratio: float
    min_aspect: float
    max_aspect: float
    center_x_min: float
    center_x_max: float
    min_fill_ratio: float
    # Rectangular UI-button shape validation to ignore green characters/backgrounds.
    min_edge_coverage: float = 0.52
    min_corner_coverage: float = 0.45
    max_outside_ratio: float = 0.28
    # Merge nearby green blobs split by button text or gradients (in sample cells).
    merge_gap_x: int = 3
    merge_gap_y: int = 2
    min_green_pixels: int = 35


@dataclass
class AppSettings:
    """User-configurable runtime behavior."""

    # Seconds between consecutive screen captures (0.10 - 5.0).
    scan_interval_sec: float = 0.35
    # Number of consecutive frames the button must stay visible before acting (1 - 10).
    confirm_frames: int = 2
    # Cooldown in seconds after accepting a match or notifying without clicking (1.0 - 60.0).
    accept_cooldown_sec: float = 6.0
    # Left mouse button hold duration in seconds during a click (0.01 - 0.50).
    click_hold_sec: float = 0.06
    # Delay in seconds after moving the cursor before pressing left button (0.0 - 0.50).
    pre_click_delay_sec: float = 0.05
    # Return the mouse cursor back to its previous position after clicking.
    restore_cursor: bool = True
    # Play a short beep when a match is found/accepted.
    sound_alert: bool = True
    # Click the Accept button automatically; when false, only notify (sound/log).
    click_on_match: bool = True
    # Close the whole program immediately after the first match is found/accepted.
    stop_after_accept: bool = False
    # Briefly focus a minimized/unfocused game when Windows reports a taskbar flash, then restore the previous window.
    auto_focus_on_flash: bool = True
    # Seconds to wait after clicking before checking if the button disappeared (0.4 - 10.0).
    verify_disappear_sec: float = 1.6
    # Maximum retry clicks on the same popup before entering cooldown (1 - 10).
    max_clicks_per_popup: int = 3
    # Verify button text with built-in Windows OCR to avoid false clicks on shop/menu buttons.
    verify_button_text: bool = True
    # Allowed localized Accept button keywords matched by Windows OCR.
    accept_keywords: list[str] = field(default_factory=lambda: list(DEFAULT_ACCEPT_KEYWORDS))
    # Optional per-game GameProfile field overrides keyed by game profile key (e.g. "cs2", "dota2").
    profile_overrides: dict[str, dict[str, Any]] = field(default_factory=dict)


DEFAULT_PROFILES: dict[str, GameProfile] = {
    "cs2": GameProfile(
        key="cs2",
        display_name="Counter-Strike 2",
        exe_names=("cs2.exe", "cs2", "cs2_linux64"),
        window_titles=("Counter-Strike 2",),
        roi=(0.24, 0.28, 0.76, 0.82),
        min_g=105,
        min_rg_diff=24,
        min_gb_diff=16,
        hue_min=98.0,
        hue_max=158.0,
        min_sat=0.26,
        min_val=0.38,
        min_w_ratio=0.04,
        max_w_ratio=0.45,
        min_h_ratio=0.025,
        max_h_ratio=0.17,
        min_aspect=1.65,
        max_aspect=7.2,
        center_x_min=0.40,
        center_x_max=0.60,
        min_fill_ratio=0.50,
        min_edge_coverage=0.55,
        min_corner_coverage=0.50,
        max_outside_ratio=0.28,
        merge_gap_x=1,
        merge_gap_y=1,
        min_green_pixels=35,
    ),
    "dota2": GameProfile(
        key="dota2",
        display_name="Dota 2",
        exe_names=("dota2.exe", "dota2", "dota2_osx"),
        window_titles=("Dota 2",),
        roi=(0.24, 0.28, 0.76, 0.80),
        min_g=58,
        min_rg_diff=14,
        min_gb_diff=5,
        hue_min=106.0,
        hue_max=168.0,
        min_sat=0.16,
        min_val=0.22,
        min_w_ratio=0.04,
        max_w_ratio=0.42,
        min_h_ratio=0.022,
        max_h_ratio=0.16,
        min_aspect=2.1,
        max_aspect=6.8,
        center_x_min=0.40,
        center_x_max=0.60,
        min_fill_ratio=0.45,
        min_edge_coverage=0.52,
        min_corner_coverage=0.45,
        max_outside_ratio=0.28,
        merge_gap_x=0,
        merge_gap_y=1,
        min_green_pixels=35,
    ),
}

_FLOAT_FIELDS = {
    "scan_interval_sec": (0.10, 5.0),
    "accept_cooldown_sec": (1.0, 60.0),
    "click_hold_sec": (0.01, 0.50),
    "pre_click_delay_sec": (0.0, 0.50),
    "verify_disappear_sec": (0.4, 10.0),
}
_INT_FIELDS = {
    "confirm_frames": (1, 10),
    "max_clicks_per_popup": (1, 10),
}
_BOOL_FIELDS = (
    "restore_cursor",
    "sound_alert",
    "click_on_match",
    "stop_after_accept",
    "auto_focus_on_flash",
    "verify_button_text",
)
_PROFILE_NUMERIC_RANGES: dict[str, tuple[float, float]] = {
    "min_g": (0, 255),
    "min_rg_diff": (0, 255),
    "min_gb_diff": (0, 255),
    "hue_min": (0.0, 360.0),
    "hue_max": (0.0, 360.0),
    "min_sat": (0.0, 1.0),
    "min_val": (0.0, 1.0),
    "min_w_ratio": (0.01, 0.9),
    "max_w_ratio": (0.02, 1.0),
    "min_h_ratio": (0.005, 0.9),
    "max_h_ratio": (0.01, 1.0),
    "min_aspect": (0.5, 20.0),
    "max_aspect": (0.5, 25.0),
    "center_x_min": (0.0, 1.0),
    "center_x_max": (0.0, 1.0),
    "min_fill_ratio": (0.05, 1.0),
    "min_edge_coverage": (0.0, 1.0),
    "min_corner_coverage": (0.0, 1.0),
    "max_outside_ratio": (0.0, 1.0),
    "merge_gap_x": (0, 20),
    "merge_gap_y": (0, 20),
    "min_green_pixels": (1, 10000),
}
_PROFILE_INT_KEYS = {"min_g", "min_rg_diff", "min_gb_diff", "merge_gap_x", "merge_gap_y", "min_green_pixels"}


def _clamp_number(value: Any, low: float, high: float, as_int: bool) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    clamped = max(low, min(high, float(value)))
    return int(round(clamped)) if as_int else clamped


def _validate_roi(value: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    parsed: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        parsed.append(max(0.0, min(1.0, float(item))))
    x0, y0, x1, y1 = parsed
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


def get_profile(game_key: str, settings: AppSettings | None = None) -> GameProfile:
    """Return a copy of the game profile with any validated user overrides applied."""
    base = DEFAULT_PROFILES[game_key]
    if settings is None:
        return base
    overrides = settings.profile_overrides.get(game_key)
    if not isinstance(overrides, dict) or not overrides:
        return base

    data = asdict(base)
    for field_name, raw_value in overrides.items():
        if field_name == "roi":
            roi = _validate_roi(raw_value)
            if roi is not None:
                data["roi"] = roi
        elif field_name in _PROFILE_NUMERIC_RANGES:
            low, high = _PROFILE_NUMERIC_RANGES[field_name]
            coerced = _clamp_number(raw_value, low, high, field_name in _PROFILE_INT_KEYS)
            if coerced is not None:
                data[field_name] = coerced

    # Ensure paired bounds stay valid after partial overrides.
    if data["hue_min"] > data["hue_max"]:
        data["hue_min"], data["hue_max"] = base.hue_min, base.hue_max
    if data["min_w_ratio"] > data["max_w_ratio"]:
        data["min_w_ratio"], data["max_w_ratio"] = base.min_w_ratio, base.max_w_ratio
    if data["min_h_ratio"] > data["max_h_ratio"]:
        data["min_h_ratio"], data["max_h_ratio"] = base.min_h_ratio, base.max_h_ratio
    if data["min_aspect"] > data["max_aspect"]:
        data["min_aspect"], data["max_aspect"] = base.min_aspect, base.max_aspect
    if data["center_x_min"] > data["center_x_max"]:
        data["center_x_min"], data["center_x_max"] = base.center_x_min, base.center_x_max

    return GameProfile(**data)


def _strip_json_comments(text: str) -> str:
    """Remove // line comments outside JSON string literals."""
    out: list[str] = []
    in_string = False
    escaped = False
    i = 0
    length = len(text)
    while i < length:
        ch = text[i]
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            i += 1
        elif ch == '"':
            in_string = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < length and text[i + 1] == "/":
            while i < length and text[i] != "\n":
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def load_settings(path: Path = DEFAULT_CONFIG_PATH) -> tuple[AppSettings, list[str]]:
    """Load settings from JSON (also supports // comments), returning (settings, warnings)."""
    settings = AppSettings()
    warnings: list[str] = []

    if not path.exists():
        return settings, warnings

    try:
        raw = json.loads(_strip_json_comments(path.read_text(encoding="utf-8")))
    except OSError as exc:
        warnings.append(f"Не удалось прочитать {path}: {exc}. Использую настройки по умолчанию.")
        return settings, warnings
    except json.JSONDecodeError as exc:
        warnings.append(f"Ошибка JSON в {path} (строка {exc.lineno}): {exc.msg}. Использую настройки по умолчанию.")
        return settings, warnings

    if not isinstance(raw, dict):
        warnings.append(f"Файл {path} должен содержать JSON-объект. Использую настройки по умолчанию.")
        return settings, warnings

    for key, (low, high) in _FLOAT_FIELDS.items():
        if key in raw:
            val = _clamp_number(raw[key], low, high, as_int=False)
            if val is None:
                warnings.append(f"Некорректное значение '{key}' в {path}, оставляю {getattr(settings, key)}.")
            else:
                setattr(settings, key, float(val))

    for key, (low, high) in _INT_FIELDS.items():
        if key in raw:
            val = _clamp_number(raw[key], low, high, as_int=True)
            if val is None:
                warnings.append(f"Некорректное значение '{key}' в {path}, оставляю {getattr(settings, key)}.")
            else:
                setattr(settings, key, int(val))

    for key in _BOOL_FIELDS:
        if key in raw:
            if isinstance(raw[key], bool):
                setattr(settings, key, raw[key])
            else:
                warnings.append(f"Некорректное булево значение '{key}' в {path}, оставляю {getattr(settings, key)}.")

    if "accept_keywords" in raw:
        kw_raw = raw["accept_keywords"]
        if isinstance(kw_raw, list) and all(isinstance(x, str) and x.strip() for x in kw_raw) and kw_raw:
            settings.accept_keywords = [x.strip() for x in kw_raw]
        else:
            warnings.append(f"Некорректный список 'accept_keywords' в {path}, оставляю значения по умолчанию.")

    overrides = raw.get("profile_overrides")
    if isinstance(overrides, dict):
        clean_overrides: dict[str, dict[str, Any]] = {}
        for game_key, values in overrides.items():
            if game_key not in DEFAULT_PROFILES:
                warnings.append(f"Неизвестная игра '{game_key}' в profile_overrides — пропущено.")
                continue
            if not isinstance(values, dict):
                warnings.append(f"profile_overrides.{game_key} должен быть объектом — пропущено.")
                continue
            clean_overrides[game_key] = values
        settings.profile_overrides = clean_overrides
    elif "profile_overrides" in raw:
        warnings.append(f"Некорректный формат 'profile_overrides' в {path} — пропущено.")

    return settings, warnings


def save_settings(settings: AppSettings, path: Path = DEFAULT_CONFIG_PATH) -> None:
    """Write settings to disk as readable UTF-8 JSON."""
    payload = asdict(settings)
    if not payload.get("profile_overrides"):
        payload["profile_overrides"] = {}
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(path)
