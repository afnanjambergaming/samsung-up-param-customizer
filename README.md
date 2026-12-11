# Samsung `up_param` Boot Splash Customizer

[![CI](https://github.com/afnanjambergaming/samsung-up-param-customizer/actions/workflows/ci.yml/badge.svg)](https://github.com/afnanjambergaming/samsung-up-param-customizer/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](pyproject.toml)

A **device-agnostic, safety-verified Python CLI & Termux/Magisk toolkit** for customizing the static OLED boot splash screens inside Samsung Exynos `up_param` partitions — tested on **Galaxy S20 (`SM-G980F`)** and engineered to auto-adapt to **Galaxy S10 / S10e / S10+ (`Exynos 9820`)**, **S21**, **Note 10 / 20**, and other Exynos models.

![Visual Preview of Customized Samsung up_param Boot Screens](assets/boot_logo_preview.jpg)

> **Static Boot Splash vs. Boot Animation:**
> `up_param` controls the **static splash screen** drawn by Samsung's `S-Boot` bootloader immediately at power-on (before Android starts). It does **not** change the moving boot animation that plays afterward (`/system/media/bootsamsung.qmg`).

---

## Why This Exists

Editing Samsung's `up_param` partition manually with image editors or GUI tar apps commonly causes a **black boot screen** or bootloader hang because `S-Boot` enforces strict binary constraints:

1. **Baseline DCT (`SOF0`) JPEGs only** — saving a progressive JPEG (`SOF2`) breaks bootloader decoding.
2. **Exact native resolution & chroma subsampling** — `logo.jpg` on S20 is `1440×3200` (`4:4:4`), whereas S10/S10+ uses `1440×3040` and S10e uses `1080×2280`.
3. **Exact GNU POSIX tar (`ustar  \0`) headers, member order, `0444` / `dpi:dpi` metadata, and zero-padded partition size** (typically 4–12 MiB depending on device).
4. **White-halo cutout artifacts** — pasting a circular JPEG logo directly onto OLED black leaves an ugly white box or pale-pink fringe.

This tool reads your own device's `up_param` backup first, **auto-detects every dimension, subsampling mode, tar header format, and partition byte size**, renders proportionally scaled OLED-black screens, repacks atomically, and runs an independent byte-level verifier before you ever flash.

---

## Features

- **Device-Agnostic Auto-Detection:** Works across Galaxy **S10e (`1080×2280`)**, **S10 / S10+ (`1440×3040`)**, **S20 (`1440×3200`)**, **S21**, **Note 10/20**, etc. Gracefully adapts if optional screens (such as `letter.jpg`) are absent on a given firmware.
- **Smart Circular & Transparent Logo Cutout (`--cutout auto|circle|none`):**
  - Preserves existing alpha channels on transparent PNGs automatically.
  - Fits circular badges on white/light backgrounds using **opposite-ray solid-rim geometry** + **4× supersampled alpha masking** — eliminating both white square corners and uneven rim clipping.
- **Auto Brand Accent Extraction:** Extracts two harmonious vivid colors from your logo for the subtle OLED accent divider (or override with `--accent-left` / `--accent-right`).
- **3 Customization Modes (`--mode`):**
  - `full` *(default)* — Customizes `logo.jpg`, `letter.jpg` (if present), blanks the red `booting_warning.jpg` overlay to pure `#000000`, and replaces the yellow `svb_orange.jpg` screen with a clean dark branded screen keeping a subtle *"PRESS POWER KEY TO CONTINUE"* cue.
  - `no-red-warning` — Updates `logo.jpg` + `letter.jpg` and blanks `booting_warning.jpg`, keeping stock `svb_orange.jpg`.
  - `logo-only` — Replaces only `logo.jpg` and leaves all warning screens stock.
- **Zero-Install Termux Support:** Pure Python + Pillow (no `numpy`) with bundled SIL OFL 1.1 `Plus Jakarta Sans` fonts (`124 KB`).
- **Safety-Gated Magisk Scripts (`scripts/`):** One-command Termux setup, SHA-256 verified backup, and pre/post-flash SHA-256 verification.

---

## Quickstart: Magisk-Rooted Galaxy S10 / S20 (Termux)

> **Warning:** Modifying bootloader partitions carries inherent risk. Always keep an untouched backup copy of `up_param` off your phone (PC, SD card, or cloud) before flashing. See [docs/RECOVERY.md](docs/RECOVERY.md) for TWRP, `dd`, and Odin recovery steps.

### 1. Clone & Install Prerequisites in Termux

```bash
pkg install -y git
git clone https://github.com/afnanjambergaming/samsung-up-param-customizer.git
cd samsung-up-param-customizer
bash scripts/termux_setup.sh
```

*(If Termux cannot see `/sdcard`, run `termux-setup-storage` once.)*

### 2. Back Up Your Device's Original `up_param` Partition

```bash
bash scripts/backup_up_param.sh
```

This automatically locates `/dev/block/by-name/up_param` (including Exynos 9820 S10 `13d60000.ufs` and Exynos 990 S20 `13100000.ufs` paths), dumps it into `backups/up_param_backup_<MODEL>_<TIMESTAMP>.img`, verifies the dump SHA-256 bit-for-bit against the live block device, and prints a full `inspect` table.

### 3. Build & Preview Your Custom `up_param` Image

```bash
python3 up_param_customizer.py build \
  --backup backups/up_param_backup_<MODEL>_<TIMESTAMP>.img \
  --output out/up_param_custom.img \
  --logo /sdcard/Download/my_logo.jpg \
  --name "Your Name" \
  --mode full \
  --preview /sdcard/Download/boot_logo_preview.jpg
```

Open `/sdcard/Download/boot_logo_preview.jpg` in your Gallery app to visually inspect every generated screen before flashing!

### 4. Flash Safely (with Automatic Pre-Flash & Post-Flash Verification)

```bash
bash scripts/flash_up_param.sh \
  backups/up_param_backup_<MODEL>_<TIMESTAMP>.img \
  out/up_param_custom.img
```

`flash_up_param.sh` will:
1. Run `up_param_customizer.py verify` (checks `SOF0` baseline JPEGs, exact dimensions, chroma subsampling, tar format, 0 tail bytes, and SHA-256 of all untouched images).
2. Confirm `up_param_custom.img` byte length **exactly equals** the live `up_param` partition byte length.
3. Require you to type `FLASH` explicitly before writing.
4. Write via `dd ... bs=4096 && sync`, then immediately re-hash `/dev/block/by-name/up_param` to prove a bit-for-bit match before you reboot.

*(Prefer TWRP? Copy `out/up_param_custom.img` to internal storage → TWRP → **Install** → **Install Image** → select `up_param_custom.img` → pick **Up_Param** → Swipe.)*

---

## CLI Reference

You can run either `python3 up_param_customizer.py <command>` (zero-install) or `pip install -e .` and run `up-param-customizer <command>`.

### `inspect`
Inspects any Samsung `up_param` partition image read-only:
```bash
python3 up_param_customizer.py inspect backups/up_param_backup.img
python3 up_param_customizer.py inspect backups/up_param_backup.img --json
```

### `build`
| Option | Default | Description |
|---|---|---|
| `--backup` | *(required)* | Original untouched `up_param` dump (never modified) |
| `--output` | *(required)* | Destination path for custom `.img` |
| `--name` | *(required)* | Display name rendered under the logo |
| `--logo` | `None` | Path to PNG or JPG logo (omit for clean text-only OLED splash) |
| `--mode` | `full` | `full`, `no-red-warning`, or `logo-only` |
| `--cutout` | `auto` | `auto` (preserves transparent PNG or cuts circular badge), `circle`, or `none` |
| `--accent-left` | *auto* | Left accent divider hex color (e.g. `#449FCC`) |
| `--accent-right` | *auto* | Right accent divider hex color (e.g. `#E53E49`) |
| `--font-bold` | *bundled* | Custom bold TTF/OTF font path (defaults to bundled `PlusJakartaSans-700.ttf`) |
| `--font-ui` | *bundled* | Custom UI TTF/OTF font path (defaults to bundled `PlusJakartaSans-400.ttf`) |
| `--badge-scale` | `0.388` | Logo width ratio relative to screen width |
| `--keep-android-footer` | `False` | Keep stock *"Powered by android"* strip from original `logo.jpg` |
| `--preview` | `None` | Save a labeled side-by-side contact-sheet JPEG preview |

### `verify`
Independently audits any custom image against its original backup:
```bash
python3 up_param_customizer.py verify \
  --backup backups/up_param_backup.img \
  --custom out/up_param_custom.img
```

---

## Supported Devices & Compatibility

| Device Family | SoC | Partition | Typical `logo.jpg` Size | Status |
|---|---|---|---|---|
| **Galaxy S20 / S20+ / S20 Ultra** (`SM-G980F` etc.) | Exynos 990 | `up_param` (8 MiB) | `1440×3200` | Hardware-verified on `SM-G980F` |
| **Galaxy S10 / S10+** (`SM-G973F` / `SM-G975F`) | Exynos 9820 | `up_param` | `1440×3040` | Auto-detected & CI fixture-tested |
| **Galaxy S10e** (`SM-G970F`) | Exynos 9820 | `up_param` | `1080×2280` | Auto-detected & CI fixture-tested |
| **Other Samsung Exynos** (S21, Note 10/20, A-series) | Exynos | `up_param` | Auto-detected | Run `inspect` first to confirm GNU/USTAR tar + `SOF0` JPEGs |
| **Qualcomm Snapdragon Samsung** | Snapdragon | `param` (non-tar / signed) | N/A | **Not supported** |

---

## Running Tests Locally

All tests use synthetic S10 and S20 `up_param` fixtures generated at runtime (no copyrighted Samsung firmware files are stored in this repository):

```bash
python3 -m unittest discover -s tests -v
bash -n scripts/*.sh
```

---

## Documentation

- [docs/TECHNICAL_DETAILS.md](docs/TECHNICAL_DETAILS.md) — Samsung `S-Boot` JPEG `SOF0` requirements, GNU tar layout, Galaxy S10 vs S20 partition specs, and circular rim cutout geometry.
- [docs/RECOVERY.md](docs/RECOVERY.md) — Restoring stock `up_param` via Magisk `dd`, TWRP, or Samsung Odin Download Mode.

---

## License

- Source code: [MIT License](LICENSE)
- Bundled `Plus Jakarta Sans` fonts (`assets/fonts/`): [SIL Open Font License 1.1](assets/fonts/OFL.txt)
