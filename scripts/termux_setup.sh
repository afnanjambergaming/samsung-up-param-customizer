#!/usr/bin/env bash
# Install Termux prerequisites for samsung-up-param-customizer on Magisk-rooted Galaxy S10/S20/Exynos devices.
set -euo pipefail

echo "[1/3] Updating Termux packages..."
pkg update -y

echo "[2/3] Installing python, python-pillow, git, and coreutils..."
pkg install -y python python-pillow git coreutils

echo "[3/3] Verifying Pillow & Python..."
python3 -c 'import sys, PIL; print(f"Python {sys.version.split()[0]} | Pillow {PIL.__version__}")'

echo ""
echo "Setup complete!"
echo "If you have not granted Termux access to internal storage yet, run:"
echo "  termux-setup-storage"
