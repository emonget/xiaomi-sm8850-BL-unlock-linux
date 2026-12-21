#!/usr/bin/env bash
# Linux Environment Setup (Replaces Windows Install_Drivers.bat & USB3_Fix.bat)
# Checks adb/fastboot availability and installs udev rules for non-root USB access.

set -uo pipefail
# shellcheck source=common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

UDEV_DEST="/etc/udev/rules.d/51-xiaomi17-android.rules"

echo "============================================"
echo "  Linux USB & Platform-Tools Setup"
echo "  Xiaomi 17 Unlock & Flash Tool"
echo "============================================"
echo

MISSING_TOOLS=0

echo "[1/3] Checking adb and fastboot..."
if ADB_BIN="$(resolve_adb)"; then
    echo "  [OK] adb found: ${ADB_BIN}"
    "${ADB_BIN}" --version | head -n 1 | sed 's/^/       /'
else
    echo "  [MISSING] adb not found."
    MISSING_TOOLS=1
fi

if FB_BIN="$(resolve_fastboot)"; then
    echo "  [OK] fastboot found: ${FB_BIN}"
    "${FB_BIN}" --version | head -n 1 | sed 's/^/       /'
else
    echo "  [MISSING] fastboot not found."
    MISSING_TOOLS=1
fi

if [[ "${MISSING_TOOLS}" -ne 0 ]]; then
    echo
    echo "  To install Android Platform-Tools on your distribution:"
    if command -v apt-get >/dev/null 2>&1; then
        echo "    sudo apt-get update && sudo apt-get install -y adb fastboot"
    elif command -v pacman >/dev/null 2>&1; then
        echo "    sudo pacman -S --needed android-tools"
    elif command -v dnf >/dev/null 2>&1; then
        echo "    sudo dnf install -y android-tools"
    elif command -v zypper >/dev/null 2>&1; then
        echo "    sudo zypper install android-tools"
    else
        echo "    Install 'android-tools' via your package manager, or place"
        echo "    Linux 'adb' and 'fastboot' binaries into: ${BIN_DIR}/"
    fi
fi

echo
echo "[2/3] Checking udev rules for Xiaomi / Fastboot USB access..."
if [[ "${1:-}" == "--install-udev" ]]; then
    if [[ ! -f "${UDEV_RULES_SRC}" ]]; then
        echo "  [ERROR] Missing source rules file: ${UDEV_RULES_SRC}" >&2
        exit 1
    fi
    if [[ -f "${UDEV_DEST}" ]]; then
        echo "  [*] Updating existing udev rules at ${UDEV_DEST} (requires sudo)..."
    else
        echo "  [*] Installing udev rules to ${UDEV_DEST} (requires sudo)..."
    fi
    if sudo cp "${UDEV_RULES_SRC}" "${UDEV_DEST}" && \
       sudo chmod 644 "${UDEV_DEST}" && \
       sudo udevadm control --reload-rules && \
       sudo udevadm trigger --subsystem-match=usb; then
        echo "  [OK] udev rules installed and reloaded."
    else
        echo "  [ERROR] Failed to install udev rules." >&2
        exit 1
    fi
elif [[ -f "${UDEV_DEST}" ]]; then
    if [[ -f "${UDEV_RULES_SRC}" ]] && cmp -s "${UDEV_RULES_SRC}" "${UDEV_DEST}"; then
        echo "  [OK] udev rules already installed and up to date at ${UDEV_DEST}"
    else
        echo "  [WARN] udev rules at ${UDEV_DEST} differ from bundled rules."
        echo "         Re-run with '--install-udev' to update:"
        echo "           ./resources/scripts/setup_linux.sh --install-udev"
    fi
else
    echo "  [INFO] udev rules not yet installed at ${UDEV_DEST}"
    echo "  Run with '--install-udev' (or choose install in the wizard) to install:"
    echo "    sudo cp \"${UDEV_RULES_SRC}\" \"${UDEV_DEST}\" && sudo udevadm control --reload-rules && sudo udevadm trigger --subsystem-match=usb"
fi

echo
echo "[3/3] Validating installed udev rules..."
if [[ -f "${UDEV_DEST}" ]]; then
    if command -v udevadm >/dev/null 2>&1 && udevadm verify --help >/dev/null 2>&1; then
        if udevadm verify "${UDEV_DEST}" >/dev/null 2>&1; then
            echo "  [OK] udevadm verify passed for ${UDEV_DEST}"
        else
            echo "  [WARN] udevadm verify reported errors for ${UDEV_DEST}:"
            udevadm verify "${UDEV_DEST}" 2>&1 | sed 's/^/         /'
            echo "         Re-run './resources/scripts/setup_linux.sh --install-udev' to update."
        fi
    else
        echo "  [OK] Rules use MODE=\"0666\" and TAG+=\"uaccess\" (no separate plugdev group needed)."
    fi
else
    echo "  [INFO] Skipped validation (udev rules not installed yet)."
fi

echo
echo "Note: Linux does not need Windows Qualcomm/MTK drivers or the Windows"
echo "      USB 3.0 registry patch. If a USB 3.x port causes fastboot timeouts,"
echo "      try a USB 2.0 port or a different USB-A cable."
echo

exit "${MISSING_TOOLS}"
