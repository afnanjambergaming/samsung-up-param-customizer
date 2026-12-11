"""Smart logo preparation: transparent PNG preservation, circular badge cutout & brand accent extraction."""

from __future__ import annotations

import colorsys
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFilter

DEFAULT_ACCENT_LEFT = (68, 159, 204)
DEFAULT_ACCENT_RIGHT = (229, 62, 73)


def _has_real_transparency(im: Image.Image) -> bool:
    """Return True if image has alpha or palette tRNS transparency with genuinely transparent pixels."""
    if im.mode not in ("RGBA", "LA", "PA") and "transparency" not in im.info:
        return False
    alpha = im.convert("RGBA").getchannel("A")
    lo, _ = alpha.getextrema()
    return lo < 240


def _fit_inside_square(rgba: Image.Image, target_size: int) -> Image.Image:
    """Scale an RGBA image proportionally into a transparent target_size x target_size square."""
    # Trim empty transparent borders if present.
    bbox = rgba.getbbox()
    if bbox:
        rgba = rgba.crop(bbox)
    w, h = rgba.size
    scale = target_size / max(w, h)
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    resized = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
    canvas.paste(resized, ((target_size - nw) // 2, (target_size - nh) // 2), resized)
    return canvas


def _cutout_circular_badge(im: Image.Image, target_size: int) -> Image.Image:
    """Isolate a circular badge from its uniform background using unbiased opposite-ray rim fitting."""
    rgb = im.convert("RGB")
    w, h = rgb.size
    px = rgb.load()

    corners = [px[0, 0], px[w - 1, 0], px[0, h - 1], px[w - 1, h - 1]]
    bg_r = sum(c[0] for c in corners) / 4.0
    bg_g = sum(c[1] for c in corners) / 4.0
    bg_b = sum(c[2] for c in corners) / 4.0

    def _bg_dist(rgb_px: Tuple[int, int, int]) -> float:
        return abs(rgb_px[0] - bg_r) + abs(rgb_px[1] - bg_g) + abs(rgb_px[2] - bg_b)

    # Initial bounding box of non-background pixels.
    x0, y0, x1, y1 = w, h, 0, 0
    for y in range(h):
        for x in range(w):
            if _bg_dist(px[x, y]) > 45:
                if x < x0:
                    x0 = x
                if x > x1:
                    x1 = x
                if y < y0:
                    y0 = y
                if y > y1:
                    y1 = y

    if x1 <= x0 or y1 <= y0:
        # Uniform image fallback: center crop circle.
        cx0, cy0 = (w - 1) / 2.0, (h - 1) / 2.0
        r_est = min(w, h) / 2.0
    else:
        cx0 = (x0 + x1) / 2.0
        cy0 = (y0 + y1) / 2.0
        r_est = min((x1 - x0) / 2.0, (y1 - y0) / 2.0)

    def _outer_solid_point(angle_rad: float) -> Optional[Tuple[float, float]]:
        cos_a, sin_a = math.cos(angle_rad), math.sin(angle_rad)
        for step in range(int((r_est + 6) * 2), int(max(4, r_est - 20) * 2), -1):
            r = step / 2.0
            rx = int(round(cx0 + r * cos_a))
            ry = int(round(cy0 + r * sin_a))
            if 0 <= rx < w and 0 <= ry < h:
                # 190 skips pale anti-aliased fringe pixels cleanly inside solid outer rim.
                if _bg_dist(px[rx, ry]) > 190:
                    return (cx0 + r * cos_a, cy0 + r * sin_a)
        return None

    mids_x: List[float] = []
    mids_y: List[float] = []
    radii: List[float] = []
    for deg in range(0, 180, 2):
        pa = _outer_solid_point(math.radians(deg))
        pb = _outer_solid_point(math.radians(deg + 180))
        if pa is not None and pb is not None:
            mids_x.append((pa[0] + pb[0]) / 2.0)
            mids_y.append((pa[1] + pb[1]) / 2.0)
            radii.append(math.hypot(pa[0] - pb[0], pa[1] - pb[1]) / 2.0)

    if radii:
        cx = sum(mids_x) / len(mids_x)
        cy = sum(mids_y) / len(mids_y)
        radii.sort()
        r_solid_min = radii[max(0, int(len(radii) * 0.05))]
        r_cut = max(4.0, r_solid_min - 0.75)
    else:
        cx, cy = cx0, cy0
        r_cut = max(4.0, r_est - 2.0)

    crop_box = (cx - r_cut, cy - r_cut, cx + r_cut, cy + r_cut)
    cropped = rgb.resize(
        (target_size, target_size),
        resample=Image.Resampling.LANCZOS,
        box=crop_box,
    )
    cropped = cropped.filter(ImageFilter.UnsharpMask(radius=1.0, percent=65, threshold=3))

    # 4x supersampled circular alpha mask with minimal 0.5px anti-alias inset (no double choke).
    ss = 4
    mask_hi = Image.new("L", (target_size * ss, target_size * ss), 0)
    mdraw = ImageDraw.Draw(mask_hi)
    pad = ss // 2
    mdraw.ellipse(
        [pad, pad, target_size * ss - 1 - pad, target_size * ss - 1 - pad],
        fill=255,
    )
    mask = mask_hi.resize((target_size, target_size), Image.Resampling.LANCZOS)

    rgba = cropped.convert("RGBA")
    rgba.putalpha(mask)
    return rgba


def prepare_logo(logo_path: Path, target_size: int, cutout: str = "auto") -> Image.Image:
    """Load and prepare a logo into an RGBA target_size x target_size image ready for OLED black.

    cutout modes:
      - "auto": preserve existing PNG transparency; otherwise apply circular badge cutout
        when corners are light/uniform, else fit cleanly.
      - "circle": always apply circular badge rim cutout.
      - "none": fit logo as-is without masking corners.
    """
    if cutout not in ("auto", "circle", "none"):
        raise ValueError(f"Unsupported cutout mode: {cutout!r} (expected 'auto', 'circle', or 'none')")

    im = Image.open(logo_path)

    if cutout == "none":
        return _fit_inside_square(im.convert("RGBA"), target_size)

    if cutout == "auto" and _has_real_transparency(im):
        return _fit_inside_square(im.convert("RGBA"), target_size)

    if cutout == "circle":
        return _cutout_circular_badge(im, target_size)

    # cutout == "auto" on an opaque image: check whether corners are near-black already.
    rgb = im.convert("RGB")
    w, h = rgb.size
    corners = [rgb.getpixel((0, 0)), rgb.getpixel((w - 1, 0)), rgb.getpixel((0, h - 1)), rgb.getpixel((w - 1, h - 1))]
    avg_corner_luma = sum(c[0] + c[1] + c[2] for c in corners) / 12.0
    if avg_corner_luma < 18.0:
        # Already on pure/near-black OLED background — preserve shape cleanly.
        return _fit_inside_square(rgb.convert("RGBA"), target_size)

    return _cutout_circular_badge(rgb, target_size)


def extract_accent_colors(
    badge: Image.Image,
) -> Tuple[Tuple[int, int, int], Tuple[int, int, int]]:
    """Extract two distinct vivid brand colors from a prepared RGBA logo."""
    small = badge.convert("RGBA").resize((96, 96), Image.Resampling.BILINEAR)
    buckets: Dict[int, List[Tuple[int, int, int]]] = {}

    pixels_iter = small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata()
    for r, g, b, a in pixels_iter:
        if a < 180:
            continue
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if s < 0.35 or v < 0.35:
            continue
        bucket = int(h * 12) % 12
        buckets.setdefault(bucket, []).append((r, g, b))

    if not buckets:
        return DEFAULT_ACCENT_LEFT, DEFAULT_ACCENT_RIGHT

    ranked = sorted(buckets.items(), key=lambda kv: len(kv[1]), reverse=True)

    def _avg_rgb(pixels: List[Tuple[int, int, int]]) -> Tuple[int, int, int]:
        n = len(pixels)
        return (
            sum(p[0] for p in pixels) // n,
            sum(p[1] for p in pixels) // n,
            sum(p[2] for p in pixels) // n,
        )

    first_bucket, first_pixels = ranked[0]
    first_color = _avg_rgb(first_pixels)

    # Pick the strongest hue bucket separated by at least 2 hue sectors (~60 deg).
    for b_idx, pixels in ranked[1:]:
        dist = min(abs(b_idx - first_bucket), 12 - abs(b_idx - first_bucket))
        if dist >= 2:
            return first_color, _avg_rgb(pixels)

    return first_color, DEFAULT_ACCENT_RIGHT if first_color != DEFAULT_ACCENT_RIGHT else DEFAULT_ACCENT_LEFT
