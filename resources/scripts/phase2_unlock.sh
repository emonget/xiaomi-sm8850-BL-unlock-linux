#!/usr/bin/env bash
set -uo pipefail
# shellcheck source=common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

require_adb
require_fastboot

EFI_FILE="${UNLOCK_DIR}/gbl_efi_unlock.efi"
if [[ ! -f "${EFI_FILE}" ]]; then
    echo "[ERROR] gbl_efi_unlock.efi not found at: ${EFI_FILE}" >&2
    exit 1
fi

echo "============================================"
echo "  Phase 2: Bootloader Unlock"
echo "  Xiaomi 17 Unlock & Flash Tool"
echo "============================================"
echo

echo "[*] Checking ADB connection..."
if ! "${ADB}" devices | grep -v "List of devices" | grep -qE $'\tdevice$'; then
    echo "[ERROR] No device connected via ADB!" >&2
    echo "Please ensure USB Debugging is enabled and wait for USB reconnect." >&2
    exit 1
fi
echo "[OK] Device connected."
echo

echo "[*] Pushing EFI unlock payload..."
if ! "${ADB}" push "${EFI_FILE}" /data/local/tmp/gbl_efi_unlock.efi; then
    echo "[ERROR] Failed to push EFI file!" >&2
    exit 1
fi
echo "[OK] Payload pushed."
echo

echo "[*] Writing EFI to unlock partition..."
echo "[INFO] This uses the MIUI mqsas service to write to the efisp partition."
echo "[INFO] Please wait, this may take up to 60 seconds..."
echo

PARTITION_PATH="/dev/block/by-name/efisp"
echo "[*] Checking partition path..."
if ! "${ADB}" shell "ls -la ${PARTITION_PATH}" >/dev/null 2>&1; then
    echo "[INFO] Primary partition path not found, trying alternative..."
    PARTITION_PATH="/dev/block/bootdevice/by-name/efisp"
fi
echo "[INFO] Using partition: ${PARTITION_PATH}"
echo

echo "[*] Executing service call..."
SERVICE_LOG="$(mktemp /tmp/xiaomi17_phase2_service.XXXXXX.log)"
FASTBOOT_LOG=""
cleanup_tmp() {
    rm -f "${SERVICE_LOG}" "${FASTBOOT_LOG}" 2>/dev/null || true
}
trap cleanup_tmp EXIT

# IMPORTANT: Pass a single shell command string to 'adb shell' so Android's
# /system/bin/sh preserves the single-quoted argument containing a space
# ('if=... of=...') exactly as on Windows cmd.exe.
"${ADB}" shell "service call miui.mqsas.IMQSNative 21 i32 1 s16 'dd' i32 1 s16 'if=/data/local/tmp/gbl_efi_unlock.efi of=${PARTITION_PATH}' s16 '/data/mqsas/log.txt' i32 60" >"${SERVICE_LOG}" 2>&1
RESULT=$?
cat "${SERVICE_LOG}"

if grep -qE "service: unknown option|Usage: service" "${SERVICE_LOG}"; then
    echo
    echo "[ERROR] The service call was parsed incorrectly and the unlock did NOT run." >&2
    echo "[ERROR] Do NOT continue to Step 5." >&2
    exit 1
fi

echo
if [[ "${RESULT}" -ne 0 ]]; then
    echo "[ERROR] Service call failed with exit code ${RESULT}." >&2
    echo "[ERROR] The unlock payload was not written successfully." >&2
    exit 1
fi

echo "[*] Rebooting device to Fastboot for unlock verification..."
if ! "${ADB}" reboot bootloader; then
    echo "[ERROR] Could not reboot to Fastboot for verification!" >&2
    exit 1
fi
echo

echo "[*] Waiting for Fastboot device (up to 60s)..."
FASTBOOT_WAIT=0
while true; do
    if "${FASTBOOT}" devices 2>/dev/null | grep -qE '[[:space:]]fastboot$'; then
        break
    fi
    FASTBOOT_WAIT=$((FASTBOOT_WAIT + 1))
    if [[ "${FASTBOOT_WAIT}" -ge 60 ]]; then
        echo "[ERROR] Fastboot device was not detected after 60 seconds." >&2
        exit 1
    fi
    sleep 1
done

echo "[OK] Device detected in Fastboot."
echo
echo "[*] Checking bootloader unlock status..."
FASTBOOT_LOG="$(mktemp /tmp/xiaomi17_phase2_fastboot.XXXXXX.log)"
"${FASTBOOT}" getvar unlocked >"${FASTBOOT_LOG}" 2>&1
FASTBOOT_RESULT=$?
cat "${FASTBOOT_LOG}"

if [[ "${FASTBOOT_RESULT}" -ne 0 ]]; then
    echo "[ERROR] Could not read the unlock state from Fastboot." >&2
    exit 1
fi

if ! grep -Fq "unlocked: yes" "${FASTBOOT_LOG}"; then
    echo
    echo "[ERROR] Fastboot still reports the bootloader as locked." >&2
    echo "[ERROR] Do NOT continue to Step 5. Run Step 4 again after reviewing the log above." >&2
    exit 1
fi

echo "[OK] Fastboot confirms the bootloader is unlocked."
echo

echo "[*] Rebooting device to Recovery..."
RECOVERY_REBOOT_CONFIRMED=1
if ! "${FASTBOOT}" reboot recovery >/dev/null 2>&1; then
    echo "[WARNING] Fastboot reboot recovery failed. Falling back to a normal reboot..."
    RECOVERY_REBOOT_CONFIRMED=0
    if ! "${FASTBOOT}" reboot >/dev/null 2>&1; then
        echo "[ERROR] Could not reboot the device after a successful unlock." >&2
        exit 1
    fi
fi

echo
echo "============================================"
echo "  Phase 2 complete!"
echo "============================================"
echo
if [[ "${RECOVERY_REBOOT_CONFIRMED}" -eq 1 ]]; then
    echo "Device is rebooting into Recovery."
    echo "IMPORTANT: Continue with Step 5 only after this output confirms"
    echo "the unlock and the device continues to Recovery."
else
    echo "Device was rebooted normally because Fastboot could not enter Recovery automatically."
    echo "IMPORTANT: Boot the device into Recovery manually before continuing with Step 5."
    echo "If that does not work, run Step 4 again to retry the Recovery reboot step."
fi
echo
