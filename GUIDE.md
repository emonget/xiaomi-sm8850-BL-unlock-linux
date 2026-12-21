# Step-by-Step Guide (Arch Linux — Xiaomi / POCO SM8850)

> **WARNING — BRICK RISK:** Always complete **Step 7 (Cleanup & Safety)** to restore `efisp` and `misc` before ever re-locking the bootloader. Never re-lock the bootloader while running a Custom ROM (such as Xiaomi.eu).
>
> **Note:** This walkthrough is being documented live on **Arch Linux** with a **POCO** device running **OS version `3.0.2.0`** (below the `3.0.304` patch cutoff).

---

## 1. Clone the Repository

```bash
git clone https://github.com/emonget/xiaomi-sm8850-BL-unlock-linux.git
cd xiaomi-sm8850-BL-unlock-linux
```

---

## 2. Install Required Packages (Arch Linux)

Install `android-tools` (`adb` and `fastboot`), `python` (for the interactive wizard), and optionally `usbutils` (`lsusb` for USB troubleshooting):

```bash
sudo pacman -S --needed android-tools python usbutils
```

*(Note: `python` is only needed for the `./xiaomi-sm8850-BL-unlocker` TUI wizard; `usbutils` is optional.)*

---

## 3. Install udev Rules

Install the bundled udev rules so your non-root user can access ADB and Fastboot without `sudo`:

```bash
./resources/scripts/setup_linux.sh --install-udev
```

---

## 4. Enable Developer Options & USB Debugging on the Phone

1. Open **Settings → About phone** and tap **OS version (for POCO) / POCO OS version** (e.g., `3.0.2.0`, or **HyperOS version** on Xiaomi models) several times until Developer Options are enabled.
2. Go to **Settings → Additional settings → Developer options** and enable:
   - **OEM unlocking**
   - **USB debugging** *(accept the countdown warning prompt)*
3. Connect the phone to your PC via USB, pull down the notification shade, tap **Charging this device via USB**, and select **File Transfer (MTP)**.
4. *(Optional)* Verify with `lsusb` that Linux sees the phone with ADB enabled (`MTP + ADB`):
   ```bash
   lsusb | grep 2717
   ```
   Example output:
   ```text
   Bus 004 Device 009: ID 2717:ff48 Xiaomi Inc. Mi/Redmi series (MTP + ADB)
   ```
5. When the **"Allow USB debugging?"** popup appears on the phone, check **Always allow from this computer** and tap **Allow**.

---

## 5. Verify Environment & Device Connection *(Next)*

Run diagnostics to confirm `adb`, battery level, and OS compatibility (`< 3.0.304`):

```bash
./xiaomi-sm8850-BL-unlocker --check
```

*(To be continued as we walk through the remaining steps...)*
