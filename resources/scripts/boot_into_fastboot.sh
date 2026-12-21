#!/usr/bin/env bash
set -uo pipefail
# shellcheck source=common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

require_adb

echo "Rebooting to Fastboot mode..."
if ! "${ADB}" reboot bootloader; then
    echo "[ERROR] Failed to reboot to bootloader!" >&2
    exit 1
fi

echo "[OK] Device rebooting to Fastboot mode."
