#!/usr/bin/env bash
# Shared helper utilities for Xiaomi 17 Unlock & Flash Tool (Linux)

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RESOURCES_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
UNLOCK_DIR="${RESOURCES_DIR}/unlock"
BIN_DIR="${RESOURCES_DIR}/bin"
UDEV_RULES_SRC="${RESOURCES_DIR}/udev/51-xiaomi17-android.rules"

resolve_adb() {
    if [[ -n "${XIAOMI17_ADB:-}" && -x "${XIAOMI17_ADB}" ]]; then
        echo "${XIAOMI17_ADB}"
        return 0
    fi
    if [[ -x "${BIN_DIR}/adb" ]]; then
        echo "${BIN_DIR}/adb"
        return 0
    fi
    if command -v adb >/dev/null 2>&1; then
        command -v adb
        return 0
    fi
    return 1
}

resolve_fastboot() {
    if [[ -n "${XIAOMI17_FASTBOOT:-}" && -x "${XIAOMI17_FASTBOOT}" ]]; then
        echo "${XIAOMI17_FASTBOOT}"
        return 0
    fi
    if [[ -x "${BIN_DIR}/fastboot" ]]; then
        echo "${BIN_DIR}/fastboot"
        return 0
    fi
    if command -v fastboot >/dev/null 2>&1; then
        command -v fastboot
        return 0
    fi
    return 1
}

require_adb() {
    ADB="$(resolve_adb)" || {
        echo "[ERROR] adb not found! Install android-tools (or place Linux platform-tools in resources/bin/)." >&2
        exit 1
    }
    export ADB
}

require_fastboot() {
    FASTBOOT="$(resolve_fastboot)" || {
        echo "[ERROR] fastboot not found! Install android-tools (or place Linux platform-tools in resources/bin/)." >&2
        exit 1
    }
    export FASTBOOT
}
