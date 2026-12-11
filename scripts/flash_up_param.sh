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

sq() {
  printf "'%s'" "${1//\'/\'\\\'\'}"
}

if [ ! -f "$BACKUP_IMG" ] || [ ! -f "$CUSTOM_IMG" ]; then
  echo "ERROR: Both backup and custom .img files must exist." >&2
  exit 1
fi

if ! command -v su >/dev/null 2>&1; then
  echo "ERROR: 'su' not found. Magisk root is required to flash /dev/block/by-name/up_param." >&2
  exit 1
fi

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

echo "[1/4] Running strict bootloader-safety verification..."
python3 "$REPO_ROOT/up_param_customizer.py" verify --backup "$BACKUP_IMG" --custom "$CUSTOM_IMG"

BLOCK_DEV="$(find_up_param_block)"
if [ -z "$BLOCK_DEV" ]; then
  echo "ERROR: Could not locate live up_param block device." >&2
  exit 1
fi
BLOCK_Q="$(sq "$BLOCK_DEV")"
CUSTOM_Q="$(sq "$CUSTOM_IMG")"
BACKUP_Q="$(sq "$BACKUP_IMG")"

if ! su -c "[ -b $BLOCK_Q ]" 2>/dev/null; then
  echo "ERROR: $BLOCK_DEV is not a block device. Refusing to flash." >&2
  exit 1
fi

echo "[2/4] Verifying live partition size match..."
LIVE_BYTES="$(su -c "blockdev --getsize64 $BLOCK_Q 2>/dev/null || wc -c < $BLOCK_Q" | tr -d '[:space:]')"
CUSTOM_BYTES="$(wc -c < "$CUSTOM_IMG" | tr -d '[:space:]')"
if ! [[ "$LIVE_BYTES" =~ ^[1-9][0-9]*$ ]] || ! [[ "$CUSTOM_BYTES" =~ ^[1-9][0-9]*$ ]]; then
  echo "ERROR: Invalid partition/image byte sizes (Live='$LIVE_BYTES' Custom='$CUSTOM_BYTES')." >&2
  exit 1
fi
if [ "$LIVE_BYTES" != "$CUSTOM_BYTES" ]; then
  echo "ERROR: Size mismatch! Live $BLOCK_DEV is $LIVE_BYTES B, custom image is $CUSTOM_BYTES B. Refusing to flash." >&2
  exit 1
fi

CUSTOM_SHA="$(sha256sum "$CUSTOM_IMG" | awk '{print $1}')"
LIVE_SHA_BEFORE="$(su -c "sha256sum $BLOCK_Q" | awk '{print $1}')"
if ! [[ "$CUSTOM_SHA" =~ ^[0-9a-fA-F]{64}$ ]] || ! [[ "$LIVE_SHA_BEFORE" =~ ^[0-9a-fA-F]{64}$ ]]; then
  echo "ERROR: Invalid pre-flash SHA-256 digest (Custom='$CUSTOM_SHA' Live='$LIVE_SHA_BEFORE')." >&2
  exit 1
fi
REAL_DEV="$(su -c "readlink -f $BLOCK_Q 2>/dev/null || printf '%s' $BLOCK_Q")"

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
su -c "dd if=$CUSTOM_Q of=$BLOCK_Q bs=4096 && sync"

echo "[4/4] Verifying live partition SHA-256 after write..."
LIVE_SHA_AFTER="$(su -c "sha256sum $BLOCK_Q" | awk '{print $1}')"
if ! [[ "$LIVE_SHA_AFTER" =~ ^[0-9a-fA-F]{64}$ ]] || [ "$LIVE_SHA_AFTER" != "$CUSTOM_SHA" ]; then
  echo "CRITICAL: Post-flash SHA-256 mismatch! Live=$LIVE_SHA_AFTER Expected=$CUSTOM_SHA" >&2
  echo "DO NOT REBOOT YET. Restore your backup immediately:" >&2
  echo "  su -c \"dd if=$BACKUP_Q of=$BLOCK_Q bs=4096 && sync\"" >&2
  exit 1
fi

echo "SUCCESS! Live $BLOCK_DEV matches $CUSTOM_SHA bit-for-bit."
echo "You can safely reboot now to see your custom boot splash."
