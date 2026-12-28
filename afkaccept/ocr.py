"""Zero-dependency button text verification via built-in Windows 10/11 OCR."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unicodedata

from .config import DEFAULT_ACCEPT_KEYWORDS
from .winapi import IS_WINDOWS

# Supported OCR language tag prefixes (in priority order).
_SUPPORTED_LANG_PREFIXES: tuple[str, ...] = (
    "ru",
    "en",
    "zh",
    "ko",
    "ja",
    "de",
    "fr",
    "es",
    "pt",
    "uk",
    "pl",
    "tr",
    "it",
    "cs",
    "sv",
    "fi",
    "da",
    "nb",
    "nn",
    "no",
    "nl",
    "el",
    "hu",
    "ro",
    "bg",
    "th",
    "vi",
    "id",
    "ms",
)

# Map visually identical Cyrillic/Greek letters to Latin for cross-alphabet OCR resilience.
_HOMOGLYPHS = str.maketrans(
    {
        "А": "A",
        "В": "B",
        "С": "C",
        "Е": "E",
        "Н": "H",
        "К": "K",
        "М": "M",
        "О": "O",
        "Р": "P",
        "Т": "T",
        "Х": "X",
        "У": "Y",
        "І": "I",
        "Ї": "I",
        "Ё": "E",
        "Α": "A",
        "Β": "B",
        "Ε": "E",
        "Ζ": "Z",
        "Η": "H",
        "Ι": "I",
        "Κ": "K",
        "Μ": "M",
        "Ν": "N",
        "Ο": "O",
        "Ρ": "P",
        "Τ": "T",
        "Χ": "X",
    }
)

_PS_LIST_LANGS = (
    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
    "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
    "$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]; "
    "[Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | "
    "ForEach-Object { $_.LanguageTag }"
)

_PS_OCR_SCRIPT = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$imgPath = $env:AFKACCEPT_OCR_IMAGE
$langCsv = $env:AFKACCEPT_OCR_LANGS
if (-not $imgPath -or -not (Test-Path -LiteralPath $imgPath)) { exit 2 }
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($op, $t) {
    $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op))
    $task.Wait(-1) | Out-Null
    $task.Result
}
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
$sf = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($imgPath)) ([Windows.Storage.StorageFile])
$stream = Await ($sf.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
try {
    $dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $langs = @($langCsv -split ',' | Where-Object { $_ -ne '' })
    foreach ($tag in $langs) {
        $lang = New-Object Windows.Globalization.Language($tag)
        $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
        if ($null -eq $eng) { continue }
        $res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
        if ($res.Text) {
            Write-Output ($tag + '|' + ($res.Text -replace '[\r\n]+', ' '))
        }
    }
} finally {
    $stream.Dispose()
}
"""

_CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
_CACHED_LANGS: list[str] | None = None


@dataclass(frozen=True)
class OcrCheckResult:
    """Outcome of running Windows OCR on a candidate button crop."""

    available: bool
    matched: bool
    matched_keyword: str
    texts: tuple[str, ...]
    error: str = ""


def _normalize_text(value: str) -> str:
    # Decompose diacritics so Latin/Greek/Vietnamese/Cyrillic accents match cleanly.
    decomposed = unicodedata.normalize("NFKD", value)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    upper = stripped.upper().translate(_HOMOGLYPHS)
    return "".join(ch for ch in upper if ch.isalnum())


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if abs(len(a) - len(b)) > 2:
        return 3
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i] + [0] * len(b)
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr[j] = min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[-1]


def match_accept_keyword(texts: tuple[str, ...] | list[str], keywords: tuple[str, ...] | list[str]) -> str | None:
    """Return the matched keyword if any OCR reading matches an accept label."""
    norm_keywords = [(kw, _normalize_text(kw)) for kw in keywords if _normalize_text(kw)]
    if not norm_keywords:
        return None

    for raw_text in texts:
        # Check both whole phrase (collapsed) and individual whitespace-delimited tokens.
        parts = [raw_text, *raw_text.split()]
        seen_norm: set[str] = set()
        for part in parts:
            norm = _normalize_text(part)
            if not norm or norm in seen_norm:
                continue
            seen_norm.add(norm)
            for orig_kw, kw_norm in norm_keywords:
                if kw_norm in norm:
                    return orig_kw
                # Allow 1-character OCR typo only on longer words like ACCEPT/ПРИНЯТЬ.
                if len(kw_norm) >= 6 and abs(len(norm) - len(kw_norm)) <= 1 and _levenshtein(norm, kw_norm) <= 1:
                    return orig_kw
    return None


def _prioritize_languages(available: list[str]) -> list[str]:
    """Keep all installed Windows OCR languages matching supported game locales."""
    ordered: list[str] = []
    for prefix in _SUPPORTED_LANG_PREFIXES:
        for tag in available:
            tag_low = tag.lower()
            if (tag_low == prefix or tag_low.startswith(prefix + "-")) and tag not in ordered:
                ordered.append(tag)
    if not ordered:
        return available[:2]
    return ordered


# Supported Tesseract language codes corresponding to supported game locales.
_TESSERACT_LANG_CODES: tuple[str, ...] = (
    "rus",
    "eng",
    "chi_sim",
    "chi_tra",
    "kor",
    "jpn",
    "deu",
    "fra",
    "spa",
    "por",
    "ukr",
    "pol",
    "tur",
    "ita",
    "ces",
    "swe",
    "fin",
    "dan",
    "nor",
    "nld",
    "ell",
    "hun",
    "ron",
    "bul",
    "tha",
    "vie",
    "ind",
    "msa",
)


def _get_tesseract_languages() -> list[str]:
    if not shutil.which("tesseract"):
        return []
    try:
        proc = subprocess.run(
            ["tesseract", "--list-langs"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5.0,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0:
        return []
    available = {line.strip() for line in proc.stdout.splitlines()[1:] if line.strip() and line.strip() != "osd"}
    ordered = [code for code in _TESSERACT_LANG_CODES if code in available]
    return ordered if ordered else sorted(available)[:3]


def get_ocr_languages(force_refresh: bool = False) -> list[str]:
    """Return prioritized OCR languages (Windows OCR on Windows, Tesseract on Linux/macOS)."""
    global _CACHED_LANGS
    if _CACHED_LANGS is not None and not force_refresh:
        return list(_CACHED_LANGS)

    if not IS_WINDOWS:
        _CACHED_LANGS = _get_tesseract_languages()
        return list(_CACHED_LANGS)

    try:
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS_LIST_LANGS],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5.0,
            creationflags=_CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        _CACHED_LANGS = []
        return []

    if proc.returncode != 0:
        _CACHED_LANGS = []
        return []

    langs = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    _CACHED_LANGS = _prioritize_languages(langs)
    return list(_CACHED_LANGS)


def _write_upscaled_crop_bmp(
    path: Path,
    bgra: bytes,
    src_w: int,
    src_h: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    scale: int = 2,
) -> None:
    """Crop a BGRA ROI sub-rect and save a 24-bit upscaled BMP for Windows OCR."""
    cx0 = max(0, x0)
    cy0 = max(0, y0)
    cx1 = min(src_w, x1)
    cy1 = min(src_h, y1)
    cw = max(1, cx1 - cx0)
    ch = max(1, cy1 - cy0)
    out_w = cw * scale
    out_h = ch * scale
    stride_bgr = (out_w * 3 + 3) & ~3
    pixels = bytearray(stride_bgr * out_h)

    for sy in range(ch):
        src_row = (cy0 + sy) * src_w * 4
        # Build one scaled scanline in BGR, then copy vertically `scale` times.
        line = bytearray(stride_bgr)
        for sx in range(cw):
            si = src_row + (cx0 + sx) * 4
            b, g, r = bgra[si], bgra[si + 1], bgra[si + 2]
            base = sx * scale * 3
            for k in range(scale):
                di = base + k * 3
                line[di] = b
                line[di + 1] = g
                line[di + 2] = r
        for ky in range(scale):
            oy = sy * scale + ky
            dst_row = (out_h - 1 - oy) * stride_bgr
            pixels[dst_row : dst_row + stride_bgr] = line

    pixel_offset = 54
    file_size = pixel_offset + len(pixels)
    file_header = struct.pack("<2sIHHI", b"BM", file_size, 0, 0, pixel_offset)
    dib_header = struct.pack(
        "<IIIHHIIIIII",
        40,
        out_w,
        out_h,
        1,
        24,
        0,
        len(pixels),
        2835,
        2835,
        0,
        0,
    )
    path.write_bytes(file_header + dib_header + pixels)


def verify_button_text(
    bgra: bytes,
    roi_w: int,
    roi_h: int,
    box_x: int,
    box_y: int,
    box_w: int,
    box_h: int,
    keywords: tuple[str, ...] | list[str] = DEFAULT_ACCEPT_KEYWORDS,
    padding: int = 2,
) -> OcrCheckResult:
    """Run OCR (Windows OCR on Windows, Tesseract on Linux/macOS) on a candidate button crop."""
    langs = get_ocr_languages()
    if not langs:
        hint = "языковые пакеты Windows OCR не найдены" if IS_WINDOWS else "tesseract не найден (опционально)"
        return OcrCheckResult(available=False, matched=False, matched_keyword="", texts=(), error=hint)

    tmp_path: Path | None = None
    try:
        fd, raw_path = tempfile.mkstemp(prefix="afkaccept_ocr_", suffix=".bmp")
        os.close(fd)
        tmp_path = Path(raw_path)
        # Upscale only small buttons; larger crops read more reliably at native 1x.
        ocr_scale = 2 if box_h < 60 else 1
        _write_upscaled_crop_bmp(
            tmp_path,
            bgra,
            roi_w,
            roi_h,
            box_x - padding,
            box_y - padding,
            box_x + box_w + padding,
            box_y + box_h + padding,
            scale=ocr_scale,
        )

        if not IS_WINDOWS:
            proc = subprocess.run(
                ["tesseract", str(tmp_path), "stdout", "-l", "+".join(langs), "--psm", "7"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=6.0,
            )
            if proc.returncode != 0:
                err = (proc.stderr or "").strip().splitlines()
                return OcrCheckResult(
                    available=False,
                    matched=False,
                    matched_keyword="",
                    texts=(),
                    error=err[0] if err else f"tesseract exit {proc.returncode}",
                )
            texts = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
            matched_kw = match_accept_keyword(texts, keywords)
            return OcrCheckResult(
                available=True,
                matched=(matched_kw is not None),
                matched_keyword=(matched_kw or ""),
                texts=tuple(texts),
            )

        env = os.environ.copy()
        env["AFKACCEPT_OCR_IMAGE"] = str(tmp_path)
        env["AFKACCEPT_OCR_LANGS"] = ",".join(langs)

        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _PS_OCR_SCRIPT],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6.0,
            env=env,
            creationflags=_CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            err = (proc.stderr or "").strip().splitlines()
            return OcrCheckResult(
                available=False,
                matched=False,
                matched_keyword="",
                texts=(),
                error=err[0] if err else f"powershell exit {proc.returncode}",
            )

        texts: list[str] = []
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            if "|" in line:
                _, text = line.split("|", 1)
                text = text.strip()
            else:
                text = line
            if text:
                texts.append(text)

        matched_kw = match_accept_keyword(texts, keywords)
        return OcrCheckResult(
            available=True,
            matched=(matched_kw is not None),
            matched_keyword=(matched_kw or ""),
            texts=tuple(texts),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return OcrCheckResult(available=False, matched=False, matched_keyword="", texts=(), error=str(exc))
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
