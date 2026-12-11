import io
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from tests.test_jpeg_and_cutout import _make_synthetic_circular_badge
from up_param_customizer.jpeg import parse_jpeg_sof
from up_param_customizer.renderer import (
    RenderConfig,
    render_blank_black_screen,
    render_letter_screen,
    render_preview_sheet,
    render_splash_screen,
    render_svb_screen,
    resolve_font,
)


class TestRendererModule(unittest.TestCase):
    def test_resolve_font_finds_bundled_ofl_fonts(self):
        bold = resolve_font(None, bold=True)
        reg = resolve_font(None, bold=False)
        self.assertTrue(bold.exists())
        self.assertTrue(reg.exists())
        self.assertEqual(bold.name, "PlusJakartaSans-700.ttf")
        self.assertEqual(reg.name, "PlusJakartaSans-400.ttf")

    def test_proportional_rendering_across_s10e_s10_s20_resolutions(self):
        with tempfile.TemporaryDirectory() as td:
            logo_p = Path(td) / "badge.jpg"
            _make_synthetic_circular_badge(logo_p)
            cfg = RenderConfig(name="Afnan Jamber", logo_path=logo_p)
            cache = {}

            for w, h, subsamp in [
                (1080, 2280, 2),  # Galaxy S10e
                (1440, 3040, 2),  # Galaxy S10 / S10+
                (1440, 3200, 0),  # Galaxy S20
            ]:
                raw = render_splash_screen(w, h, subsamp, cfg, cache)
                info = parse_jpeg_sof(raw)
                self.assertEqual(info.sof, "SOF0")
                self.assertEqual((info.width, info.height), (w, h))
                im = Image.open(io.BytesIO(raw))
                self.assertEqual(im.getpixel((8, 8)), (0, 0, 0))
                bbox = im.getbbox()
                self.assertIsNotNone(bbox)
                margin = int(w * 0.08)
                self.assertGreaterEqual(bbox[0], margin, f"{w}x{h} left margin too tight")
                self.assertLessEqual(bbox[2], w - margin, f"{w}x{h} right margin too tight")

    def test_long_name_auto_scales_within_safe_horizontal_margins(self):
        cfg = RenderConfig(name="Afnan Jamber Tech Official Studio", logo_path=None)
        raw = render_letter_screen(1080, 2280, 2, cfg)
        im = Image.open(io.BytesIO(raw))
        bbox = im.getbbox()
        self.assertIsNotNone(bbox)
        self.assertGreaterEqual(bbox[0], 70)
        self.assertLessEqual(bbox[2], 1080 - 70)

    def test_blank_warning_is_pure_black_everywhere(self):
        raw = render_blank_black_screen(1080, 520, 2)
        info = parse_jpeg_sof(raw)
        self.assertEqual(info.sof, "SOF0")
        self.assertEqual((info.width, info.height), (1080, 520))
        im = Image.open(io.BytesIO(raw))
        self.assertEqual(im.getextrema(), ((0, 0), (0, 0), (0, 0)))

    def test_svb_screen_and_preview_sheet(self):
        with tempfile.TemporaryDirectory() as td:
            logo_p = Path(td) / "badge.jpg"
            _make_synthetic_circular_badge(logo_p)
            cfg = RenderConfig(name="Afnan Jamber", logo_path=logo_p)
            cache = {}
            svb_raw = render_svb_screen(1080, 2280, 2, cfg, cache)
            info = parse_jpeg_sof(svb_raw)
            self.assertEqual(info.sof, "SOF0")
            self.assertEqual((info.width, info.height), (1080, 2280))
            im = Image.open(io.BytesIO(svb_raw))
            bbox = im.getbbox()
            self.assertGreaterEqual(bbox[0], 70)
            self.assertLessEqual(bbox[2], 1080 - 70)

            preview_p = Path(td) / "preview.jpg"
            render_preview_sheet({"svb_orange.jpg": svb_raw}, "S10 Preview", preview_p)
            self.assertTrue(preview_p.exists())
            self.assertGreater(preview_p.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
