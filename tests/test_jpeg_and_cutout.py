import io
import math
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from up_param_customizer.cutout import extract_accent_colors, prepare_logo
from up_param_customizer.jpeg import (
    JpegInfo,
    encode_baseline_jpeg,
    parse_jpeg_sof,
    subsampling_code,
)


def _make_synthetic_circular_badge(path: Path, size: int = 640) -> None:
    """Create a realistic circular badge on off-white (247,247,247) background with thin outer red rim."""
    im = Image.new("RGB", (size, size), (247, 247, 247))
    d = ImageDraw.Draw(im)
    # Deliberately offset center slightly (+1, +1) to test unbiased opposite-ray fitting
    cx, cy = size // 2 + 1, size // 2 + 1
    r_outer = size // 2 - 14
    d.ellipse([cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer], fill=(226, 66, 74))
    r_gap = r_outer - 8
    d.ellipse([cx - r_gap, cy - r_gap, cx + r_gap, cy + r_gap], fill=(248, 248, 248))
    r_inner = r_gap - 12
    d.pieslice([cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner], 180, 360, fill=(68, 159, 204))
    d.pieslice([cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner], 0, 180, fill=(229, 62, 73))
    r_core = r_inner // 2
    d.ellipse([cx - r_core, cy - r_core, cx + r_core, cy + r_core], fill=(59, 98, 127))
    im.save(path, format="JPEG", quality=92, subsampling=2)


def _make_synthetic_transparent_png(path: Path, size: int = 400) -> None:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([40, 40, size - 40, size - 40], radius=60, fill=(45, 180, 235, 255))
    d.ellipse([120, 120, size - 120, size - 120], fill=(240, 70, 90, 255))
    im.save(path, format="PNG")


class TestJpegModule(unittest.TestCase):
    def test_encode_and_parse_baseline_sof0_subsampling_modes(self):
        img = Image.new("RGB", (320, 240), (30, 80, 140))
        for subsamp, expected_comps in [
            (0, [(1, 1, 1), (2, 1, 1), (3, 1, 1)]),
            (1, [(1, 2, 1), (2, 1, 1), (3, 1, 1)]),
            (2, [(1, 2, 2), (2, 1, 1), (3, 1, 1)]),
        ]:
            raw = encode_baseline_jpeg(img, quality=92, subsampling=subsamp)
            info = parse_jpeg_sof(raw)
            self.assertIsInstance(info, JpegInfo)
            self.assertEqual(info.sof, "SOF0")
            self.assertEqual((info.width, info.height), (320, 240))
            self.assertEqual(info.components, expected_comps)
            self.assertEqual(subsampling_code(info.components), subsamp)

    def test_parse_jpeg_sof_detects_progressive_sof2(self):
        img = Image.new("RGB", (128, 128), (10, 20, 30))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", progressive=True)
        info = parse_jpeg_sof(buf.getvalue())
        self.assertEqual(info.sof, "SOF2")
        self.assertEqual((info.width, info.height), (128, 128))

    def test_parse_jpeg_sof_rejects_non_jpeg(self):
        with self.assertRaises(ValueError):
            parse_jpeg_sof(b"not a jpeg")

    def test_parse_jpeg_sof_rejects_truncated_component_table(self):
        # SOI + SOF0 with seg_len=8 declaring n_comp=3 (requires 8 + 9 = 17 bytes)
        malformed = b"\xff\xd8\xff\xc0\x00\x08\x08\x00\x10\x00\x10\x03"
        with self.assertRaises(ValueError):
            parse_jpeg_sof(malformed)


class TestCutoutModule(unittest.TestCase):
    def test_auto_preserves_transparent_png_alpha(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "logo.png"
            _make_synthetic_transparent_png(p)
            out = prepare_logo(p, target_size=300, cutout="auto")
            self.assertEqual(out.size, (300, 300))
            self.assertEqual(out.mode, "RGBA")
            self.assertEqual(out.getpixel((0, 0))[3], 0)
            self.assertGreater(out.getpixel((150, 150))[3], 240)

    def test_auto_preserves_indexed_palette_png_transparency(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "palette_logo.png"
            # Indexed mode='P' PNG with tRNS transparency index 0 and rectangular non-circular shape
            pal = Image.new("P", (200, 200), 0)
            pal.putpalette([255, 255, 255, 30, 140, 220] + [0, 0, 0] * 254)
            d = ImageDraw.Draw(pal)
            d.rectangle([20, 20, 180, 180], fill=1)
            pal.save(p, format="PNG", transparency=0)
            with Image.open(p) as check_im:
                self.assertEqual(check_im.mode, "P")

            out = prepare_logo(p, target_size=200, cutout="auto")
            self.assertEqual(out.mode, "RGBA")
            # Corner of cropped rectangle (10, 10) must stay opaque — NOT circular-masked away!
            self.assertEqual(out.getpixel((10, 10))[3], 255)
            self.assertEqual(out.getpixel((100, 100))[3], 255)

    def test_circle_cutout_eliminates_white_fringe_and_keeps_uniform_rim(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "badge.jpg"
            _make_synthetic_circular_badge(p, size=640)
            for size in (560, 440):
                badge = prepare_logo(p, target_size=size, cutout="auto")
                self.assertEqual(badge.size, (size, size))
                self.assertEqual(badge.mode, "RGBA")
                for corner in [(0, 0), (size - 1, 0), (0, size - 1), (size - 1, size - 1)]:
                    self.assertEqual(badge.getpixel(corner)[3], 0)

                cx = cy = (size - 1) / 2.0
                outer_r = size / 2.0
                missing_red = []
                outer_white_fringe = 0
                for deg in range(0, 360, 5):
                    rad = math.radians(deg)
                    red_hits = 0
                    for step in range(int((outer_r - 12) * 2), int((outer_r + 1) * 2)):
                        r = step / 2.0
                        x = int(round(cx + r * math.cos(rad)))
                        y = int(round(cy + r * math.sin(rad)))
                        if 0 <= x < size and 0 <= y < size:
                            R, G, B, A = badge.getpixel((x, y))
                            if A > 200 and R > 170 and G < 125 and B < 125:
                                red_hits += 1
                            if r >= outer_r - 2.0 and A > 30 and R > 215 and G > 185 and B > 185:
                                outer_white_fringe += 1
                    if red_hits < 3:
                        missing_red.append((deg, red_hits))
                self.assertEqual(missing_red, [], f"size={size} clipped rim at {missing_red[:8]}")
                self.assertEqual(outer_white_fringe, 0, f"size={size} white fringe={outer_white_fringe}")

    def test_cutout_none_keeps_opaque_square(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sq.jpg"
            Image.new("RGB", (200, 200), (20, 40, 60)).save(p, format="JPEG")
            out = prepare_logo(p, target_size=120, cutout="none")
            self.assertEqual(out.size, (120, 120))
            self.assertEqual(out.getpixel((0, 0))[3], 255)

    def test_extract_accent_colors_returns_two_vivid_colors(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "badge.jpg"
            _make_synthetic_circular_badge(p)
            badge = prepare_logo(p, target_size=240, cutout="circle")
            c1, c2 = extract_accent_colors(badge)
            self.assertEqual(len(c1), 3)
            self.assertEqual(len(c2), 3)
            self.assertNotEqual(c1, c2)


if __name__ == "__main__":
    unittest.main()
