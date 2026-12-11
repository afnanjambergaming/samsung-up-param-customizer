#!/usr/bin/env bash
# Safely detect and back up the live Samsung Exynos up_param partition via Magisk root (su).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
OUT_DIR="${1:-$REPO_ROOT/backups}"

find_up_param_block() {
  local candidate
  for candidate in \
    /dev/block/by-name/up_param \
    /dev/block/bootdevice/by-name/up_param \
    /dev/block/platform/13d60000.ufs/by-name/up_param \
    /dev/block/platform/13100000.ufs/by-name/up_param; do
    if su -c "[ -e '$candidate' ]" 2>/dev/null; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  su -c 'find /dev/block -name up_param 2>/dev/null | head -n 1' || true
}

if ! command -v su >/dev/null 2>&1; then
  echo "ERROR: 'su' not found. This script requires a Magisk-rooted Samsung Exynos device." >&2
  exit 1
fi

BLOCK_DEV="$(find_up_param_block)"
if [ -z "$BLOCK_DEV" ]; then
  echo "ERROR: Could not locate up_param block device. Confirm your device is a Samsung Exynos model." >&2
  exit 1
fi

MODEL="$(/system/bin/getprop ro.product.model 2>/dev/null | tr -cd 'A-Za-z0-9_-' || echo 'samsung')"
[ -z "$MODEL" ] && MODEL="samsung"
STAMP="$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT_DIR"
OUT_FILE="$OUT_DIR/up_param_backup_${MODEL}_${STAMP}.img"

PART_BYTES="$(su -c "blockdev --getsize64 '$BLOCK_DEV' 2>/dev/null || wc -c < '$BLOCK_DEV'")"
echo "Device model:     $MODEL"
echo "Block device:     $BLOCK_DEV"
echo "Partition size:   $PART_BYTES bytes"
echo "Backup target:    $OUT_FILE"

su -c "dd if='$BLOCK_DEV' of='$OUT_FILE' bs=4096 status=none && sync"
su -c "chown $(id -u):$(id -g) '$OUT_FILE' && chmod 0644 '$OUT_FILE'"

LIVE_SHA="$(su -c "sha256sum '$BLOCK_DEV'" | awk '{print $1}')"
FILE_SHA="$(sha256sum "$OUT_FILE" | awk '{print $1}')"

if [ "$LIVE_SHA" != "$FILE_SHA" ]; then
  echo "ERROR: SHA-256 mismatch after dump! Live=$LIVE_SHA File=$FILE_SHA" >&2
  exit 1
fi

echo "Backup SHA-256:   $FILE_SHA (verified bit-for-bit match)"
echo ""
python3 "$REPO_ROOT/up_param_customizer.py" inspect "$OUT_FILE"
echo ""
echo "IMPORTANT: Copy $OUT_FILE off your phone (PC/cloud/SD card) before flashing!"
