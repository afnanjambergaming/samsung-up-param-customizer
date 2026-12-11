"""JPEG marker inspection and strict Samsung S-Boot baseline (SOF0) encoding."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import List, Tuple

from PIL import Image

# Valid JPEG SOF markers (0xC0..0xCF excluding DHT=0xC4, JPG=0xC8, DAC=0xCC).
_SOF_MARKERS = {
    0xC0: "SOF0",
    0xC1: "SOF1",
    0xC2: "SOF2",
    0xC3: "SOF3",
    0xC5: "SOF5",
    0xC6: "SOF6",
    0xC7: "SOF7",
    0xC9: "SOF9",
    0xCA: "SOF10",
    0xCB: "SOF11",
    0xCD: "SOF13",
    0xCE: "SOF14",
    0xCF: "SOF15",
}


@dataclass(frozen=True)
class JpegInfo:
    """Decoded JPEG frame header metadata."""

    sof: str
    width: int
    height: int
    components: List[Tuple[int, int, int]]


def parse_jpeg_sof(raw: bytes) -> JpegInfo:
    """Parse JPEG SOF marker, dimensions, and component sampling factors."""
    if len(raw) < 4 or raw[0:2] != b"\xff\xd8":
        raise ValueError("Not a valid JPEG (missing SOI 0xFFD8)")

    i = 2
    n = len(raw)
    while i < n - 1:
        if raw[i] != 0xFF:
            raise ValueError(f"Invalid JPEG marker sync at offset {i}")
        while i < n and raw[i] == 0xFF:
            i += 1
        if i >= n:
            break
        marker = raw[i]
        i += 1

        if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
            if marker == 0xD9:
                break
            continue

        if i + 2 > n:
            break
        seg_len = (raw[i] << 8) | raw[i + 1]
        if seg_len < 2 or i + seg_len > n:
            raise ValueError(f"Truncated JPEG segment 0xFF{marker:02X} at offset {i}")

        if marker in _SOF_MARKERS:
            if seg_len < 8:
                raise ValueError("Malformed SOF segment")
            height = (raw[i + 3] << 8) | raw[i + 4]
            width = (raw[i + 5] << 8) | raw[i + 6]
            n_comp = raw[i + 7]
            if seg_len < 8 + 3 * n_comp:
                raise ValueError("Malformed SOF component table")
            comps: List[Tuple[int, int, int]] = []
            for c in range(n_comp):
                cid = raw[i + 8 + 3 * c]
                hv = raw[i + 9 + 3 * c]
                comps.append((cid, hv >> 4, hv & 0x0F))
            return JpegInfo(
                sof=_SOF_MARKERS[marker],
                width=width,
                height=height,
                components=comps,
            )

        if marker == 0xDA:
            break
        i += seg_len

    raise ValueError("No SOF marker found in JPEG")


def subsampling_code(components: List[Tuple[int, int, int]]) -> int:
    """Map JPEG YCbCr sampling factors to Pillow subsampling integer (0=4:4:4, 1=4:2:2, 2=4:2:0)."""
    if not components:
        return 2
    _, h0, v0 = components[0]
    if (h0, v0) == (1, 1):
        return 0
    if (h0, v0) == (2, 1):
        return 1
    return 2


def encode_baseline_jpeg(img: Image.Image, quality: int = 92, subsampling: int = 2) -> bytes:
    """Encode an image strictly as 8-bit RGB Baseline DCT (SOF0) JPEG for Samsung S-Boot."""
    rgb = img.convert("RGB")
    buf = io.BytesIO()
    rgb.save(
        buf,
        format="JPEG",
        quality=quality,
        subsampling=subsampling,
        progressive=False,
        optimize=False,
    )
    return buf.getvalue()
