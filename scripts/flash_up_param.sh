#!/usr/bin/env bash
# Safety-gated Magisk flasher for Samsung Exynos up_param: verifies invariants, confirms byte size, flashes, and verifies live SHA-256.
set -euo pipefail

if [ "$#" -ne 2 ]; then
  echo "Usage: $0 <up_param_backup.img> <up_param_custom.img>" >&2
  exit 2
fi

BACKUP_IMG="$1"
CUSTOM_IMG="$2"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

if [ ! -f "$BACKUP_IMG" ] || [ ! -f "$CUSTOM_IMG" ]; then
  echo "ERROR: Both backup and custom .img files must exist." >&2
  exit 1
fi

if ! command -v su >/dev/null 2>&1; then
  echo "ERROR: 'su' not found. Magisk root is required to flash /dev/block/by-name/up_param." >&2
  exit 1
fi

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

echo "[1/4] Running strict bootloader-safety verification..."
python3 "$REPO_ROOT/up_param_customizer.py" verify --backup "$BACKUP_IMG" --custom "$CUSTOM_IMG"

BLOCK_DEV="$(find_up_param_block)"
if [ -z "$BLOCK_DEV" ]; then
  echo "ERROR: Could not locate live up_param block device." >&2
  exit 1
fi

echo "[2/4] Verifying live partition size match..."
LIVE_BYTES="$(su -c "blockdev --getsize64 '$BLOCK_DEV' 2>/dev/null || wc -c < '$BLOCK_DEV'")"
CUSTOM_BYTES="$(wc -c < "$CUSTOM_IMG" | tr -d '[:space:]')"
if [ "$LIVE_BYTES" != "$CUSTOM_BYTES" ]; then
  echo "ERROR: Size mismatch! Live $BLOCK_DEV is $LIVE_BYTES B, custom image is $CUSTOM_BYTES B. Refusing to flash." >&2
  exit 1
fi

CUSTOM_SHA="$(sha256sum "$CUSTOM_IMG" | awk '{print $1}')"
LIVE_SHA_BEFORE="$(su -c "sha256sum '$BLOCK_DEV'" | awk '{print $1}')"
REAL_DEV="$(su -c "readlink -f '$BLOCK_DEV' 2>/dev/null || echo '$BLOCK_DEV'")"

echo ""
echo "Target partition: $BLOCK_DEV -> $REAL_DEV ($LIVE_BYTES bytes)"
echo "Current live SHA: $LIVE_SHA_BEFORE"
echo "New image SHA:    $CUSTOM_SHA"
echo ""
read -r -p "Type FLASH (all caps) to write custom image to $BLOCK_DEV: " CONFIRM
if [ "$CONFIRM" != "FLASH" ]; then
  echo "Aborted — no changes written."
  exit 1
fi

echo "[3/4] Writing custom up_param image..."
su -c "dd if='$CUSTOM_IMG' of='$BLOCK_DEV' bs=4096 && sync"

echo "[4/4] Verifying live partition SHA-256 after write..."
LIVE_SHA_AFTER="$(su -c "sha256sum '$BLOCK_DEV'" | awk '{print $1}')"
if [ "$LIVE_SHA_AFTER" != "$CUSTOM_SHA" ]; then
  echo "CRITICAL: Post-flash SHA-256 mismatch! Live=$LIVE_SHA_AFTER Expected=$CUSTOM_SHA" >&2
  echo "DO NOT REBOOT YET. Restore your backup immediately:" >&2
  echo "  su -c \"dd if='$BACKUP_IMG' of='$BLOCK_DEV' bs=4096 && sync\"" >&2
  exit 1
fi

echo "SUCCESS! Live $BLOCK_DEV matches $CUSTOM_SHA bit-for-bit."
echo "You can safely reboot now to see your custom boot splash."
