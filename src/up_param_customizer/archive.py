"""Device-agnostic Samsung Exynos up_param tar inspector, repacker, and strict verifier."""

from __future__ import annotations

import hashlib
import io
import os
import tarfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from PIL import Image

from .jpeg import parse_jpeg_sof, subsampling_code
from .renderer import (
    RenderConfig,
    render_blank_black_screen,
    render_letter_screen,
    render_preview_sheet,
    render_splash_screen,
    render_svb_screen,
)

MODE_TARGETS: Dict[str, Set[str]] = {
    "full": {"logo.jpg", "letter.jpg", "booting_warning.jpg", "svb_orange.jpg"},
    "no-red-warning": {"logo.jpg", "letter.jpg", "booting_warning.jpg"},
    "logo-only": {"logo.jpg"},
}


def _detect_tar_format(raw_header: bytes) -> int:
    """Detect GNU vs POSIX USTAR tar format from the first member header."""
    magic = raw_header[257:265]
    if magic == b"ustar  \x00":
        return tarfile.GNU_FORMAT
    if magic.startswith(b"ustar\x00"):
        return tarfile.USTAR_FORMAT
    return tarfile.GNU_FORMAT


def inspect_up_param(img_path: Path) -> Dict[str, Any]:
    """Inspect a Samsung up_param.img tar partition without modifying it."""
    raw_img = img_path.read_bytes()
    partition_size = len(raw_img)
    tar_magic = raw_img[257:265] if partition_size >= 512 else b""

    members_info: List[Dict[str, Any]] = []
    with tarfile.open(img_path, "r") as tf:
        members = tf.getmembers()
        for m in members:
            extracted = tf.extractfile(m)
            data = extracted.read() if extracted is not None else b""
            entry: Dict[str, Any] = {
                "name": m.name,
                "size": m.size,
                "mode": oct(m.mode),
                "uid": m.uid,
                "gid": m.gid,
                "uname": m.uname,
                "gname": m.gname,
                "offset": m.offset,
            }
            if data[:2] == b"\xff\xd8":
                jinfo = parse_jpeg_sof(data)
                entry["width"] = jinfo.width
                entry["height"] = jinfo.height
                entry["sof"] = jinfo.sof
                entry["components"] = jinfo.components
                entry["subsampling"] = subsampling_code(jinfo.components)
            members_info.append(entry)

        if members:
            last = members[-1]
            end_last = ((last.offset_data + last.size + 511) // 512) * 512
            nonzero_tail_bytes = sum(1 for b in raw_img[end_last:] if b != 0)
        else:
            nonzero_tail_bytes = 0

    return {
        "path": str(img_path),
        "partition_size": partition_size,
        "sha256": hashlib.sha256(raw_img).hexdigest(),
        "tar_magic": tar_magic.decode("latin1"),
        "member_count": len(members_info),
        "nonzero_tail_bytes": nonzero_tail_bytes,
        "members": members_info,
    }


def build_custom_up_param(
    backup_img: Path,
    output_img: Path,
    config: RenderConfig,
    mode: str = "full",
    preview_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Auto-detect specs from backup_img, render matching custom screens, and repack safely."""
    if mode not in MODE_TARGETS:
        raise ValueError(f"Unsupported mode {mode!r}; expected one of {sorted(MODE_TARGETS)}")
    if output_img.resolve() == backup_img.resolve():
        raise ValueError("Refusing to overwrite the original backup image")

    raw_backup = backup_img.read_bytes()
    partition_size = len(raw_backup)
    tar_format = _detect_tar_format(raw_backup[:512])
    target_names = MODE_TARGETS[mode]

    badge_cache: Dict[int, Image.Image] = {}
    replacements: Dict[str, bytes] = {}
    buf = io.BytesIO()

    with tarfile.open(backup_img, "r") as src_tar:
        members = src_tar.getmembers()
        if not members:
            raise ValueError(f"No tar members found in {backup_img}")

        with tarfile.open(fileobj=buf, mode="w", format=tar_format) as dst_tar:
            for m in members:
                extracted = src_tar.extractfile(m)
                if extracted is None:
                    raise ValueError(f"Non-regular member in up_param: {m.name}")
                orig_bytes = extracted.read()

                if m.name in target_names and orig_bytes[:2] == b"\xff\xd8":
                    jinfo = parse_jpeg_sof(orig_bytes)
                    subsamp = subsampling_code(jinfo.components)
                    if m.name == "logo.jpg":
                        payload = render_splash_screen(
                            jinfo.width,
                            jinfo.height,
                            subsamp,
                            config,
                            badge_cache,
                            original_bytes=orig_bytes,
                        )
                    elif m.name == "letter.jpg":
                        payload = render_letter_screen(
                            jinfo.width,
                            jinfo.height,
                            subsamp,
                            config,
                            badge_cache=badge_cache,
                        )
                    elif m.name == "booting_warning.jpg":
                        payload = render_blank_black_screen(jinfo.width, jinfo.height, subsamp)
                    elif m.name == "svb_orange.jpg":
                        payload = render_svb_screen(
                            jinfo.width,
                            jinfo.height,
                            subsamp,
                            config,
                            badge_cache,
                        )
                    else:
                        payload = orig_bytes
                    replacements[m.name] = payload
                else:
                    payload = orig_bytes

                info = tarfile.TarInfo(name=m.name)
                info.size = len(payload)
                info.mode = m.mode
                info.uid = m.uid
                info.gid = m.gid
                info.uname = m.uname
                info.gname = m.gname
                info.mtime = m.mtime
                info.type = tarfile.REGTYPE
                dst_tar.addfile(info, io.BytesIO(payload))

    if not replacements:
        raise ValueError(f"None of target screens {sorted(target_names)} were found in {backup_img}")

    tar_bytes = buf.getvalue()
    if len(tar_bytes) > partition_size:
        raise ValueError(
            f"Repacked tar payload ({len(tar_bytes):,} B) exceeds partition size ({partition_size:,} B)"
        )

    padded = tar_bytes + b"\x00" * (partition_size - len(tar_bytes))
    output_img.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_img.with_suffix(output_img.suffix + ".tmp")
    tmp_path.write_bytes(padded)
    os.replace(tmp_path, output_img)

    if preview_path is not None:
        title = f"up_param Custom Splash Preview — {config.name}" if config.name else "up_param Custom Splash Preview"
        render_preview_sheet(replacements, title, preview_path)

    return {
        "total_bytes": len(padded),
        "tar_payload_bytes": len(tar_bytes),
        "member_count": len(members),
        "replaced_files": sorted(replacements.keys()),
        "output_sha256": hashlib.sha256(padded).hexdigest(),
        "preview_path": str(preview_path) if preview_path is not None else None,
    }


def verify_up_param(
    backup_img: Path,
    custom_img: Path,
    replaced_names: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Independently verify binary layout, tar headers, untouched hashes, and baseline SOF0 JPEGs."""
    orig_raw = backup_img.read_bytes()
    cust_raw = custom_img.read_bytes()
    if len(cust_raw) != len(orig_raw):
        raise AssertionError(f"Partition size mismatch: custom={len(cust_raw)} vs backup={len(orig_raw)}")

    expected_magic = orig_raw[257:265]
    untouched_verified = 0
    replaced_verified: Dict[str, Dict[str, Any]] = {}

    with tarfile.open(backup_img, "r") as orig_tar, tarfile.open(custom_img, "r") as cust_tar:
        orig_members = orig_tar.getmembers()
        cust_members = cust_tar.getmembers()
        if [m.name for m in cust_members] != [m.name for m in orig_members]:
            raise AssertionError("Tar member names or ordering changed")

        for om, cm in zip(orig_members, cust_members):
            hdr_magic = cust_raw[cm.offset + 257 : cm.offset + 265]
            if hdr_magic != expected_magic:
                raise AssertionError(f"{cm.name}: tar magic {hdr_magic!r} != {expected_magic!r}")
            if (cm.mode, cm.uid, cm.gid, cm.uname, cm.gname) != (
                om.mode,
                om.uid,
                om.gid,
                om.uname,
                om.gname,
            ):
                raise AssertionError(f"{cm.name}: tar metadata mismatch")

            ob = orig_tar.extractfile(om).read()
            cb = cust_tar.extractfile(cm).read()
            same_hash = hashlib.sha256(cb).digest() == hashlib.sha256(ob).digest()

            if ob[:2] == b"\xff\xd8":
                oj = parse_jpeg_sof(ob)
                cj = parse_jpeg_sof(cb)
                if cj.sof != "SOF0":
                    raise AssertionError(f"{cm.name}: non-baseline JPEG marker {cj.sof} (S-Boot requires SOF0)")
                if (cj.width, cj.height) != (oj.width, oj.height):
                    raise AssertionError(
                        f"{cm.name}: dimensions {(cj.width, cj.height)} != stock {(oj.width, oj.height)}"
                    )
                if cj.components != oj.components:
                    raise AssertionError(
                        f"{cm.name}: chroma subsampling {cj.components} != stock {oj.components}"
                    )
                Image.open(io.BytesIO(cb)).verify()

            is_replaced = (cm.name in replaced_names) if replaced_names is not None else (not same_hash)
            if is_replaced:
                if replaced_names is not None and same_hash:
                    raise AssertionError(f"{cm.name}: expected replaced but hash matches backup")
                cj = parse_jpeg_sof(cb)
                replaced_verified[cm.name] = {
                    "size": len(cb),
                    "dims": (cj.width, cj.height),
                    "sof": cj.sof,
                    "comps": cj.components,
                }
            else:
                if not same_hash:
                    raise AssertionError(f"{cm.name}: untouched file SHA-256 mismatch")
                untouched_verified += 1

        last = cust_members[-1]
        end_last = ((last.offset_data + last.size + 511) // 512) * 512
        nonzero_tail_bytes = sum(1 for b in cust_raw[end_last:] if b != 0)
        if nonzero_tail_bytes != 0:
            raise AssertionError(f"Found {nonzero_tail_bytes} nonzero bytes past tar EOF")

    return {
        "total_bytes": len(cust_raw),
        "backup_sha256": hashlib.sha256(orig_raw).hexdigest(),
        "custom_sha256": hashlib.sha256(cust_raw).hexdigest(),
        "member_count": len(cust_members),
        "untouched_verified": untouched_verified,
        "replaced_verified": replaced_verified,
        "nonzero_tail_bytes": nonzero_tail_bytes,
        "tar_magic": expected_magic,
    }
