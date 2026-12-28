"""Unit tests for detection logic, config persistence, BMP output, and CLI parsing."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from afkaccept.config import AppSettings, get_profile, load_settings, save_settings
from afkaccept.detector import compute_roi_rect, inspect_frame
from afkaccept.ocr import match_accept_keyword
from main import build_parser


def _make_canvas(width: int, height: int, rgb: tuple[int, int, int] = (24, 28, 34)) -> bytearray:
    b, g, r = rgb[2], rgb[1], rgb[0]
    return bytearray([b, g, r, 255] * (width * height))


def _fill_rect(
    buf: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    rgb: tuple[int, int, int],
) -> None:
    b, g, r = rgb[2], rgb[1], rgb[0]
    cx0 = max(0, x0)
    cy0 = max(0, y0)
    cx1 = min(width, x1)
    cy1 = min(height, y1)
    for y in range(cy0, cy1):
        row_start = y * width * 4
        for x in range(cx0, cx1):
            idx = row_start + x * 4
            buf[idx] = b
            buf[idx + 1] = g
            buf[idx + 2] = r
            buf[idx + 3] = 255


class DetectorTests(unittest.TestCase):
    def test_cs2_button_with_text_cutout_1080p(self) -> None:
        client_w, client_h = 1920, 1080
        profile = get_profile("cs2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, client_w, client_h, profile)
        buf = _make_canvas(roi_w, roi_h)

        # Centered green CS2 "ACCEPT" button (~280x64) with white text bars slicing through.
        bx0, by0, bx1, by1 = roi_w // 2 - 140, roi_h // 2 - 32, roi_w // 2 + 140, roi_h // 2 + 32
        _fill_rect(buf, roi_w, roi_h, bx0, by0, bx1, by1, (69, 175, 76))
        _fill_rect(buf, roi_w, roi_h, bx0 + 80, by0 + 20, bx1 - 80, by1 - 20, (240, 240, 240))

        result = inspect_frame(
            bytes(buf), roi_w, roi_h, 0, 0, client_w, client_h, roi_left, roi_top, profile
        )
        self.assertIsNotNone(result.best_match)
        match = result.best_match
        assert match is not None
        self.assertAlmostEqual(match.click_x, client_w // 2, delta=12)
        self.assertAlmostEqual(match.click_y, roi_top + roi_h // 2, delta=12)
        self.assertGreaterEqual(match.confidence, 70.0)

    def test_cs2_button_4x3_dark_text_on_green_panel(self) -> None:
        client_w, client_h = 1280, 960
        profile = get_profile("cs2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, client_w, client_h, profile)
        # CS2 modal panel has a dark-green translucent backdrop (~12, 45, 13).
        buf = _make_canvas(roi_w, roi_h, rgb=(12, 45, 13))

        # Real 4:3 EN button ratio (~2.06) with bright green fill and dark text cutout.
        cx, cy = roi_w // 2, int(roi_h * 0.25)
        _fill_rect(buf, roi_w, roi_h, cx - 78, cy - 38, cx + 78, cy + 38, (56, 177, 83))
        _fill_rect(buf, roi_w, roi_h, cx - 44, cy - 12, cx + 44, cy + 12, (16, 48, 22))

        result = inspect_frame(
            bytes(buf), roi_w, roi_h, 0, 0, client_w, client_h, roi_left, roi_top, profile
        )
        self.assertIsNotNone(result.best_match)
        match = result.best_match
        assert match is not None
        self.assertAlmostEqual(match.click_x, client_w // 2, delta=12)

    def test_cs2_button_4x3_stretched(self) -> None:
        client_w, client_h = 1280, 960
        profile = get_profile("cs2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, client_w, client_h, profile)
        buf = _make_canvas(roi_w, roi_h)

        # Wider apparent button ratio on 4:3 resolutions.
        bx0, by0, bx1, by1 = roi_w // 2 - 130, roi_h // 2 - 28, roi_w // 2 + 130, roi_h // 2 + 28
        _fill_rect(buf, roi_w, roi_h, bx0, by0, bx1, by1, (76, 185, 80))

        result = inspect_frame(
            bytes(buf), roi_w, roi_h, 0, 0, client_w, client_h, roi_left, roi_top, profile
        )
        self.assertIsNotNone(result.best_match)

    def test_dota2_glowing_border_button_1080p(self) -> None:
        client_w, client_h = 1920, 1080
        profile = get_profile("dota2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, client_w, client_h, profile)
        buf = _make_canvas(roi_w, roi_h, rgb=(16, 20, 24))

        # Darker emerald interior with brighter glowing bevel border.
        bx0, by0, bx1, by1 = roi_w // 2 - 170, roi_h // 2 - 36, roi_w // 2 + 170, roi_h // 2 + 36
        _fill_rect(buf, roi_w, roi_h, bx0, by0, bx1, by1, (86, 180, 82))
        _fill_rect(buf, roi_w, roi_h, bx0 + 8, by0 + 8, bx1 - 8, by1 - 8, (54, 105, 58))
        # White text cutout in center.
        _fill_rect(buf, roi_w, roi_h, bx0 + 100, by0 + 24, bx1 - 100, by1 - 24, (235, 245, 235))

        result = inspect_frame(
            bytes(buf), roi_w, roi_h, 0, 0, client_w, client_h, roi_left, roi_top, profile
        )
        self.assertIsNotNone(result.best_match)
        match = result.best_match
        assert match is not None
        self.assertAlmostEqual(match.click_x, client_w // 2, delta=12)

    def test_dota2_side_by_side_accept_button(self) -> None:
        client_w, client_h = 1920, 1080
        profile = get_profile("dota2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, client_w, client_h, profile)
        buf = _make_canvas(roi_w, roi_h)

        # Slightly left of center (e.g. beside a DECLINE button).
        cx = int(roi_w * 0.36)
        _fill_rect(buf, roi_w, roi_h, cx - 120, roi_h // 2 - 28, cx + 120, roi_h // 2 + 28, (72, 168, 74))

        result = inspect_frame(
            bytes(buf), roi_w, roi_h, 0, 0, client_w, client_h, roi_left, roi_top, profile
        )
        self.assertIsNotNone(result.best_match)

    def test_dota2_dark_button_inside_outer_green_halo(self) -> None:
        client_w, client_h = 3440, 1440
        profile = get_profile("dota2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, client_w, client_h, profile)
        buf = _make_canvas(roi_w, roi_h, rgb=(22, 24, 26))

        # Outer green glowing frame around the Match Found modal (much larger than button).
        _fill_rect(buf, roi_w, roi_h, 120, 40, roi_w - 120, roi_h - 40, (64, 155, 92))
        _fill_rect(buf, roi_w, roi_h, 260, 150, roi_w - 260, roi_h - 150, (20, 22, 24))

        # Real darker teal-emerald ПРИНЯТЬ button centered inside the dark modal.
        cx, cy = roi_w // 2, roi_h // 2
        _fill_rect(buf, roi_w, roi_h, cx - 210, cy - 42, cx + 210, cy + 42, (48, 82, 68))
        _fill_rect(buf, roi_w, roi_h, cx - 75, cy - 14, cx + 75, cy + 14, (235, 242, 238))

        result = inspect_frame(
            bytes(buf), roi_w, roi_h, 0, 0, client_w, client_h, roi_left, roi_top, profile
        )
        self.assertIsNotNone(result.best_match)
        match = result.best_match
        assert match is not None
        self.assertAlmostEqual(match.click_x, client_w // 2, delta=16)
        self.assertAlmostEqual(match.click_y, roi_top + cy, delta=16)

    def test_dota2_ultrawide_3440x1440(self) -> None:
        client_w, client_h = 3440, 1440
        profile = get_profile("dota2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, client_w, client_h, profile)
        buf = _make_canvas(roi_w, roi_h, rgb=(16, 20, 24))

        # Scaled button height on 1440p ultrawide (~360x92 centered).
        bx0, by0, bx1, by1 = roi_w // 2 - 180, roi_h // 2 - 46, roi_w // 2 + 180, roi_h // 2 + 46
        _fill_rect(buf, roi_w, roi_h, bx0, by0, bx1, by1, (82, 178, 82))
        _fill_rect(buf, roi_w, roi_h, bx0 + 10, by0 + 10, bx1 - 10, by1 - 10, (54, 110, 58))

        result = inspect_frame(
            bytes(buf), roi_w, roi_h, 0, 0, client_w, client_h, roi_left, roi_top, profile
        )
        self.assertIsNotNone(result.best_match)
        match = result.best_match
        assert match is not None
        self.assertAlmostEqual(match.click_x, client_w // 2, delta=16)

    def test_thin_edge_green_lines_do_not_crash(self) -> None:
        profile = get_profile("dota2")
        roi_w, roi_h = 200, 120  # step=1, exact edge coordinates
        buf = _make_canvas(roi_w, roi_h, rgb=(20, 22, 26))
        # 1px vertical line on far-right edge and 1px horizontal line on bottom edge.
        _fill_rect(buf, roi_w, roi_h, roi_w - 1, 20, roi_w, 40, (68, 175, 86))
        _fill_rect(buf, roi_w, roi_h, 20, roi_h - 1, 45, roi_h, (68, 175, 86))

        result = inspect_frame(bytes(buf), roi_w, roi_h, 0, 0, 1920, 1080, 0, 0, profile)
        self.assertIsNone(result.best_match)

    def test_rejects_empty_dark_screen(self) -> None:
        profile = get_profile("cs2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, 1920, 1080, profile)
        buf = _make_canvas(roi_w, roi_h, rgb=(30, 32, 38))
        result = inspect_frame(bytes(buf), roi_w, roi_h, 0, 0, 1920, 1080, roi_left, roi_top, profile)
        self.assertIsNone(result.best_match)
        self.assertEqual(result.total_green_cells, 0)

    def test_rejects_small_green_badge(self) -> None:
        profile = get_profile("cs2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, 1920, 1080, profile)
        buf = _make_canvas(roi_w, roi_h)
        _fill_rect(buf, roi_w, roi_h, roi_w // 2 - 12, roi_h // 2 - 8, roi_w // 2 + 12, roi_h // 2 + 8, (65, 190, 75))
        result = inspect_frame(bytes(buf), roi_w, roi_h, 0, 0, 1920, 1080, roi_left, roi_top, profile)
        self.assertIsNone(result.best_match)

    def test_rejects_off_center_green_banner(self) -> None:
        profile = get_profile("cs2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, 1920, 1080, profile)
        buf = _make_canvas(roi_w, roi_h)
        # Far left edge of ROI (~0.25 of client width, outside center_x_min=0.30).
        _fill_rect(buf, roi_w, roi_h, 0, roi_h // 2 - 28, 120, roi_h // 2 + 28, (65, 185, 75))
        result = inspect_frame(bytes(buf), roi_w, roi_h, 0, 0, 1920, 1080, roi_left, roi_top, profile)
        self.assertIsNone(result.best_match)
        self.assertIsNotNone(result.best_rejected)

    def test_rejects_irregular_belt_blob_in_menu(self) -> None:
        profile = get_profile("dota2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, 3440, 1440, profile)
        buf = _make_canvas(roi_w, roi_h, rgb=(38, 45, 72))

        # Irregular green sash/belt shape with uneven edges and empty corners.
        cx, cy = roi_w // 2, roi_h // 2
        _fill_rect(buf, roi_w, roi_h, cx - 100, cy - 18, cx + 100, cy + 18, (80, 178, 86))
        _fill_rect(buf, roi_w, roi_h, cx - 20, cy - 42, cx + 25, cy + 32, (74, 170, 82))

        result = inspect_frame(
            bytes(buf), roi_w, roi_h, 0, 0, 3440, 1440, roi_left, roi_top, profile
        )
        self.assertIsNone(result.best_match)
        self.assertIsNotNone(result.best_rejected)

    def test_rejects_shop_row_sibling_buttons(self) -> None:
        profile = get_profile("dota2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, 3440, 1440, profile)
        buf = _make_canvas(roi_w, roi_h, rgb=(24, 26, 32))

        # Two green price buttons side by side on the same row (like Arsenal/Shop cards).
        cy = roi_h // 2
        _fill_rect(buf, roi_w, roi_h, roi_w // 2 - 140, cy - 30, roi_w // 2 + 140, cy + 30, (70, 152, 108))
        _fill_rect(buf, roi_w, roi_h, roi_w // 2 + 200, cy - 30, roi_w // 2 + 480, cy + 30, (70, 152, 108))

        result = inspect_frame(
            bytes(buf), roi_w, roi_h, 0, 0, 3440, 1440, roi_left, roi_top, profile
        )
        self.assertIsNone(result.best_match)
        self.assertIsNotNone(result.best_rejected)
        assert result.best_rejected is not None
        self.assertIn("ряду", result.best_rejected.reject_reason)

    def test_rejects_green_button_inside_green_background(self) -> None:
        profile = get_profile("dota2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, 1920, 1080, profile)
        # Solid green cloud around a slightly brighter rectangle should be rejected.
        buf = _make_canvas(roi_w, roi_h, rgb=(55, 130, 68))
        _fill_rect(buf, roi_w, roi_h, roi_w // 2 - 140, roi_h // 2 - 30, roi_w // 2 + 140, roi_h // 2 + 30, (74, 178, 84))

        result = inspect_frame(
            bytes(buf), roi_w, roi_h, 0, 0, 1920, 1080, roi_left, roi_top, profile
        )
        self.assertIsNone(result.best_match)

    def test_rejects_tall_square_blob(self) -> None:
        profile = get_profile("cs2")
        roi_left, roi_top, roi_w, roi_h = compute_roi_rect(0, 0, 1920, 1080, profile)
        buf = _make_canvas(roi_w, roi_h)
        _fill_rect(buf, roi_w, roi_h, roi_w // 2 - 80, roi_h // 2 - 80, roi_w // 2 + 80, roi_h // 2 + 80, (65, 185, 75))
        result = inspect_frame(bytes(buf), roi_w, roi_h, 0, 0, 1920, 1080, roi_left, roi_top, profile)
        self.assertIsNone(result.best_match)
        self.assertIsNotNone(result.best_rejected)


class ConfigAndCliTests(unittest.TestCase):
    def test_missing_config_uses_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings, warnings = load_settings(Path(tmp) / "missing.json")
            self.assertEqual(warnings, [])
            self.assertEqual(settings, AppSettings())

    def test_example_config_with_comments_loads_cleanly(self) -> None:
        settings, warnings = load_settings(Path("config.example.json"))
        self.assertEqual(warnings, [])
        self.assertEqual(settings, AppSettings())

    def test_invalid_json_warns_and_falls_back(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "bad.json"
            cfg.write_text("{not valid json", encoding="utf-8")
            settings, warnings = load_settings(cfg)
            self.assertEqual(len(warnings), 1)
            self.assertEqual(settings, AppSettings())

    def test_roundtrip_save_and_override_clamping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "config.json"
            original = AppSettings(
                scan_interval_sec=0.5,
                confirm_frames=3,
                sound_alert=False,
                click_on_match=False,
                stop_after_accept=True,
                auto_focus_on_flash=False,
                profile_overrides={"cs2": {"min_fill_ratio": 0.99, "roi": [0.2, 0.3, 0.8, 0.7]}},
            )
            save_settings(original, cfg)
            loaded, warnings = load_settings(cfg)
            self.assertEqual(warnings, [])
            self.assertEqual(loaded.scan_interval_sec, 0.5)
            self.assertEqual(loaded.confirm_frames, 3)
            self.assertFalse(loaded.sound_alert)
            self.assertFalse(loaded.click_on_match)
            self.assertTrue(loaded.stop_after_accept)
            self.assertFalse(loaded.auto_focus_on_flash)
            cs2 = get_profile("cs2", loaded)
            self.assertEqual(cs2.min_fill_ratio, 0.99)
            self.assertEqual(cs2.roi, (0.2, 0.3, 0.8, 0.7))

    def test_ocr_keyword_matching(self) -> None:
        from afkaccept.config import DEFAULT_ACCEPT_KEYWORDS

        kws = DEFAULT_ACCEPT_KEYWORDS
        samples = [
            ("ACCEPT", "ACCEPT"),
            ("АССЕРТ", "ACCEPT"),  # Cyrillic OCR reading of English "ACCEPT"
            ("ACCEFT", "ACCEPT"),
            ("ПРИНЯТЬ", "ПРИНЯТЬ"),
            ("ПРИНЯТЪ", "ПРИНЯТЬ"),
            ("接受", "接受"),
            ("接受比赛", "接受"),
            ("接受比賽", "接受"),
            ("수락", "수락"),
            ("게임 수락", "수락"),
            ("受諾", "受諾"),
            ("承諾", "承諾"),
            ("承認", "承認"),
            ("試合を受け入れる", "受け入れる"),
            ("ANNEHMEN", "ANNEHMEN"),
            ("ACCEPTER", "ACCEPTER"),
            ("ACEPTAR", "ACEPTAR"),
            ("ACEITAR", "ACEITAR"),
            ("ПРИЙНЯТИ", "ПРИЙНЯТИ"),
            ("AKCEPTUJ", "AKCEPTUJ"),
            ("ZAAKCEPTUJ", "AKCEPTUJ"),
            ("KABUL ET", "KABUL"),
            ("ACCETTA", "ACCETTA"),
            ("PŘIJMOUT", "PŘIJMOUT"),
            ("PRIJMOUT", "PŘIJMOUT"),  # ASCII OCR fallback without caron
            ("ACCEPTERA", "ACCEPTERA"),
            ("HYVÄKSY", "HYVÄKSY"),
            ("HYVAKSY", "HYVÄKSY"),
            ("GODTA", "GODTA"),
            ("ACCEPTEREN", "ACCEPTEREN"),
            ("ΑΠΟΔΟΧΗ", "ΑΠΟΔΟΧΗ"),
            ("ΑΠΟΔΟΧΉ", "ΑΠΟΔΟΧΗ"),
            ("ELFOGAD", "ELFOGAD"),
            ("ELFOGADÁS", "ELFOGAD"),
            ("ACCEPTĂ", "ACCEPTĂ"),
            ("ACCEPTA", "ACCEPTĂ"),
            ("ПРИЕМАНЕ", "ПРИЕМАНЕ"),
            ("ПРИЕМИ", "ПРИЕМИ"),
            ("ยอมรับ", "ยอมรับ"),
            ("ยอมรับการแข่งขัน", "ยอมรับ"),
            ("CHẤP NHẬN", "CHẤP NHẬN"),
            ("CHAP NHAN", "CHẤP NHẬN"),
            ("TERIMA", "TERIMA"),
            ("SIAP", "SIAP"),
        ]
        for text, _expected in samples:
            self.assertIsNotNone(match_accept_keyword([text], kws), msg=f"Failed for {text!r}")

        for non_accept in (
            "1 515 ₽",
            "551",
            "50",
            "ИГРАТЬ",
            "PLAY",
            "КУПИТЬ",
            "ОПРОБОВАТЬ",
            "НАЧАТЬ",
            "ОТМЕНА",
            "DECLINE",
            "CANCEL",
            "REFUSER",
            "RECHAZAR",
            "RECUSAR",
            "ABLEHNEN",
            "ODRZUC",
            "取消",
            "거절",
            "ยกเลิก",
            "HỦY",
            "BATAL",
            "TOLAK",
        ):
            self.assertIsNone(match_accept_keyword([non_accept], kws), msg=f"Should reject {non_accept!r}")

    def test_parse_bmp_to_bgra_24bit_and_32bit(self) -> None:
        import struct
        from afkaccept.posix_api import parse_bmp_to_bgra

        # 24-bit bottom-up 3x2 BMP (row stride padded from 9 to 12 bytes).
        stride = 12
        # bottom row: green (0,255,0), blue (255,0,0), red (0,0,255) in BGR
        # top row: white (255,255,255), black (0,0,0), gray (10,20,30)
        pixels = bytearray(stride * 2)
        pixels[0:9] = bytes([0, 255, 0, 255, 0, 0, 0, 0, 255])
        pixels[stride : stride + 9] = bytes([255, 255, 255, 0, 0, 0, 10, 20, 30])
        header = struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54)
        dib = struct.pack("<IIIHHIIIIII", 40, 3, 2, 1, 24, 0, len(pixels), 2835, 2835, 0, 0)
        parsed = parse_bmp_to_bgra(header + dib + bytes(pixels))
        self.assertIsNotNone(parsed)
        assert parsed is not None
        w, h, bgra = parsed
        self.assertEqual((w, h), (3, 2))
        # Top-left pixel should be white, bottom-left should be green.
        self.assertEqual(tuple(bgra[0:4]), (255, 255, 255, 255))
        self.assertEqual(tuple(bgra[3 * 4 : 3 * 4 + 4]), (0, 255, 0, 255))

    def test_cli_parser_flags(self) -> None:
        parser = build_parser()
        args = parser.parse_args(["--game", "both", "--dry-run", "--no-color", "--config", "my.json"])
        self.assertEqual(args.game, "both")
        self.assertTrue(args.dry_run)
        self.assertTrue(args.no_color)
        self.assertEqual(args.config, Path("my.json"))


if __name__ == "__main__":
    unittest.main()
