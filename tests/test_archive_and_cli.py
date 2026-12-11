import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Tuple

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from tests.test_jpeg_and_cutout import _make_synthetic_circular_badge
from up_param_customizer.archive import (
    build_custom_up_param,
    inspect_up_param,
    verify_up_param,
)
from up_param_customizer.jpeg import encode_baseline_jpeg
from up_param_customizer.renderer import RenderConfig


def make_synthetic_up_param(
    out_path: Path,
    members: Dict[str, Tuple[int, int, int, Tuple[int, int, int]]],
    partition_size: int = 4 * 1024 * 1024,
    tar_format: int = tarfile.GNU_FORMAT,
) -> None:
    """Create a realistic synthetic Samsung up_param.img tar padded with zero bytes."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tar_format) as tf:
        for name, (w, h, subsamp, fill) in members.items():
            im = Image.new("RGB", (w, h), fill)
            d = ImageDraw.Draw(im)
            d.rectangle([w // 4, h // 3, (w * 3) // 4, (h * 2) // 3], outline=(240, 240, 240), width=4)
            raw = encode_baseline_jpeg(im, quality=88, subsampling=subsamp)
            info = tarfile.TarInfo(name=name)
            info.size = len(raw)
            info.mode = 0o444
            info.uid = 1000
            info.gid = 1000
            info.uname = "dpi"
            info.gname = "dpi"
            info.mtime = 1728875233
            info.type = tarfile.REGTYPE
            tf.addfile(info, io.BytesIO(raw))
    tar_bytes = buf.getvalue()
    assert len(tar_bytes) <= partition_size
    out_path.write_bytes(tar_bytes + b"\x00" * (partition_size - len(tar_bytes)))


class TestArchiveEngine(unittest.TestCase):
    def test_s10_fixture_missing_letter_jpg_builds_and_verifies_cleanly(self):
        """Galaxy S10 (1440x3040, 4 MiB, no letter.jpg) auto-adapts without hardcoding S20 specs."""
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            backup = td_p / "s10_up_param_backup.img"
            custom = td_p / "s10_up_param_custom.img"
            logo_p = td_p / "badge.jpg"
            preview = td_p / "preview.jpg"
            _make_synthetic_circular_badge(logo_p)

            s10_members = {
                "download.jpg": (1080, 1020, 2, (0, 120, 140)),
                "svb_orange.jpg": (1080, 2280, 2, (15, 10, 0)),
                "booting_warning.jpg": (1080, 520, 2, (40, 0, 0)),
                "logo.jpg": (1440, 3040, 2, (0, 0, 0)),
                "lpm.jpg": (640, 640, 2, (0, 30, 0)),
            }
            make_synthetic_up_param(backup, s10_members, partition_size=4 * 1024 * 1024)
            orig_sha = hashlib.sha256(backup.read_bytes()).hexdigest()

            inspected = inspect_up_param(backup)
            self.assertEqual(inspected["partition_size"], 4 * 1024 * 1024)
            self.assertEqual(inspected["member_count"], 5)
            self.assertEqual(inspected["nonzero_tail_bytes"], 0)

            cfg = RenderConfig(name="Afnan Jamber", logo_path=logo_p)
            summary = build_custom_up_param(backup, custom, cfg, mode="full", preview_path=preview)
            self.assertEqual(summary["total_bytes"], 4 * 1024 * 1024)
            self.assertEqual(sorted(summary["replaced_files"]), ["booting_warning.jpg", "logo.jpg", "svb_orange.jpg"])
            self.assertTrue(preview.exists())
            self.assertEqual(hashlib.sha256(backup.read_bytes()).hexdigest(), orig_sha)

            report = verify_up_param(backup, custom)
            self.assertEqual(report["member_count"], 5)
            self.assertEqual(report["untouched_verified"], 2)
            self.assertEqual(sorted(report["replaced_verified"].keys()), ["booting_warning.jpg", "logo.jpg", "svb_orange.jpg"])
            self.assertEqual(report["replaced_verified"]["logo.jpg"]["dims"], (1440, 3040))
            self.assertEqual(report["nonzero_tail_bytes"], 0)

    def test_s20_fixture_modes_no_red_warning_and_logo_only(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            backup = td_p / "s20_up_param_backup.img"
            logo_p = td_p / "badge.jpg"
            _make_synthetic_circular_badge(logo_p)

            s20_members = {
                "letter.jpg": (1440, 3200, 2, (0, 0, 0)),
                "svb_orange.jpg": (1248, 2400, 2, (10, 10, 0)),
                "booting_warning.jpg": (1248, 584, 2, (30, 0, 0)),
                "logo.jpg": (1440, 3200, 0, (0, 0, 0)),
                "download.jpg": (1440, 1360, 2, (0, 140, 150)),
            }
            make_synthetic_up_param(backup, s20_members, partition_size=8 * 1024 * 1024)
            cfg = RenderConfig(name="Afnan Jamber", logo_path=logo_p)

            out_nored = td_p / "nored.img"
            sum_nored = build_custom_up_param(backup, out_nored, cfg, mode="no-red-warning")
            self.assertEqual(sorted(sum_nored["replaced_files"]), ["booting_warning.jpg", "letter.jpg", "logo.jpg"])
            rep_nored = verify_up_param(backup, out_nored)
            self.assertEqual(rep_nored["untouched_verified"], 2)

            out_logo = td_p / "logoonly.img"
            sum_logo = build_custom_up_param(backup, out_logo, cfg, mode="logo-only")
            self.assertEqual(sum_logo["replaced_files"], ["logo.jpg"])
            rep_logo = verify_up_param(backup, out_logo)
            self.assertEqual(rep_logo["untouched_verified"], 4)
            self.assertEqual(rep_logo["replaced_verified"]["logo.jpg"]["comps"], [(1, 1, 1), (2, 1, 1), (3, 1, 1)])

    def test_refuses_backup_overwrite_and_rejects_progressive_sof2(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            backup = td_p / "backup.img"
            make_synthetic_up_param(backup, {"logo.jpg": (720, 1280, 2, (0, 0, 0))}, partition_size=1024 * 1024)
            cfg = RenderConfig(name="Test", logo_path=None)

            with self.assertRaises(ValueError):
                build_custom_up_param(backup, backup, cfg, mode="logo-only")

            # Craft a tampered image with progressive SOF2 logo.jpg
            bad = td_p / "bad_progressive.img"
            buf = io.BytesIO()
            prog_buf = io.BytesIO()
            Image.new("RGB", (720, 1280), (0, 0, 0)).save(prog_buf, format="JPEG", progressive=True)
            prog_bytes = prog_buf.getvalue()
            with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tf:
                info = tarfile.TarInfo(name="logo.jpg")
                info.size = len(prog_bytes)
                info.mode = 0o444
                info.uid = 1000
                info.gid = 1000
                info.uname = "dpi"
                info.gname = "dpi"
                info.mtime = 1728875233
                info.type = tarfile.REGTYPE
                tf.addfile(info, io.BytesIO(prog_bytes))
            raw = buf.getvalue()
            bad.write_bytes(raw + b"\x00" * (1024 * 1024 - len(raw)))

            with self.assertRaises(AssertionError):
                verify_up_param(backup, bad, replaced_names={"logo.jpg"})


class TestCliEndToEnd(unittest.TestCase):
    def test_cli_inspect_build_and_verify_on_s10_fixture(self):
        runner = REPO_ROOT / "up_param_customizer.py"
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            backup = td_p / "s10_backup.img"
            custom = td_p / "s10_custom.img"
            preview = td_p / "s10_preview.jpg"
            logo_p = td_p / "badge.jpg"
            _make_synthetic_circular_badge(logo_p)
            make_synthetic_up_param(
                backup,
                {
                    "logo.jpg": (1440, 3040, 2, (0, 0, 0)),
                    "svb_orange.jpg": (1080, 2280, 2, (15, 10, 0)),
                    "booting_warning.jpg": (1080, 520, 2, (40, 0, 0)),
                    "download.jpg": (1080, 1020, 2, (0, 100, 120)),
                },
                partition_size=4 * 1024 * 1024,
            )

            res_inspect = subprocess.run(
                [sys.executable, str(runner), "inspect", str(backup), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_inspect.returncode, 0, res_inspect.stderr)
            data = json.loads(res_inspect.stdout)
            self.assertEqual(data["partition_size"], 4 * 1024 * 1024)
            self.assertEqual(data["member_count"], 4)

            res_build = subprocess.run(
                [
                    sys.executable,
                    str(runner),
                    "build",
                    "--backup",
                    str(backup),
                    "--output",
                    str(custom),
                    "--logo",
                    str(logo_p),
                    "--name",
                    "Afnan Jamber",
                    "--accent-left",
                    "#449FCC",
                    "--accent-right",
                    "#E53E49",
                    "--preview",
                    str(preview),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_build.returncode, 0, res_build.stderr)
            self.assertTrue(custom.exists())
            self.assertTrue(preview.exists())

            res_verify = subprocess.run(
                [
                    sys.executable,
                    str(runner),
                    "verify",
                    "--backup",
                    str(backup),
                    "--custom",
                    str(custom),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_verify.returncode, 0, res_verify.stderr)
            self.assertIn("VERIFICATION PASSED", res_verify.stdout)

    def test_magisk_scripts_enforce_quoting_toybox_compat_and_block_guards(self):
        backup_sh = (REPO_ROOT / "scripts" / "backup_up_param.sh").read_text(encoding="utf-8")
        flash_sh = (REPO_ROOT / "scripts" / "flash_up_param.sh").read_text(encoding="utf-8")

        for name, text in [("backup_up_param.sh", backup_sh), ("flash_up_param.sh", flash_sh)]:
            self.assertNotIn("status=none", text, f"{name}: toybox <0.8.4 on Android 9/10 S10 rejects status=none")
            self.assertIn("sq()", text, f"{name}: missing single-quote escaping helper sq()")
            for line in text.splitlines():
                if "su -c" in line:
                    self.assertNotIn("'$", line, f"{name}: raw single-quoted variable inside su -c: {line}")
            self.assertIn("[ -b ", text, f"{name}: missing block-device [ -b ] check")
            self.assertIn("[0-9a-fA-F]{64}", text, f"{name}: missing 64-hex SHA-256 validation")

        self.assertIn("|| true", backup_sh, "backup_up_param.sh must tolerate chown failure on /sdcard FUSE")
        self.assertIn("^[1-9][0-9]*$", flash_sh, "flash_up_param.sh must assert positive integer byte sizes")


if __name__ == "__main__":
    unittest.main()
