"""Command-line interface for samsung-up-param-customizer."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from .archive import build_custom_up_param, inspect_up_param, verify_up_param
from .renderer import RenderConfig


def _parse_hex_color(value: str) -> Tuple[int, int, int]:
    cleaned = value.strip().lstrip("#")
    if len(cleaned) != 6:
        raise argparse.ArgumentTypeError(f"Expected 6-digit hex color like #449FCC, got {value!r}")
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid hex color {value!r}") from exc


def _cmd_inspect(args: argparse.Namespace) -> int:
    report = inspect_up_param(Path(args.image))
    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    print(f"Image:          {report['path']}")
    print(f"Partition size: {report['partition_size']:,} bytes ({report['partition_size'] / (1024 * 1024):.2f} MiB)")
    print(f"SHA-256:        {report['sha256']}")
    print(f"Tar magic:      {report['tar_magic']!r}")
    print(f"Members:        {report['member_count']}")
    print(f"Nonzero tail:   {report['nonzero_tail_bytes']} bytes")
    print()
    print(f"{'FILENAME':26s} {'DIMS':>11s} {'SOF':>5s} {'SUBSAMP':>7s} {'SIZE':>10s} {'MODE':>6s} {'OWNER':>9s}")
    print("-" * 82)
    for m in report["members"]:
        dims = f"{m['width']}x{m['height']}" if "width" in m else "-"
        sof = m.get("sof", "-")
        subsamp_map = {0: "4:4:4", 1: "4:2:2", 2: "4:2:0"}
        subs = subsamp_map.get(m.get("subsampling"), "-") if "subsampling" in m else "-"
        owner = f"{m['uname']}:{m['gname']}"
        print(f"{m['name']:26s} {dims:>11s} {sof:>5s} {subs:>7s} {m['size']:10,d} {m['mode']:>6s} {owner:>9s}")
    return 0


def _cmd_build(args: argparse.Namespace) -> int:
    backup_img = Path(args.backup)
    output_img = Path(args.output)
    logo_path = Path(args.logo) if args.logo else None
    preview_path = Path(args.preview) if args.preview else None
    font_bold = Path(args.font_bold) if args.font_bold else None
    font_ui = Path(args.font_ui) if args.font_ui else None

    config = RenderConfig(
        name=args.name,
        logo_path=logo_path,
        cutout=args.cutout,
        font_bold=font_bold,
        font_ui=font_ui,
        accent_left=args.accent_left,
        accent_right=args.accent_right,
        badge_scale=args.badge_scale,
        keep_android_footer=args.keep_android_footer,
    )

    summary = build_custom_up_param(
        backup_img=backup_img,
        output_img=output_img,
        config=config,
        mode=args.mode,
        preview_path=preview_path,
    )
    report = verify_up_param(backup_img, output_img, replaced_names=set(summary["replaced_files"]))

    print("BUILD & VERIFICATION PASSED")
    print(f"  Backup image:  {backup_img} (untouched, SHA-256: {report['backup_sha256']})")
    print(f"  Output image:  {output_img} ({summary['total_bytes']:,} bytes)")
    print(f"  Output SHA256: {summary['output_sha256']}")
    print(f"  Tar payload:   {summary['tar_payload_bytes']:,} / {summary['total_bytes']:,} bytes")
    print(f"  Members:       {report['member_count']} total ({report['untouched_verified']} untouched verified)")
    for name, meta in report["replaced_verified"].items():
        w, h = meta["dims"]
        print(f"    - {name:22s} {w}x{h} {meta['sof']} comps={meta['comps']} ({meta['size']:,} B)")
    if preview_path is not None:
        print(f"  Preview sheet: {preview_path}")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    report = verify_up_param(Path(args.backup), Path(args.custom))
    print("VERIFICATION PASSED")
    print(f"  Partition size: {report['total_bytes']:,} bytes")
    print(f"  Backup SHA-256: {report['backup_sha256']}")
    print(f"  Custom SHA-256: {report['custom_sha256']}")
    print(f"  Tar magic:      {report['tar_magic']!r} (nonzero tail: {report['nonzero_tail_bytes']})")
    print(f"  Members:        {report['member_count']} total ({report['untouched_verified']} untouched matched)")
    for name, meta in report["replaced_verified"].items():
        w, h = meta["dims"]
        print(f"    - {name:22s} {w}x{h} {meta['sof']} comps={meta['comps']} ({meta['size']:,} B)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="up_param_customizer",
        description="Device-agnostic Samsung Exynos up_param boot splash customizer & safety verifier.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="Inspect any Samsung up_param.img tar partition.")
    p_inspect.add_argument("image", help="Path to up_param_backup.img")
    p_inspect.add_argument("--json", action="store_true", help="Output JSON report")
    p_inspect.set_defaults(func=_cmd_inspect)

    p_build = sub.add_parser("build", help="Generate and verify a custom up_param.img from a device backup.")
    p_build.add_argument("--backup", required=True, help="Original device up_param_backup.img (never modified)")
    p_build.add_argument("--output", required=True, help="Destination path for custom up_param.img")
    p_build.add_argument("--name", required=True, help="Display name rendered under the logo (e.g. 'Afnan Jamber')")
    p_build.add_argument("--logo", default=None, help="Path to logo PNG or JPG (optional; omit for text-only)")
    p_build.add_argument(
        "--mode",
        choices=["full", "no-red-warning", "logo-only"],
        default="full",
        help="Screens to customize: full (default), no-red-warning, or logo-only",
    )
    p_build.add_argument(
        "--cutout",
        choices=["auto", "circle", "none"],
        default="auto",
        help="Logo cutout mode: auto (preserves transparent PNG or cuts circular badge), circle, or none",
    )
    p_build.add_argument("--accent-left", type=_parse_hex_color, default=None, help="Left accent hex color (e.g. #449FCC)")
    p_build.add_argument("--accent-right", type=_parse_hex_color, default=None, help="Right accent hex color (e.g. #E53E49)")
    p_build.add_argument("--font-bold", default=None, help="Custom bold TTF/OTF font for display name")
    p_build.add_argument("--font-ui", default=None, help="Custom regular/medium TTF/OTF font for UI prompt")
    p_build.add_argument("--badge-scale", type=float, default=0.388, help="Badge width ratio relative to screen width")
    p_build.add_argument(
        "--keep-android-footer",
        action="store_true",
        help="Preserve stock 'Powered by android' bottom footer from original logo.jpg",
    )
    p_build.add_argument("--preview", default=None, help="Save a labeled contact-sheet preview JPEG")
    p_build.set_defaults(func=_cmd_build)

    p_verify = sub.add_parser("verify", help="Verify a custom up_param.img against its original device backup.")
    p_verify.add_argument("--backup", required=True, help="Original device up_param_backup.img")
    p_verify.add_argument("--custom", required=True, help="Custom up_param_custom.img to verify")
    p_verify.set_defaults(func=_cmd_verify)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, FileNotFoundError, AssertionError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
