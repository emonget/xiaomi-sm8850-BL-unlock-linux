#!/usr/bin/env bash
set -uo pipefail
# shellcheck source=common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

require_fastboot

EFISP_IMG="${UNLOCK_DIR}/efisp_blank.img"
MISC_IMG="${UNLOCK_DIR}/misc_wipedata_mi.img"

if [[ ! -f "${EFISP_IMG}" ]]; then
    echo "[ERROR] efisp_blank.img not found at: ${EFISP_IMG}" >&2
    exit 1
fi
if [[ ! -f "${MISC_IMG}" ]]; then
    echo "[ERROR] misc_wipedata_mi.img not found at: ${MISC_IMG}" >&2
    exit 1
fi

echo "============================================"
echo "  Applying Cleanup Images"
echo "  Xiaomi 17 Unlock & Flash Tool"
echo "============================================"
echo
echo "WARNING: This will flash the original cleanup images"
echo "to the efisp and misc partitions."
echo
echo "This removes the modified boot text, restores a safe"
echo "re-lock state, and may trigger a fresh setup on reboot."
echo

echo "[*] Flashing efisp cleanup image..."
if ! "${FASTBOOT}" flash efisp "${EFISP_IMG}"; then
    echo "[ERROR] Failed to flash efisp cleanup image!" >&2
    exit 1
fi

echo
echo "[*] Flashing misc cleanup image..."
if ! "${FASTBOOT}" flash misc "${MISC_IMG}"; then
    echo "[ERROR] Failed to flash misc cleanup image!" >&2
    exit 1
fi

echo
echo "[OK] Cleanup images applied successfully."
echo "Re-locking is now safe after the device reboots."
