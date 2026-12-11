"""Device-agnostic proportional OLED splash renderer and preview contact sheet generator."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from .cutout import (
    DEFAULT_ACCENT_LEFT,
    DEFAULT_ACCENT_RIGHT,
    extract_accent_colors,
    prepare_logo,
)
from .jpeg import encode_baseline_jpeg

PURE_BLACK = (0, 0, 0)
PURE_WHITE = (255, 255, 255)
MUTED_GRAY = (168, 172, 180)

_REPO_FONTS_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
_SYSTEM_FONT_CANDIDATES_BOLD = (
    Path("/system/fonts/Roboto-Bold.ttf"),
    Path("/system/fonts/Roboto-Regular.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"),
    Path("/Library/Fonts/Arial Bold.ttf"),
)
_SYSTEM_FONT_CANDIDATES_REG = (
    Path("/system/fonts/Roboto-Regular.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
    Path("/Library/Fonts/Arial.ttf"),
)


@dataclass(frozen=True)
class RenderConfig:
    """Visual configuration for custom Samsung up_param splash screens."""

    name: str
    logo_path: Optional[Path] = None
    cutout: str = "auto"
    font_bold: Optional[Path] = None
    font_ui: Optional[Path] = None
    accent_left: Optional[Tuple[int, int, int]] = None
    accent_right: Optional[Tuple[int, int, int]] = None
    badge_scale: float = 0.388
    keep_android_footer: bool = False


def resolve_font(custom_path: Optional[Path], bold: bool = True) -> Path:
    """Resolve a TTF/OTF font path: custom -> bundled SIL OFL PlusJakartaSans -> system fallback."""
    if custom_path is not None:
        if not custom_path.exists():
            raise FileNotFoundError(f"Font file not found: {custom_path}")
        return custom_path

    bundled = _REPO_FONTS_DIR / ("PlusJakartaSans-700.ttf" if bold else "PlusJakartaSans-400.ttf")
    if bundled.exists():
        return bundled

    candidates = _SYSTEM_FONT_CANDIDATES_BOLD if bold else _SYSTEM_FONT_CANDIDATES_REG
    for candidate in candidates:
        if candidate.exists():
            return candidate

    raise FileNotFoundError("No usable TrueType font found; specify --font-bold / --font-ui explicitly.")


def _get_badge(
    config: RenderConfig,
    size: int,
    badge_cache: Dict[int, Image.Image],
) -> Optional[Image.Image]:
    if config.logo_path is None:
        return None
    if size not in badge_cache:
        badge_cache[size] = prepare_logo(config.logo_path, size, cutout=config.cutout)
    return badge_cache[size]


def _resolve_accents(
    config: RenderConfig,
    badge: Optional[Image.Image],
) -> Tuple[Tuple[int, int, int], Tuple[int, int, int]]:
    if config.accent_left is not None and config.accent_right is not None:
        return config.accent_left, config.accent_right
    auto_left, auto_right = (
        extract_accent_colors(badge) if badge is not None else (DEFAULT_ACCENT_LEFT, DEFAULT_ACCENT_RIGHT)
    )
    return (
        config.accent_left if config.accent_left is not None else auto_left,
        config.accent_right if config.accent_right is not None else auto_right,
    )


def _measure_tracked_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    tracking: int,
) -> float:
    if not text:
        return 0.0
    return sum(draw.textlength(ch, font=font) for ch in text) + tracking * max(0, len(text) - 1)


def _fit_font_size(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_path: Path,
    ideal_px: int,
    max_width: float,
    tracking: int,
    min_px: int = 24,
) -> ImageFont.FreeTypeFont:
    px = ideal_px
    while px > min_px:
        font = ImageFont.truetype(str(font_path), px)
        if _measure_tracked_width(draw, text, font, tracking) <= max_width:
            return font
        px = max(min_px, int(px * 0.92))
    return ImageFont.truetype(str(font_path), min_px)


def _draw_tracked_centered_text(
    draw: ImageDraw.ImageDraw,
    canvas_w: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: Tuple[int, int, int],
    tracking: int = 2,
) -> Tuple[int, int, int, int]:
    """Draw horizontally centered text with crisp manual tracking; return visual bbox."""
    if not text:
        return (canvas_w // 2, y, canvas_w // 2, y)
    advances = [draw.textlength(ch, font=font) for ch in text]
    total_w = sum(advances) + tracking * max(0, len(text) - 1)
    x = (canvas_w - total_w) / 2.0
    left = int(round(x))
    for idx, ch in enumerate(text):
        draw.text((x, y), ch, font=font, fill=fill)
        x += advances[idx] + (tracking if idx < len(text) - 1 else 0)
    bbox = draw.textbbox((left, y), text, font=font)
    return (left, bbox[1], int(round(x)), bbox[3])


def _draw_accent_rule(
    draw: ImageDraw.ImageDraw,
    cx: int,
    y: int,
    width: int,
    height: int,
    left_color: Tuple[int, int, int],
    right_color: Tuple[int, int, int],
) -> None:
    """Draw a subtle dual-tone horizontal pill bar echoing the logo's palette."""
    gap = max(6, height * 2 - 2)
    half = max(12, (width - gap) // 2)
    x_left = cx - (half * 2 + gap) // 2
    x_right = x_left + half + gap
    radius = max(1, height // 2)
    draw.rounded_rectangle([x_left, y, x_left + half, y + height], radius=radius, fill=left_color)
    draw.rounded_rectangle([x_right, y, x_right + half, y + height], radius=radius, fill=right_color)


def _draw_power_icon(size: int, color: Tuple[int, int, int]) -> Image.Image:
    """Render a crisp 4x-supersampled minimalist power icon (RGBA)."""
    ss = 4
    s = size * ss
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    stroke = max(2, int(round(size * 0.095))) * ss
    margin = int(round(size * 0.14)) * ss
    d.arc(
        [margin, margin, s - margin, s - margin],
        start=-55,
        end=235,
        fill=color + (255,),
        width=stroke,
    )
    cx = s // 2
    top_y = int(round(size * 0.08)) * ss
    mid_y = int(round(size * 0.48)) * ss
    d.line([(cx, top_y), (cx, mid_y)], fill=color + (255,), width=stroke)
    cap_r = stroke // 2
    for cy_cap in (top_y, mid_y):
        d.ellipse([cx - cap_r, cy_cap - cap_r, cx + cap_r, cy_cap + cap_r], fill=color + (255,))
    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_splash_screen(
    width: int,
    height: int,
    subsampling: int,
    config: RenderConfig,
    badge_cache: Dict[int, Image.Image],
    original_bytes: Optional[bytes] = None,
) -> bytes:
    """Render the main boot splash screen (logo.jpg) proportionally for any Exynos resolution."""
    canvas = Image.new("RGB", (width, height), PURE_BLACK)
    draw = ImageDraw.Draw(canvas)
    font_bold = resolve_font(config.font_bold, bold=True)

    badge_size = max(120, int(round(min(width, height) * config.badge_scale)))
    badge = _get_badge(config, badge_size, badge_cache)
    accent_left, accent_right = _resolve_accents(config, badge)

    tracking = max(1, int(round(width * 0.002)))
    ideal_font_px = max(36, int(round(width * 0.0667)))
    font = _fit_font_size(draw, config.name, font_bold, ideal_font_px, width * 0.80, tracking)

    if badge is not None:
        bw, bh = badge.size
        badge_x = (width - bw) // 2
        badge_y = int(round(height * 0.339))
        canvas.paste(badge, (badge_x, badge_y), badge)
        name_y = badge_y + bh + int(round(height * 0.034))
    else:
        name_y = int(round(height * 0.465))

    if config.name.strip():
        tb = _draw_tracked_centered_text(draw, width, name_y, config.name, font, PURE_WHITE, tracking=tracking)
        rule_y = tb[3] + int(round(height * 0.014))
        rule_w = max(90, int(round(width * 0.125)))
        rule_h = max(3, int(round(width * 0.0035)))
        _draw_accent_rule(draw, width // 2, rule_y, rule_w, rule_h, accent_left, accent_right)

    if config.keep_android_footer and original_bytes is not None:
        orig_im = Image.open(io.BytesIO(original_bytes)).convert("RGB")
        if orig_im.size == (width, height):
            footer_top = int(round(height * 0.83))
            footer_strip = orig_im.crop((0, footer_top, width, height))
            canvas.paste(footer_strip, (0, footer_top))

    quality = 93 if subsampling == 0 else 92
    return encode_baseline_jpeg(canvas, quality=quality, subsampling=subsampling)


def render_letter_screen(
    width: int,
    height: int,
    subsampling: int,
    config: RenderConfig,
    badge_cache: Optional[Dict[int, Image.Image]] = None,
) -> bytes:
    """Render secondary wordmark screen (letter.jpg) proportionally for any Exynos resolution."""
    canvas = Image.new("RGB", (width, height), PURE_BLACK)
    draw = ImageDraw.Draw(canvas)
    font_bold = resolve_font(config.font_bold, bold=True)

    badge = None
    if config.logo_path is not None and (config.accent_left is None or config.accent_right is None):
        cache = badge_cache if badge_cache is not None else {}
        badge = _get_badge(config, 240, cache)
    accent_left, accent_right = _resolve_accents(config, badge)

    tracking = max(1, int(round(width * 0.0028)))
    ideal_font_px = max(38, int(round(width * 0.0722)))
    font = _fit_font_size(draw, config.name, font_bold, ideal_font_px, width * 0.80, tracking)

    name_y = int(round(height * 0.472))
    if config.name.strip():
        tb = _draw_tracked_centered_text(draw, width, name_y, config.name, font, PURE_WHITE, tracking=tracking)
        rule_y = tb[3] + int(round(height * 0.015))
        rule_w = max(96, int(round(width * 0.132)))
        rule_h = max(3, int(round(width * 0.0035)))
        _draw_accent_rule(draw, width // 2, rule_y, rule_w, rule_h, accent_left, accent_right)

    return encode_baseline_jpeg(canvas, quality=92, subsampling=subsampling)


def render_blank_black_screen(width: int, height: int, subsampling: int) -> bytes:
    """Render a solid pure OLED black baseline JPEG (used to blank booting_warning.jpg)."""
    canvas = Image.new("RGB", (width, height), PURE_BLACK)
    return encode_baseline_jpeg(canvas, quality=90, subsampling=subsampling)


def render_svb_screen(
    width: int,
    height: int,
    subsampling: int,
    config: RenderConfig,
    badge_cache: Dict[int, Image.Image],
) -> bytes:
    """Render a clean dark unlocked-bootloader power-key screen (svb_orange.jpg)."""
    canvas = Image.new("RGB", (width, height), PURE_BLACK)
    draw = ImageDraw.Draw(canvas)
    font_bold = resolve_font(config.font_bold, bold=True)
    font_ui = resolve_font(config.font_ui, bold=False)

    badge_size = max(100, int(round(min(width, height) * (config.badge_scale * 0.908))))
    badge = _get_badge(config, badge_size, badge_cache)
    accent_left, accent_right = _resolve_accents(config, badge)

    tracking = max(1, int(round(width * 0.0016)))
    ideal_name_px = max(32, int(round(width * 0.0657)))
    font_name = _fit_font_size(draw, config.name, font_bold, ideal_name_px, width * 0.80, tracking)

    if badge is not None:
        bw, bh = badge.size
        badge_x = (width - bw) // 2
        badge_y = int(round(height * 0.292))
        canvas.paste(badge, (badge_x, badge_y), badge)
        name_y = badge_y + bh + int(round(height * 0.036))
    else:
        name_y = int(round(height * 0.44))

    if config.name.strip():
        tb = _draw_tracked_centered_text(draw, width, name_y, config.name, font_name, PURE_WHITE, tracking=tracking)
        rule_y = tb[3] + int(round(height * 0.016))
        rule_w = max(84, int(round(width * 0.125)))
        rule_h = max(3, int(round(width * 0.0032)))
        _draw_accent_rule(draw, width // 2, rule_y, rule_w, rule_h, accent_left, accent_right)

    # Bottom power-key prompt with optically level power icon
    prompt = "PRESS POWER KEY TO CONTINUE"
    prompt_tracking = max(1, int(round(width * 0.0016)))
    ideal_prompt_px = max(20, int(round(width * 0.0256)))
    icon_size = max(26, int(round(width * 0.0337)))
    icon_gap = max(10, int(round(width * 0.0144)))
    font_prompt = _fit_font_size(
        draw,
        prompt,
        font_ui,
        ideal_prompt_px,
        width * 0.84 - icon_size - icon_gap,
        prompt_tracking,
        min_px=16,
    )
    text_w = _measure_tracked_width(draw, prompt, font_prompt, prompt_tracking)
    total_w = icon_size + icon_gap + text_w
    start_x = int(round((width - total_w) / 2.0))
    prompt_y = int(round(height * 0.90))

    # Align power icon vertically to the uppercase text ink midpoint
    sample_box = draw.textbbox((0, prompt_y), prompt, font=font_prompt)
    text_mid_y = (sample_box[1] + sample_box[3]) / 2.0
    icon_y = int(round(text_mid_y - icon_size / 2.0))

    power_icon = _draw_power_icon(icon_size, MUTED_GRAY)
    canvas.paste(power_icon, (start_x, icon_y), power_icon)

    tx = float(start_x + icon_size + icon_gap)
    for idx, ch in enumerate(prompt):
        draw.text((tx, prompt_y), ch, font=font_prompt, fill=MUTED_GRAY)
        tx += draw.textlength(ch, font=font_prompt) + (prompt_tracking if idx < len(prompt) - 1 else 0)

    return encode_baseline_jpeg(canvas, quality=92, subsampling=subsampling)


def render_preview_sheet(
    screens: Dict[str, bytes],
    title: str,
    out_path: Path,
) -> Path:
    """Render a labeled side-by-side contact sheet of all customized screens."""
    preferred_order = ["logo.jpg", "letter.jpg", "svb_orange.jpg", "booting_warning.jpg"]
    ordered_keys = [k for k in preferred_order if k in screens] + [
        k for k in sorted(screens.keys()) if k not in preferred_order
    ]
    if not ordered_keys:
        raise ValueError("No screens provided for preview sheet")

    font_path = resolve_font(None, bold=True)
    label_font = ImageFont.truetype(str(font_path), 24)
    title_font = ImageFont.truetype(str(font_path), 32)

    tile_w = 420
    pad = 36
    header_h = 92
    label_h = 44

    scaled_items = []
    max_h = 0
    for key in ordered_keys:
        im = Image.open(io.BytesIO(screens[key])).convert("RGB")
        label = f"{key} ({im.width}×{im.height})"
        scale = tile_w / im.width
        th = max(1, int(round(im.height * scale)))
        resized = im.resize((tile_w, th), Image.Resampling.LANCZOS)
        scaled_items.append((resized, label))
        if th > max_h:
            max_h = th

    sheet_w = pad + len(ordered_keys) * (tile_w + pad)
    sheet_h = header_h + max_h + label_h + pad * 2
    sheet = Image.new("RGB", (sheet_w, sheet_h), (20, 21, 26))
    draw = ImageDraw.Draw(sheet)
    draw.text((pad, 28), title, font=title_font, fill=(242, 244, 248))

    for idx, (im, label) in enumerate(scaled_items):
        x = pad + idx * (tile_w + pad)
        y = header_h + (max_h - im.height) // 2
        draw.rectangle([x - 2, y - 2, x + im.width + 1, y + im.height + 1], outline=(70, 74, 86), width=2)
        sheet.paste(im, (x, y))
        draw.text((x, header_h + max_h + 16), label, font=label_font, fill=(195, 200, 210))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="JPEG", quality=92, subsampling=0)
    return out_path
