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
if [[ -f "${UDEV_DEST}" ]]; then
    echo "  [OK] udev rules already installed at ${UDEV_DEST}"
else
    echo "  [INFO] udev rules not yet installed at ${UDEV_DEST}"
    if [[ "${1:-}" == "--install-udev" ]]; then
        if [[ ! -f "${UDEV_RULES_SRC}" ]]; then
            echo "  [ERROR] Missing source rules file: ${UDEV_RULES_SRC}" >&2
            exit 1
        fi
        echo "  [*] Installing udev rules (requires sudo)..."
        if sudo cp "${UDEV_RULES_SRC}" "${UDEV_DEST}" && \
           sudo chmod 644 "${UDEV_DEST}" && \
           sudo udevadm control --reload-rules && \
           sudo udevadm trigger; then
            echo "  [OK] udev rules installed and reloaded."
        else
            echo "  [ERROR] Failed to install udev rules." >&2
            exit 1
        fi
    else
        echo "  Run with '--install-udev' (or choose install in the wizard) to install:"
        echo "    sudo cp \"${UDEV_RULES_SRC}\" \"${UDEV_DEST}\" && sudo udevadm control --reload-rules && sudo udevadm trigger"
    fi
fi

echo
echo "[3/3] Checking plugdev group membership (optional with TAG+=\"uaccess\")..."
if getent group plugdev >/dev/null 2>&1; then
    if id -nG "${USER}" 2>/dev/null | tr ' ' '\n' | grep -qx "plugdev"; then
        echo "  [OK] User '${USER}' is in the 'plugdev' group."
    else
        echo "  [INFO] User '${USER}' is not in 'plugdev'."
        echo "         With systemd uaccess rules this usually works automatically,"
        echo "         but if you see 'no permissions' in adb/fastboot, run:"
        echo "           sudo usermod -aG plugdev ${USER}  (then log out & back in)"
    fi
else
    echo "  [OK] System uses systemd uaccess (no separate plugdev group needed)."
fi

echo
echo "Note: Linux does not need Windows Qualcomm/MTK drivers or the Windows"
echo "      USB 3.0 registry patch. If a USB 3.x port causes fastboot timeouts,"
echo "      try a USB 2.0 port or a different USB-A cable."
echo

exit "${MISSING_TOOLS}"
