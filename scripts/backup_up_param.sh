#!/usr/bin/env bash
# Safely detect and back up the live Samsung Exynos up_param partition via Magisk root (su).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
OUT_DIR="${1:-$REPO_ROOT/backups}"

sq() {
  printf "'%s'" "${1//\'/\'\\\'\'}"
}

find_up_param_block() {
  local candidate cand_q found found_q
  for candidate in \
    /dev/block/by-name/up_param \
    /dev/block/bootdevice/by-name/up_param \
    /dev/block/platform/13d60000.ufs/by-name/up_param \
    /dev/block/platform/13100000.ufs/by-name/up_param; do
    cand_q="$(sq "$candidate")"
    if su -c "[ -b $cand_q ]" 2>/dev/null; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  found="$(su -c 'find /dev/block -name up_param 2>/dev/null | head -n 1' || true)"
  if [ -n "$found" ]; then
    found_q="$(sq "$found")"
    if su -c "[ -b $found_q ]" 2>/dev/null; then
      printf '%s\n' "$found"
      return 0
    fi
  fi
  return 0
}

if ! command -v su >/dev/null 2>&1; then
  echo "ERROR: 'su' not found. This script requires a Magisk-rooted Samsung Exynos device." >&2
  exit 1
fi

BLOCK_DEV="$(find_up_param_block)"
if [ -z "$BLOCK_DEV" ]; then
  echo "ERROR: Could not locate a valid up_param block device. Confirm your device is a Samsung Exynos model." >&2
  exit 1
fi
BLOCK_Q="$(sq "$BLOCK_DEV")"
if ! su -c "[ -b $BLOCK_Q ]" 2>/dev/null; then
  echo "ERROR: $BLOCK_DEV is not a block device." >&2
  exit 1
fi

MODEL="$(/system/bin/getprop ro.product.model 2>/dev/null | tr -cd 'A-Za-z0-9_-' || echo 'samsung')"
[ -z "$MODEL" ] && MODEL="samsung"
STAMP="$(date +%Y%m%d_%H%M%S)"
mkdir -p "$OUT_DIR"
OUT_FILE="$OUT_DIR/up_param_backup_${MODEL}_${STAMP}.img"
OUT_Q="$(sq "$OUT_FILE")"

PART_BYTES="$(su -c "blockdev --getsize64 $BLOCK_Q 2>/dev/null || wc -c < $BLOCK_Q" | tr -d '[:space:]')"
if ! [[ "$PART_BYTES" =~ ^[1-9][0-9]*$ ]]; then
  echo "ERROR: Failed to determine valid numeric size for $BLOCK_DEV (got: '$PART_BYTES')." >&2
  exit 1
fi

echo "Device model:     $MODEL"
echo "Block device:     $BLOCK_DEV"
echo "Partition size:   $PART_BYTES bytes"
echo "Backup target:    $OUT_FILE"

su -c "dd if=$BLOCK_Q of=$OUT_Q bs=4096 2>/dev/null && sync"
# Best-effort ownership/permissions (FUSE/sdcardfs on /sdcard rejects chown).
su -c "chown $(id -u):$(id -g) $OUT_Q 2>/dev/null || true; chmod 0644 $OUT_Q 2>/dev/null || true"

LIVE_SHA="$(su -c "sha256sum $BLOCK_Q" | awk '{print $1}')"
FILE_SHA="$(sha256sum "$OUT_FILE" | awk '{print $1}')"

if ! [[ "$LIVE_SHA" =~ ^[0-9a-fA-F]{64}$ ]] || ! [[ "$FILE_SHA" =~ ^[0-9a-fA-F]{64}$ ]]; then
  echo "ERROR: Invalid SHA-256 digest returned (Live='$LIVE_SHA' File='$FILE_SHA')." >&2
  exit 1
fi

if [ "$LIVE_SHA" != "$FILE_SHA" ]; then
  echo "ERROR: SHA-256 mismatch after dump! Live=$LIVE_SHA File=$FILE_SHA" >&2
  exit 1
fi

echo "Backup SHA-256:   $FILE_SHA (verified bit-for-bit match)"
echo ""
python3 "$REPO_ROOT/up_param_customizer.py" inspect "$OUT_FILE"
echo ""
echo "IMPORTANT: Copy $OUT_FILE off your phone (PC/cloud/SD card) before flashing!"
