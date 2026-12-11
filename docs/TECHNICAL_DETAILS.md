# Technical Details — Samsung Exynos `up_param` Internals

## 1. What Is `up_param`?

On Samsung Exynos devices (Galaxy S10, S20, S21, Note 10/20, and many Exynos A-series phones), `up_param` is a raw block partition containing an uncompressed **GNU POSIX tar archive** (`ustar  \0` magic at byte offset `257..265`) zero-padded to the full partition length (commonly `8,388,608` bytes = 8 MiB, though some devices use 4–12 MiB).

Samsung's primary bootloader (`S-Boot`) locates images inside `up_param` by exact filename (e.g., `logo.jpg`, `svb_orange.jpg`, `booting_warning.jpg`, `download.jpg`, `lpm.jpg`) and renders them directly to the display framebuffer before the Linux kernel or Android boots.

### Verified Galaxy S20 (`SM-G980F`, Exynos 990) Reference Layout
- **Partition:** `/dev/block/by-name/up_param` (`8,388,608` bytes exact)
- **Tar format:** GNU POSIX tar (`b'ustar  \x00'`), 27 regular files, permissions `0444`, owner `dpi:dpi` (`1000:1000`), `0` nonzero trailing bytes after tar EOF.
- **Boot-path screens:**
  - `logo.jpg` — `1440×3200`, 8-bit RGB, Baseline DCT `SOF0`, `4:4:4` chroma subsampling (`[(1,1,1),(2,1,1),(3,1,1)]`)
  - `letter.jpg` — `1440×3200`, 8-bit RGB, Baseline DCT `SOF0`, `4:2:0` chroma subsampling (`[(1,2,2),(2,1,1),(3,1,1)]`)
  - `svb_orange.jpg` — `1248×2400`, 8-bit RGB, Baseline DCT `SOF0`, `4:2:0` (unlocked bootloader *"PRESS POWER KEY TO CONTINUE"* prompt)
  - `booting_warning.jpg` — `1248×584`, 8-bit RGB, Baseline DCT `SOF0`, `4:2:0` (red warning banner overlaid on `logo.jpg` when unlocked)
- **Untouched system screens (23 files):** `download.jpg`, `download_error.jpg`, `warning.jpg`, `warning_svb.jpg`, `secure_error.jpg`, `device_lock.jpg`, `device_unlock.jpg`, `broken_cable.jpg`, `low_battery_alert.jpg`, `lpm.jpg`, `android_logo.jpg`, `setting_logo.jpg`, `SUD_0.jpg`..`SUD_10.jpg`.

### Galaxy S10 Family (`Exynos 9820`) Differences
Galaxy S10 / S10+ (`SM-G973F` / `SM-G975F`) and S10e (`SM-G970F`) differ from S20 in several ways:
- Block path may be `/dev/block/by-name/up_param` or `/dev/block/platform/13d60000.ufs/by-name/up_param`.
- `logo.jpg` uses 19:9 dimensions (`1440×3040` on S10/S10+, `1080×2280` on S10e) instead of S20's 20:9 `1440×3200`.
- `letter.jpg` may not exist on all S10 firmware builds; `svb_orange.jpg` and `booting_warning.jpg` can also have different pixel dimensions and `4:2:0` subsampling.

Because `archive.py` parses every member's header directly from the device's own `up_param_backup.img`, dimensions, subsampling, tar format, partition size, and present filenames are matched dynamically rather than hardcoded.

---

## 2. Samsung `S-Boot` JPEG Decoder Constraints

`S-Boot`'s embedded JPEG decoder is intentionally minimal. Breaking any of the constraints below can produce a blank black boot screen or hang early boot:

| Constraint | Required Value | Enforced By |
|---|---|---|
| Frame type (SOF marker) | **Baseline DCT `SOF0` (`0xFFC0`)** — NEVER `SOF2` progressive or arithmetic `SOF9+` | `jpeg.py` (`progressive=False`) + `verify_up_param` |
| Color space | 8-bit RGB (`YCbCr`, 3 components) — no CMYK or grayscale | `encode_baseline_jpeg` |
| Huffman tables | Standard non-optimized (`optimize=False`) | `encode_baseline_jpeg` |
| Dimensions | Exact `(width, height)` matching stock member | `build_custom_up_param` + `verify_up_param` |
| Chroma subsampling | Exact component sampling factors matching stock member (`4:4:4` or `4:2:0`) | `subsampling_code` + `verify_up_param` |
| Archive size | Tar payload + 1024 B EOF blocks `<= partition_size`, zero-padded to exact `partition_size` | `build_custom_up_param` + `verify_up_param` |

---

## 3. Halo-Free Circular Logo Cutout Algorithm

Circular JPEG badges exported on white/light backgrounds (e.g., `(247, 247, 247)`) have two subtle traps when placed onto `#000000` OLED black:
1. **Anti-aliased pale fringe:** The outermost 2–3 px of the badge are blended with white, creating a visible pink/gray halo on OLED black if masked at the outer bounding box.
2. **Center skew & double-choking:** A simple threshold bounding box can be skewed by ~1 px, and applying both a generous crop inset and a padded alpha mask clips away thin colored border rings unevenly.

`cutout.py` solves both cleanly:
1. Measures the 4-corner background color reference.
2. Casts 90 opposite-ray pairs (`0°..178°` vs `180°..358°`) inward to find the exact outermost solid-foreground perimeter (`L1 distance from background > 190`).
3. Computes the unbiased midpoint `(cx, cy)` and 5th-percentile solid outer radius `r_solid_min`, applying a single tight choke (`r_solid_min - 0.75 px`).
4. Resamples with `LANCZOS` + subtle `UnsharpMask`, then applies a **4× supersampled circular alpha mask** with minimal `0.5 px` anti-alias inset.
