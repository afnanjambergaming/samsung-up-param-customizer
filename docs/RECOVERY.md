# Recovery & Restore Guide (`up_param`)

If you ever want to restore your stock Samsung boot splash — or recover from a black splash screen caused by a bad third-party image — use one of the three methods below.

---

## Method 1: Restore via Magisk Root (`dd` in Termux or ADB)

Use this if Android still boots normally (even if the initial splash screen was black).

```bash
# Find your device's up_param block path (works on Galaxy S10, S20, etc.)
BLOCK="$(su -c 'ls /dev/block/by-name/up_param 2>/dev/null || find /dev/block -name up_param 2>/dev/null | head -n 1')"
echo "Restoring to: $BLOCK"

# Flash original backup and flush buffers
su -c "dd if='backups/up_param_backup.img' of='$BLOCK' bs=4096 && sync"

# Verify bit-for-bit SHA-256 match before rebooting
sha256sum backups/up_param_backup.img
su -c "sha256sum '$BLOCK'"
```

Confirm both SHA-256 hashes match identically, then reboot.

---

## Method 2: Restore via TWRP Recovery

1. Boot into TWRP recovery.
2. Tap **Install** → **Install Image** (bottom right).
3. Browse to your saved `up_param_backup.img`.
4. Select the **Up_Param** (or `up_param`) partition.
5. Swipe to flash, then reboot to System.

---

## Method 3: Emergency Restore via Samsung Odin (PC — Download Mode)

Even if `up_param` is corrupted, Samsung's primary bootloader (`S-Boot`) can still enter **Download Mode**:

1. Power off (or force-restart with **Volume Down + Power** for ~7 seconds).
2. Enter Download Mode:
   - **Galaxy S20 / S21:** Hold **Volume Up + Volume Down** while plugging a USB cable connected to a PC.
   - **Galaxy S10 / S10e / S10+:** Hold **Volume Down + Bixby** while plugging a USB cable connected to a PC.
3. Press **Volume Up** to confirm Download Mode.
4. On your PC, pack your untouched `up_param_backup.img` (renamed to `up_param.bin`) into a `.tar` archive (`tar -H ustar -cf up_param_restore.tar up_param.bin`), **or** download the exact matching stock firmware `BL_*.tar.md5` for your model/bootloader bit (e.g., `SM-G973F` or `SM-G980F`).
5. Flash in **Odin** using the **BL** slot (uncheck *Auto Reboot* if desired, do **not** check *Re-Partition*).
6. Reboot — your stock Samsung boot splash is fully restored without wiping user data.
