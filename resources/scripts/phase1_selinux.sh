#!/usr/bin/env bash
set -uo pipefail
# shellcheck source=common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

require_adb
require_fastboot

echo "============================================"
echo "  Phase 1: SELinux Exploit"
echo "  Xiaomi 17 Unlock & Flash Tool"
echo "============================================"
echo

echo "[1/3] Rebooting to bootloader..."
if ! "${ADB}" reboot bootloader; then
    echo "[ERROR] Failed to reboot to bootloader!" >&2
    exit 1
fi

echo "[2/3] Waiting for fastboot device (up to 60s)..."
WAIT_SEC=0
while true; do
    if "${FASTBOOT}" devices 2>/dev/null | grep -qE '[[:space:]]fastboot$'; then
        break
    fi
    WAIT_SEC=$((WAIT_SEC + 1))
    if [[ "${WAIT_SEC}" -ge 60 ]]; then
        echo "[ERROR] Fastboot device was not detected after 60 seconds." >&2
        echo "[INFO] Check USB cable/port and udev permissions (Step 1)." >&2
        exit 1
    fi
    sleep 1
done
"${FASTBOOT}" devices

echo
echo "[3/3] Setting SELinux to permissive..."
if ! "${FASTBOOT}" oem set-gpu-preemption-value 0 androidboot.selinux=permissive; then
    echo "[ERROR] Failed to set SELinux permissive!" >&2
    exit 1
fi

echo
echo "Continuing boot..."
if ! "${FASTBOOT}" continue; then
    echo "[ERROR] Failed to continue boot from fastboot!" >&2
    exit 1
fi

echo
echo "============================================"
echo "  Phase 1 complete!"
echo "============================================"
echo
echo "IMPORTANT: The screen will go BLACK."
echo "This is normal!"
echo "Wait for the USB device to reconnect (check 'adb devices'),"
echo "then proceed IMMEDIATELY to Phase 2."
echo
