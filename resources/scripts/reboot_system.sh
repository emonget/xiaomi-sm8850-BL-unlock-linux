#!/usr/bin/env bash
set -uo pipefail
# shellcheck source=common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

require_fastboot

echo "============================================"
echo "  Reboot to System"
echo "  Xiaomi 17 Unlock & Flash Tool"
echo "============================================"
echo

echo "[*] Rebooting device to system..."
if ! "${FASTBOOT}" reboot; then
    echo "[WARNING] Fastboot reboot command failed." >&2
    echo "[INFO] Please reboot manually using volume keys to select 'Start' and Power to confirm." >&2
    exit 1
fi

echo
echo "[OK] Reboot command sent successfully."
echo "The device will now boot into the system."
