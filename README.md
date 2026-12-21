# xiaomi-sm8850-BL-unlock-linux

Bootloader unlock tools for Xiaomi/POCO SM8850 based (snapdragon 8 elite gen 5 SOC) devices. 
Linux port of `Xiaomi17FlashTool` or `Xiaomi8Elite5seriesBLunlock` tools.

> **WARNING — BRICK RISK:** Always complete **Step 7 (Cleanup & Safety)** to restore `efisp` and `misc` before ever re-locking the bootloader. Never re-lock the bootloader while running a Custom ROM (such as Xiaomi.eu).

---

## Prerequisites

- **Python 3.8+** (standard library only — no `pip` dependencies required)
- **Bash**
- **Android Platform-Tools** (`adb` and `fastboot`):
  - Debian / Ubuntu: `sudo apt-get update && sudo apt-get install -y adb fastboot`
  - Arch Linux: `sudo pacman -S --needed android-tools`
  - Fedora: `sudo dnf install -y android-tools`
  - openSUSE: `sudo zypper install android-tools`
  - *(Alternatively, place Linux `adb` and `fastboot` binaries into `resources/bin/` or set `XIAOMI17_ADB` / `XIAOMI17_FASTBOOT`.)*

---

## Quick Start

```bash
./xiaomi-sm8850-BL-unlocker
```

CLI Options:

```bash
./xiaomi-sm8850-BL-unlocker --check        # Quick diagnostics (adb, fastboot, udev, device, HyperOS version)
./xiaomi-sm8850-BL-unlocker --step 2       # Jump straight to Step 2 (0-8)
./xiaomi-sm8850-BL-unlocker --no-color     # Disable ANSI colors
./xiaomi-sm8850-BL-unlocker --help
```

---

## What Changed From the Windows Version

| Windows Original | Linux Port |
| --- | --- |
| Step 1: `Install_Drivers.bat` (`QcomMtk_Driver_Setup.exe`) & `USB3_Fix.bat` (Registry patch) | Step 1: `resources/scripts/setup_linux.sh` + `resources/udev/51-xiaomi17-android.rules` (checks `adb`/`fastboot` and installs non-root USB udev rules) |
| `Resources/bin/adb.exe` & `fastboot.exe` | System `adb` / `fastboot` (or custom Linux binaries in `resources/bin/`) |
| `Resources/scripts/*.bat` | `resources/scripts/*.sh` (POSIX-safe quoting for `adb shell service call` in Phase 2) |
| Step 8: searches for `windows_install_and_format_data.bat` | Step 8: searches for `linux_fastboot_first_install_with_data_format.sh` / `linux_install_and_format_data.sh` |
| WPF GUI wizard | Interactive zero-dependency Python terminal wizard (`xiaomi-sm8850-BL-unlocker`) |

The three unlock/cleanup binary payloads in `resources/unlock/` (`gbl_efi_unlock.efi`, `efisp_blank.img`, `misc_wipedata_mi.img`) are identical byte-for-byte to the Windows release, and the HyperOS compatibility check uses the exact same `3.0.304` patch cutoff.

---

## Standalone Shell Scripts

Every step's script in `resources/scripts/` can also be executed directly:

- `resources/scripts/setup_linux.sh [--install-udev]` — Check tools and install udev rules
- `resources/scripts/verify_adb_connection.sh` — `adb devices`
- `resources/scripts/verify_fastboot_mode.sh` — `fastboot devices`
- `resources/scripts/check_battery_level.sh` — `adb shell dumpsys battery`
- `resources/scripts/boot_into_fastboot.sh` — `adb reboot bootloader`
- `resources/scripts/phase1_selinux.sh` — Phase 1 SELinux permissive exploit
- `resources/scripts/phase2_unlock.sh` — Phase 2 EFI push, `miui.mqsas.IMQSNative` write, Fastboot verification, Recovery reboot
- `resources/scripts/erase_efisp.sh` — Step 7 cleanup (`efisp_blank.img` + `misc_wipedata_mi.img`)
- `resources/scripts/reboot_system.sh` — `fastboot reboot`

Session logs are written automatically to `logs/flashtool_YYYYMMDD_HHMMSS.log`.
