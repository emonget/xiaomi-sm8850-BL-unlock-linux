"""Interactive 9-step Linux terminal wizard for Xiaomi 17 Unlock & Flash Tool."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import __version__
from .adb_fastboot import AdbService, DeviceVerificationService, FastbootService
from .logger import SessionLogger
from .script_runner import ScriptRunner
from .ui import TerminalUI

STEP_SHORT_NAMES: Tuple[str, ...] = (
    "Welcome",
    "Linux Setup",
    "USB Debug",
    "Phase 1",
    "Phase 2",
    "Wipe",
    "Mi Account",
    "Cleanup",
    "Custom ROM",
)

SUPPORTED_DEVICES: Tuple[Tuple[str, str], ...] = (
    ("Mi 17", "pudding"),
    ("Mi 17 Pro", "pandora"),
    ("Mi 17 Pro Max", "popsicle"),
    ("Mi 17 Ultra", "nezha"),
    ("Redmi K90 Pro Max", "myron"),
    ("POCO F8 Ultra", "myron"),
)

XIAOMI_EU_URL = "https://xiaomi.eu/community/forums/hyperos.228/"
UDEV_DEST = Path("/etc/udev/rules.d/51-xiaomi17-android.rules")

# Preferred Linux Xiaomi.eu ROM flash scripts (in priority order)
ROM_INSTALLER_PRIORITY: Tuple[str, ...] = (
    "linux_fastboot_first_install_with_data_format.sh",
    "linux_install_and_format_data.sh",
)


def find_xiaomi_eu_linux_installers(folder: Path) -> List[Path]:
    """Searches an extracted Xiaomi.eu ROM folder for Linux first-install format scripts."""
    exact_matches: List[Path] = []
    fallback_matches: List[Path] = []

    for root, _, files in os.walk(folder):
        for fname in files:
            lower = fname.lower()
            if lower in ROM_INSTALLER_PRIORITY:
                exact_matches.append(Path(root) / fname)
            elif (
                lower.startswith("linux")
                and lower.endswith(".sh")
                and ("install" in lower or "format" in lower)
            ):
                fallback_matches.append(Path(root) / fname)

    if exact_matches:
        return sorted(exact_matches)
    return sorted(fallback_matches)


class Xiaomi17Wizard:
    """State machine and interactive terminal wizard covering Steps 0 through 8."""

    def __init__(self, base_dir: Path, use_color: Optional[bool] = None) -> None:
        self.base_dir = base_dir.resolve()
        self.logger = SessionLogger(self.base_dir)
        self.runner = ScriptRunner(self.base_dir, self.logger)
        self.adb = AdbService(self.base_dir, self.logger)
        self.fastboot = FastbootService(self.base_dir, self.logger)
        self.verify = DeviceVerificationService(self.adb, self.fastboot, self.logger)
        self.ui = TerminalUI(use_color=use_color)

        self.statuses: Dict[int, str] = {i: "pending" for i in range(len(STEP_SHORT_NAMES))}
        self.current_step = 0

        # Per-session state
        self.disclaimer_accepted = False
        self.phase2_ran = False
        self.phase2_confirmed = False
        self.step7_unlocked_verified = False
        self.step7_cleanup_done = False
        self.selected_device: Optional[Tuple[str, str]] = None
        self.selected_rom_script: Optional[Path] = None

    def run_diagnostics(self) -> int:
        """Non-interactive --check mode for quick environment & device verification."""
        self.ui.orange("Xiaomi 17 Unlock & Flash Tool - Diagnostics")
        print(self.ui.orange("=== Xiaomi 17 Unlock & Flash Tool (Linux) - Diagnostics ==="))
        print()

        self.adb.refresh()
        self.fastboot.refresh()

        self.ui.kv(
            "adb",
            str(self.adb.binary_path) if self.adb.is_available else "NOT FOUND (install android-tools)",
            "ok" if self.adb.is_available else "danger",
        )
        self.ui.kv(
            "fastboot",
            str(self.fastboot.binary_path)
            if self.fastboot.is_available
            else "NOT FOUND (install android-tools)",
            "ok" if self.fastboot.is_available else "danger",
        )
        self.ui.kv(
            "udev rules",
            f"Installed ({UDEV_DEST})" if UDEV_DEST.is_file() else f"Not installed ({UDEV_DEST})",
            "ok" if UDEV_DEST.is_file() else "warn",
        )

        # Unlock payloads
        payloads_ok = True
        for name in ("gbl_efi_unlock.efi", "efisp_blank.img", "misc_wipedata_mi.img"):
            p = self.base_dir / "resources" / "unlock" / name
            if not p.is_file():
                payloads_ok = False
                self.ui.kv(f"Payload {name}", "MISSING", "danger")
        if payloads_ok:
            self.ui.kv("Unlock payloads", "All 3 payloads present", "ok")

        print()
        if self.adb.is_available:
            adb_ok, adb_msg = self.verify.verify_adb_connection(retries=1)
            self.ui.kv("ADB status", adb_msg, "ok" if adb_ok else "warn")
            if adb_ok:
                batt = self.verify.check_battery_level()
                if batt is not None:
                    b_status = "ok" if batt >= 50 else ("warn" if batt >= 20 else "danger")
                    self.ui.kv("Battery", f"{batt}%", b_status)
                hos = self.verify.check_hyperos_compatibility()
                h_status = "danger" if hos.is_patched else ("ok" if hos.was_detected else "warn")
                self.ui.kv("HyperOS", hos.message, h_status)
                bl = self.verify.check_bootloader_status()
                if bl.readable:
                    self.ui.kv(
                        "Bootloader",
                        f"{'UNLOCKED' if bl.is_unlocked else 'LOCKED'} "
                        f"(flash.locked={bl.flash_locked}, vbmeta={bl.device_state}, "
                        f"verifiedboot={bl.verified_boot_state})",
                        "ok" if bl.is_unlocked else "warn",
                    )

        if self.fastboot.is_available:
            fb_ok, fb_msg = self.verify.verify_fastboot_mode(retries=1)
            self.ui.kv("Fastboot status", fb_msg, "ok" if fb_ok else "plain")

        if self.logger.log_file:
            print()
            self.ui.kv("Session log", str(self.logger.log_file), "info")

        return 0 if (self.adb.is_available and self.fastboot.is_available and payloads_ok) else 1

    def run(self, start_step: int = 0) -> int:
        self.current_step = max(0, min(start_step, len(STEP_SHORT_NAMES) - 1))
        if start_step > 0:
            self.disclaimer_accepted = True

        handlers = {
            0: self._step0_welcome,
            1: self._step1_linux_setup,
            2: self._step2_usb_debug,
            3: self._step3_phase1_selinux,
            4: self._step4_phase2_unlock,
            5: self._step5_recovery_wipe,
            6: self._step6_mi_account,
            7: self._step7_cleanup,
            8: self._step8_custom_rom,
        }

        while True:
            self.ui.clear()
            action = handlers[self.current_step]()
            if action == "quit":
                self.logger.info("User exited wizard")
                print()
                if self.logger.log_file:
                    self.ui.kv("Session log saved to", str(self.logger.log_file), "info")
                print("  Goodbye!\n")
                return 0
            elif action == "next":
                if self.current_step < len(STEP_SHORT_NAMES) - 1:
                    self.current_step += 1
                else:
                    self.logger.info("User finished the wizard from Step 8")
                    print()
                    self.ui.box(
                        "Wizard Finished",
                        [
                            "You have completed the Xiaomi 17 Unlock & Flash Tool wizard.",
                            f"Session log: {self.logger.log_file or 'disabled'}",
                        ],
                        kind="ok",
                    )
                    return 0
            elif action == "prev":
                if self.current_step > 0:
                    self.current_step -= 1
            elif action == "jump":
                self._jump_menu()
            # else: stay on current step and re-render

    def _jump_menu(self) -> None:
        print()
        self.ui.rule()
        print(f"  {self.ui.bold('Jump to Step:')}")
        for idx, name in enumerate(STEP_SHORT_NAMES):
            st = self.statuses.get(idx, "pending")
            marker = "✓" if st == "done" else ("–" if st == "skipped" else "○")
            print(f"    [{idx}] {marker} {name}")
        print()
        choice = self.ui.prompt_text("Enter step number (0-8) or leave blank to cancel")
        if choice.isdigit():
            num = int(choice)
            if 0 <= num < len(STEP_SHORT_NAMES):
                if num > 0 and not self.disclaimer_accepted:
                    if not self.ui.confirm_yes(
                        "Have you read and accepted the brick & risk disclaimers in Step 0?"
                    ):
                        return
                    self.disclaimer_accepted = True
                self.current_step = num

    # ------------------------------------------------------------------
    # Step 0: Welcome & Disclaimers
    # ------------------------------------------------------------------
    def _step0_welcome(self) -> str:
        self.ui.header(0, "Welcome to the Xiaomi 17 Unlock & Flash Tool", STEP_SHORT_NAMES, self.statuses)

        self.ui.box(
            "WARNING: Brick Risk!",
            [
                "This tool flashes cleanup images to the efisp and misc partitions after the unlock (Step 7).",
                "If the bootloader is ever re-locked WITHOUT completing Step 7 cleanup, the device will be BRICKED!",
            ],
            kind="danger",
        )
        self.ui.box(
            "IMPORTANT DISCLAIMER - YOU ASSUME ALL RISKS",
            [
                "LOST FUNCTIONALITY AFTER UNLOCK:",
                "• Google Pay will NOT work anymore (SafetyNet / Play Integrity API failure).",
                "• Some banking apps may still work with NFC payment, but NO GUARANTEE.",
                "• Official OTA updates may stop working; future updates may be blocked.",
                "• Back up all personal data — this process WIPES your device.",
            ],
            kind="warn",
        )

        self.ui.bullets(
            "Supported Devices (Xiaomi 17 Series & Siblings):",
            [f"{name} ({codename})" for name, codename in SUPPORTED_DEVICES],
        )

        if self.logger.log_file:
            self.ui.kv("Session Log", str(self.logger.log_file), "info")
            print()

        choice = self.ui.menu(
            [
                ("n", "I understand the risks — Start Step 1 (Linux Setup)"),
                ("c", "Run quick system & device diagnostics"),
                ("j", "Jump to a specific step"),
                ("q", "Quit"),
            ]
        )
        if choice == "n":
            self.disclaimer_accepted = True
            self.statuses[0] = "done"
            return "next"
        if choice == "c":
            print()
            self.run_diagnostics()
            self.ui.pause()
            return "stay"
        if choice == "j":
            return "jump"
        return "quit"

    # ------------------------------------------------------------------
    # Step 1: Linux Environment & USB Setup (replaces Windows Drivers/USB3)
    # ------------------------------------------------------------------
    def _step1_linux_setup(self) -> str:
        self.logger.info("Step 1 (Linux USB & Tools Setup) loaded")
        self.ui.header(1, "Step 1: Linux Platform-Tools & USB Permissions", STEP_SHORT_NAMES, self.statuses)

        self.adb.refresh()
        self.fastboot.refresh()
        udev_ok = UDEV_DEST.is_file()

        self.ui.box(
            "Linux Advantage",
            [
                "Linux does NOT need Windows Qualcomm/MTK drivers or the Windows USB 3.0 registry patch.",
                "You only need 'adb' and 'fastboot' (android-tools) and udev rules so your user can access USB devices without root.",
            ],
            kind="info",
        )

        self.ui.kv(
            "adb",
            str(self.adb.binary_path) if self.adb.is_available else "MISSING",
            "ok" if self.adb.is_available else "danger",
        )
        self.ui.kv(
            "fastboot",
            str(self.fastboot.binary_path) if self.fastboot.is_available else "MISSING",
            "ok" if self.fastboot.is_available else "danger",
        )
        self.ui.kv(
            "udev rules",
            f"Installed ({UDEV_DEST})" if udev_ok else "Not installed",
            "ok" if udev_ok else "warn",
        )
        print()

        if not (self.adb.is_available and self.fastboot.is_available):
            install_hint = self._distro_install_hint()
            self.ui.box(
                "Missing adb / fastboot",
                [
                    "Install Android Platform-Tools using your package manager:",
                    f"  {install_hint}",
                    f"Or place Linux 'adb' and 'fastboot' binaries into: {self.base_dir / 'resources' / 'bin'}",
                ],
                kind="warn",
            )

        choice = self.ui.menu(
            [
                ("1", "Run full Linux environment check (setup_linux.sh)"),
                ("2", "Install udev rules for Xiaomi / Fastboot USB access (uses sudo)"),
                ("3", "Install android-tools via system package manager (uses sudo)"),
                ("r", "Re-check adb / fastboot / udev status"),
                ("n", "Next Step (Step 2: Developer Options & USB Debugging)"),
                ("p", "Previous Step"),
                ("j", "Jump to step"),
                ("q", "Quit"),
            ]
        )

        if choice == "1":
            print()
            self.runner.run_bundled_script("setup_linux.sh")
            self.ui.pause()
            return "stay"
        if choice == "2":
            print()
            res = self.runner.run_bundled_script("setup_linux.sh", args=["--install-udev"])
            if res.ok:
                print(self.ui.green("  [OK] udev rules installed. Replug your phone if already connected."))
            self.ui.pause()
            return "stay"
        if choice == "3":
            self._install_android_tools()
            self.ui.pause()
            return "stay"
        if choice == "r":
            return "stay"
        if choice == "n":
            if not (self.adb.is_available and self.fastboot.is_available):
                if not self.ui.confirm_yes("adb or fastboot is still missing. Continue anyway?"):
                    return "stay"
            self.statuses[1] = "done"
            return "next"
        if choice == "p":
            return "prev"
        if choice == "j":
            return "jump"
        return "quit"

    def _distro_install_hint(self) -> str:
        if shutil.which("apt-get"):
            return "sudo apt-get update && sudo apt-get install -y adb fastboot"
        if shutil.which("pacman"):
            return "sudo pacman -S --needed android-tools"
        if shutil.which("dnf"):
            return "sudo dnf install -y android-tools"
        if shutil.which("zypper"):
            return "sudo zypper install android-tools"
        return "Install 'android-tools' via your distribution's package manager"

    def _install_android_tools(self) -> None:
        print()
        if shutil.which("apt-get"):
            cmd = ["sudo", "apt-get", "install", "-y", "adb", "fastboot"]
        elif shutil.which("pacman"):
            cmd = ["sudo", "pacman", "-S", "--needed", "android-tools"]
        elif shutil.which("dnf"):
            cmd = ["sudo", "dnf", "install", "-y", "android-tools"]
        elif shutil.which("zypper"):
            cmd = ["sudo", "zypper", "install", "android-tools"]
        else:
            print(self.ui.yellow("  Could not detect supported package manager (apt/pacman/dnf/zypper)."))
            return

        print(f"  Running: {' '.join(cmd)}")
        if not self.ui.confirm_yes("Execute this command now?"):
            return
        import subprocess

        self.logger.info(f"Installing android-tools: {' '.join(cmd)}")
        proc = subprocess.run(cmd, check=False)
        self.adb.refresh()
        self.fastboot.refresh()
        if proc.returncode == 0 and self.adb.is_available and self.fastboot.is_available:
            print(self.ui.green("  [OK] adb and fastboot installed successfully."))
        else:
            print(self.ui.red(f"  [ERROR] Installer exited with code {proc.returncode}."))

    # ------------------------------------------------------------------
    # Step 2: Developer Options & USB Debugging + Battery + HyperOS check
    # ------------------------------------------------------------------
    def _step2_usb_debug(self) -> str:
        self.logger.info("Step 2 (Developer Options & USB Debugging) loaded")
        self.ui.header(2, "Step 2: Developer Options & USB Debugging", STEP_SHORT_NAMES, self.statuses)

        self.ui.bullets(
            "Prepare your Xiaomi 17 phone:",
            [
                "Go to Settings > About Phone and tap 7 times on 'HyperOS Version' to enable Developer Options.",
                "Go to Settings > Additional Settings > Developer Options.",
                "Enable 'OEM Unlocking' (required for bootloader unlock).",
                "Enable 'USB Debugging'.",
                "Connect your phone via USB, choose 'File Transfer' mode, and confirm the 'Allow USB debugging' dialog on the phone.",
            ],
        )

        choice = self.ui.menu(
            [
                ("1", "Check ADB Connection, Battery Level & HyperOS Compatibility"),
                ("n", "Next Step (Step 3: Phase 1 - SELinux Exploit)"),
                ("p", "Previous Step"),
                ("j", "Jump to step"),
                ("q", "Quit"),
            ]
        )

        if choice == "1":
            print()
            print("  Checking connection...")
            ok, msg = self.verify.verify_adb_connection(retries=1)
            if not ok:
                self.ui.box(
                    "ADB Not Connected",
                    [
                        msg,
                        "Make sure USB Debugging is enabled, USB mode is File Transfer, and udev rules are installed (Step 1).",
                    ],
                    kind="danger",
                )
                self.ui.pause()
                return "stay"

            self.ui.kv("ADB Connection", f"Device connected! {msg}", "ok")

            # Battery level check
            battery = self.verify.check_battery_level()
            if battery is None:
                self.ui.kv("Battery Level", "Could not determine battery level.", "warn")
            elif battery < 20:
                self.ui.kv(
                    "Battery Level",
                    f"{battery}% - TOO LOW! Please charge to at least 50%.",
                    "danger",
                )
            elif battery < 50:
                self.ui.kv(
                    "Battery Level",
                    f"{battery}% - Warning: At least 50% recommended.",
                    "warn",
                )
            else:
                self.ui.kv("Battery Level", f"{battery}% (OK)", "ok")

            # HyperOS compatibility check (< 3.0.304)
            hos = self.verify.check_hyperos_compatibility()
            if hos.was_detected:
                self.ui.kv(
                    "HyperOS Version",
                    f"{hos.detected_version} (from {hos.source_property})",
                    "danger" if hos.is_patched else "ok",
                )
                self.ui.box(
                    "HyperOS Compatibility",
                    [hos.message],
                    kind="danger" if hos.is_patched else "ok",
                )
            else:
                self.ui.box("HyperOS Compatibility", [hos.message], kind="warn")

            self.statuses[2] = "done"
            self.ui.pause()
            return "stay"

        if choice == "n":
            self.statuses[2] = "done"
            return "next"
        if choice == "p":
            return "prev"
        if choice == "j":
            return "jump"
        return "quit"

    # ------------------------------------------------------------------
    # Step 3: Phase 1 - SELinux Exploit
    # ------------------------------------------------------------------
    def _step3_phase1_selinux(self) -> str:
        self.logger.info("Step 3 (SELinux Exploit) loaded")
        self.ui.header(
            3,
            "Step 3: Phase 1 - SELinux Exploit",
            STEP_SHORT_NAMES,
            self.statuses,
            badge=("CRITICAL", "warn"),
        )

        self.ui.box(
            "What happens in Phase 1?",
            [
                "Phase 1 reboots your phone to Fastboot and runs:",
                "  fastboot oem set-gpu-preemption-value 0 androidboot.selinux=permissive",
                "  fastboot continue",
                "This temporarily sets SELinux to permissive so Phase 2 can write the unlock payload.",
            ],
            kind="info",
        )
        self.ui.box(
            "IMPORTANT: Black Screen!",
            [
                "Your device screen will go BLACK during boot — THIS IS NORMAL!",
                "Wait a few seconds for the USB device to reconnect (you can verify with Step 4's ADB check), then proceed IMMEDIATELY to Phase 2. Do NOT wait for a full GUI reboot!",
            ],
            kind="danger",
        )

        choice = self.ui.menu(
            [
                ("1", "Check ADB Connection"),
                ("2", "Start Phase 1 (runs phase1_selinux.sh)"),
                ("n", "Next Step (Step 4: Phase 2 - Bootloader Unlock)"),
                ("p", "Previous Step"),
                ("j", "Jump to step"),
                ("q", "Quit"),
            ]
        )

        if choice == "1":
            print()
            ok, msg = self.verify.verify_adb_connection(retries=1)
            self.ui.kv("ADB Status", msg, "ok" if ok else "danger")
            self.ui.pause()
            return "stay"

        if choice == "2":
            print()
            self.logger.info("Phase 1 SELinux Exploit requested")
            res = self.runner.run_bundled_script("phase1_selinux.sh")
            print()
            if res.ok:
                self.statuses[3] = "done"
                self.ui.box(
                    "Phase 1 Complete",
                    [
                        "The screen will now stay BLACK. This is normal.",
                        "Wait for USB reconnection, then proceed directly to Step 4 (Phase 2)!",
                    ],
                    kind="ok",
                )
            else:
                self.ui.box(
                    "Phase 1 Failed",
                    [
                        f"Script exited with code {res.exit_code}. {res.error_message}",
                        "Troubleshooting: If it timed out waiting for Fastboot, verify udev rules (Step 1), try a USB 2.0 port/different cable, or run 'fastboot devices' to check permissions.",
                    ],
                    kind="danger",
                )
            self.ui.pause()
            return "stay"

        if choice == "n":
            return "next"
        if choice == "p":
            return "prev"
        if choice == "j":
            return "jump"
        return "quit"

    # ------------------------------------------------------------------
    # Step 4: Phase 2 - Bootloader Unlock (IRREVERSIBLE)
    # ------------------------------------------------------------------
    def _step4_phase2_unlock(self) -> str:
        self.logger.info("Step 4 (Bootloader Unlock) loaded")
        self.ui.header(
            4,
            "Step 4: Phase 2 - Bootloader Unlock",
            STEP_SHORT_NAMES,
            self.statuses,
            badge=("IRREVERSIBLE", "danger"),
        )

        self.ui.box(
            "What happens in Phase 2?",
            [
                "Phase 2 pushes gbl_efi_unlock.efi and writes it to the efisp partition via the MIUI mqsas service.",
                "It then reboots to Fastboot, verifies 'unlocked: yes', and reboots to Recovery.",
                "IMPORTANT: Your phone screen is black after Phase 1 — this is normal and ADB still works.",
            ],
            kind="info",
        )

        if self.phase2_ran and not self.phase2_confirmed:
            self.ui.box(
                "Confirm Phase 2 Result",
                [
                    "Only confirm success if the terminal output explicitly printed:",
                    "  [OK] Fastboot confirms the bootloader is unlocked.",
                    "and your device started moving into Recovery.",
                ],
                kind="warn",
            )
        elif self.phase2_confirmed:
            self.ui.kv("Phase 2 Status", "Confirmed unlocked by user. Ready for Step 5.", "ok")
            print()

        options = [
            ("1", "Check ADB Connection (Black Screen — 3 retries)"),
            ("2", "Start Phase 2 Bootloader Unlock (runs phase2_unlock.sh)"),
        ]
        if self.phase2_ran:
            options.append(("3", "Confirm terminal reported 'bootloader is unlocked' -> mark Step 4 done"))
            options.append(("4", "Reset Phase 2 status to retry"))
        options.extend(
            [
                ("n", "Next Step (Step 5: Recovery Wipe)"),
                ("p", "Previous Step"),
                ("j", "Jump to step"),
                ("q", "Quit"),
            ]
        )

        choice = self.ui.menu(options)

        if choice == "1":
            print()
            print("  Checking ADB connection (up to 3 retries for black screen)...")
            ok, msg = self.verify.verify_adb_connection(retries=3, delay_sec=2.0)
            if ok:
                self.ui.kv("ADB Status", f"ADB connected (Black Screen) - Ready for Phase 2 ({msg})", "ok")
            else:
                self.ui.kv("ADB Status", f"No device detected. Wait for USB reconnect and try again. ({msg})", "danger")
            self.ui.pause()
            return "stay"

        if choice == "2":
            print()
            self.ui.box(
                "CONFIRM BOOTLOADER UNLOCK",
                [
                    "WARNING: The bootloader unlock is IRREVERSIBLE!",
                    "The EFI partition will be overwritten and the device will reboot into Recovery.",
                    "Do NOT unplug or interrupt the device while this runs!",
                ],
                kind="danger",
            )
            if not self.ui.confirm_yes("Proceed with Phase 2 Bootloader Unlock?", strict=True):
                self.logger.info("Phase 2 cancelled by user")
                return "stay"

            self.logger.info("Phase 2 Bootloader Unlock requested")
            print()
            res = self.runner.run_bundled_script("phase2_unlock.sh")
            self.phase2_ran = True
            self.phase2_confirmed = False
            print()
            if res.ok and "Fastboot confirms the bootloader is unlocked" in res.output:
                self.ui.box(
                    "Fastboot Confirmed Unlock",
                    [
                        "Phase 2 script completed and Fastboot reported: unlocked: yes.",
                        "Please review the output above and select option [3] to confirm before continuing to Step 5.",
                    ],
                    kind="ok",
                )
            else:
                self.ui.box(
                    "Phase 2 Did NOT Confirm Unlock",
                    [
                        f"Script exited with code {res.exit_code}. {res.error_message}",
                        "Do NOT continue to Step 5 yet. Review the output above and retry Phase 2.",
                    ],
                    kind="danger",
                )
            self.ui.pause()
            return "stay"

        if choice == "3" and self.phase2_ran:
            self.phase2_confirmed = True
            self.statuses[4] = "done"
            self.logger.info("Phase 2 confirmed by user after terminal review")
            print(self.ui.green("  [OK] Phase 2 confirmed. Proceeding to Step 5..."))
            self.ui.pause()
            return "next"

        if choice == "4" and self.phase2_ran:
            self.phase2_ran = False
            self.phase2_confirmed = False
            self.statuses[4] = "pending"
            self.logger.info("Phase 2 reset requested after terminal review")
            return "stay"

        if choice == "n":
            if not self.phase2_confirmed:
                if not self.ui.confirm_yes(
                    "Phase 2 unlock has not been confirmed yet. Are you sure you want to continue to Step 5?"
                ):
                    return "stay"
            return "next"
        if choice == "p":
            return "prev"
        if choice == "j":
            return "jump"
        return "quit"

    # ------------------------------------------------------------------
    # Step 5: Recovery Wipe
    # ------------------------------------------------------------------
    def _step5_recovery_wipe(self) -> str:
        self.logger.info("Step 5 (Recovery Wipe) loaded")
        self.ui.header(5, "Step 5: Recovery Wipe", STEP_SHORT_NAMES, self.statuses)

        self.ui.box(
            "Navigation in Recovery",
            [
                "Volume Up / Down: Navigate up and down",
                "Power Button:     Confirm selection",
            ],
            kind="info",
        )

        self.ui.bullets(
            "Perform the Factory Data Wipe on your phone:",
            [
                'Select "Wipe Data" and confirm with the Power button.',
                'Select "Wipe All Data" and confirm.',
                'Select "Confirm" and wait until the wipe finishes.',
                'Select "Back to Main Menu", then select "Reboot" -> "Reboot to System".',
            ],
        )

        self.ui.box(
            "What happens next?",
            [
                "The first boot after wiping may take several minutes.",
                "Wait until the system starts fresh before continuing to Step 6.",
            ],
            kind="warn",
        )

        choice = self.ui.menu(
            [
                ("n", "Wipe & reboot complete — Next Step (Step 6: Mi Account Verification)"),
                ("p", "Previous Step"),
                ("j", "Jump to step"),
                ("q", "Quit"),
            ]
        )
        if choice == "n":
            self.statuses[5] = "done"
            return "next"
        if choice == "p":
            return "prev"
        if choice == "j":
            return "jump"
        return "quit"

    # ------------------------------------------------------------------
    # Step 6: Optional Mi Account Verification
    # ------------------------------------------------------------------
    def _step6_mi_account(self) -> str:
        self.logger.info("Step 6 (Optional Mi Account Verification) loaded")
        self.ui.header(
            6,
            "Step 6: Mi Account Verification (Optional)",
            STEP_SHORT_NAMES,
            self.statuses,
            badge=("OPTIONAL", "info"),
        )

        self.ui.box(
            "When is this step needed?",
            [
                "Only use this step if a Mi Account was previously signed in on the device and the phone shows the Chinese Mi Account verification lock screen after reboot.",
                "If no Mi Account was signed in, simply skip directly to Step 7.",
            ],
            kind="info",
        )

        self.ui.bullets(
            "If you see the Chinese Mi Account screen:",
            [
                "Insert a SIM card with active mobile data (Wi-Fi settings may not be accessible on this screen).",
                "Tap the button at the bottom of the screen to continue.",
                "Enter your Mi Account password.",
                "Wait for the device to verify your account and boot into the system.",
            ],
        )

        choice = self.ui.menu(
            [
                ("1", "I saw & completed the Chinese Mi Account verification -> Step 7"),
                ("s", "Skip (no Mi Account screen appeared) -> Step 7"),
                ("p", "Previous Step"),
                ("j", "Jump to step"),
                ("q", "Quit"),
            ]
        )
        if choice == "1":
            self.logger.info("Step 6: Chinese Mi Account screen confirmed by user")
            self.statuses[6] = "done"
            return "next"
        if choice == "s":
            self.logger.info("Step 6: Optional Mi Account step skipped")
            self.statuses[6] = "skipped"
            return "next"
        if choice == "p":
            return "prev"
        if choice == "j":
            return "jump"
        return "quit"

    # ------------------------------------------------------------------
    # Step 7: Cleanup & Safety (Flash efisp_blank.img & misc_wipedata_mi.img)
    # ------------------------------------------------------------------
    def _step7_cleanup(self) -> str:
        self.logger.info("Step 7 (Cleanup & Safety) loaded")
        self.ui.header(
            7,
            "Step 7: Cleanup & Safety",
            STEP_SHORT_NAMES,
            self.statuses,
            badge=("CRITICAL", "danger"),
        )

        self.ui.box(
            "CRITICAL WARNING — DO NOT SKIP!",
            [
                "The original cleanup images (efisp_blank.img & misc_wipedata_mi.img) MUST be flashed before the bootloader is ever re-locked!",
                "Without this cleanup, re-locking the bootloader will BRICK the device.",
                "Applying cleanup removes the orange/modified boot text, restores a safe re-lock state, and may trigger a fresh setup after reboot.",
            ],
            kind="danger",
        )

        self.ui.bullets(
            "Before running Step 7:",
            [
                "Complete the initial device setup (language, Wi-Fi, etc.).",
                "Re-enable Developer Options and USB Debugging (Settings > Additional Settings > Developer Options).",
                "Connect the phone via USB and authorize ADB.",
            ],
        )

        self.ui.kv(
            "Unlock Check",
            "Verified unlocked" if self.step7_unlocked_verified else "Not verified yet",
            "ok" if self.step7_unlocked_verified else "warn",
        )
        self.ui.kv(
            "Cleanup Images",
            "Flashed successfully" if self.step7_cleanup_done else "Not flashed yet",
            "ok" if self.step7_cleanup_done else "warn",
        )
        print()

        choice = self.ui.menu(
            [
                ("1", "Check Bootloader Unlock Status (via ADB properties)"),
                ("2", "Step 7.1: Boot into Fastboot Mode & verify connection"),
                ("3", "Step 7.2: Apply Cleanup Images (flashes efisp & misc)"),
                ("4", "Step 7.3: Reboot to System (from Fastboot)"),
                ("n", "Next Step (Step 8: Optional Xiaomi.eu Custom ROM)"),
                ("p", "Previous Step"),
                ("j", "Jump to step"),
                ("q", "Quit"),
            ]
        )

        if choice == "1":
            print()
            bl = self.verify.check_bootloader_status()
            if not bl.readable:
                self.ui.box("Unlock Status Unreadable", [bl.message], kind="warn")
            elif bl.is_unlocked:
                self.step7_unlocked_verified = True
                self.ui.box(
                    "Bootloader Confirmed Unlocked",
                    [
                        bl.message,
                        f"flash.locked={bl.flash_locked}, vbmeta.device_state={bl.device_state}, verifiedbootstate={bl.verified_boot_state}",
                    ],
                    kind="ok",
                )
            else:
                self.ui.box(
                    "Bootloader Appears Locked",
                    [
                        bl.message,
                        f"flash.locked={bl.flash_locked}, vbmeta.device_state={bl.device_state}, verifiedbootstate={bl.verified_boot_state}",
                    ],
                    kind="danger",
                )
            self.ui.pause()
            return "stay"

        if choice == "2":
            print()
            self.logger.info("Boot to Fastboot requested")
            res = self.runner.run_bundled_script("boot_into_fastboot.sh")
            if res.ok:
                print("\n  Waiting for Fastboot device...")
                fb_ok, fb_msg = self.verify.verify_fastboot_mode(retries=15, delay_sec=1.5)
                self.ui.kv("Fastboot Status", fb_msg, "ok" if fb_ok else "warn")
            else:
                print(self.ui.yellow("  If the phone is already in Fastboot, checking Fastboot directly..."))
                fb_ok, fb_msg = self.verify.verify_fastboot_mode(retries=2, delay_sec=1.0)
                self.ui.kv("Fastboot Status", fb_msg, "ok" if fb_ok else "danger")
            self.ui.pause()
            return "stay"

        if choice == "3":
            print()
            fb_ok, fb_msg = self.verify.verify_fastboot_mode(retries=2, delay_sec=1.0)
            if not fb_ok:
                self.ui.box(
                    "Fastboot Device Not Detected",
                    [
                        fb_msg,
                        "Please run option [2] (Boot into Fastboot Mode) first, or enter Fastboot manually (Volume Down + Power).",
                    ],
                    kind="danger",
                )
                self.ui.pause()
                return "stay"

            self.ui.box(
                "CONFIRM CLEANUP IMAGES",
                [
                    "WARNING: The original cleanup images will now be flashed to efisp and misc!",
                    "This restores safe re-lock state, removes orange boot text, and may trigger a fresh setup after reboot.",
                ],
                kind="warn",
            )
            if not self.ui.confirm_yes("Flash efisp and misc cleanup images now?", strict=True):
                self.logger.info("Cleanup image flash cancelled by user")
                return "stay"

            self.logger.info("Cleanup image flash requested")
            print()
            res = self.runner.run_bundled_script("erase_efisp.sh")
            print()
            if res.ok:
                self.step7_cleanup_done = True
                self.statuses[7] = "done"
                self.ui.box(
                    "Cleanup Images Applied",
                    [
                        "efisp and misc cleanup images flashed successfully!",
                        "Select option [4] to reboot to system.",
                    ],
                    kind="ok",
                )
            else:
                self.ui.box(
                    "Cleanup Flash Failed",
                    [f"erase_efisp.sh exited with code {res.exit_code}. {res.error_message}"],
                    kind="danger",
                )
            self.ui.pause()
            return "stay"

        if choice == "4":
            print()
            self.logger.info("Reboot to system requested")
            res = self.runner.run_bundled_script("reboot_system.sh")
            if not res.ok:
                self.ui.box(
                    "Manual Reboot",
                    [
                        "Could not reboot automatically. Please reboot manually using:",
                        "Volume Up/Down to select 'Start' and Power to confirm.",
                    ],
                    kind="warn",
                )
            self.ui.pause()
            return "stay"

        if choice == "n":
            if not self.step7_cleanup_done:
                if not self.ui.confirm_yes(
                    "Cleanup images have NOT been flashed yet! Skip anyway? (NOT recommended)"
                ):
                    return "stay"
            return "next"
        if choice == "p":
            return "prev"
        if choice == "j":
            return "jump"
        return "quit"

    # ------------------------------------------------------------------
    # Step 8: Optional Custom ROM (Xiaomi.eu)
    # ------------------------------------------------------------------
    def _step8_custom_rom(self) -> str:
        self.logger.info("Step 8 (Custom ROM) loaded")
        self.ui.header(
            8,
            "Step 8: Install Xiaomi.eu Custom ROM (Optional)",
            STEP_SHORT_NAMES,
            self.statuses,
            badge=("OPTIONAL", "info"),
        )

        self.ui.box(
            "IMPORTANT: Do NOT re-lock bootloader with a Custom ROM!",
            [
                "If you install Xiaomi.eu or any other custom ROM, NEVER re-lock the bootloader!",
                "Re-locking with a custom ROM will brick your device.",
            ],
            kind="danger",
        )

        device_display = (
            f"{self.selected_device[0]} ({self.selected_device[1]})"
            if self.selected_device
            else "Not selected"
        )
        self.ui.kv("Selected Device", device_display, "info" if self.selected_device else "plain")
        self.ui.kv("Xiaomi.eu Download", XIAOMI_EU_URL, "info")
        self.ui.kv(
            "ROM Flash Script",
            str(self.selected_rom_script) if self.selected_rom_script else "Not selected",
            "ok" if self.selected_rom_script else "plain",
        )
        print()

        choice = self.ui.menu(
            [
                ("1", "Select your device model (to see Xiaomi.eu codename)"),
                ("2", "Verify ADB Connection"),
                ("3", "Boot into Fastboot Mode & verify Fastboot connection"),
                ("4", "Select extracted Xiaomi.eu ROM folder (auto-finds Linux flash script)"),
                ("5", "Flash Xiaomi.eu ROM (runs selected Linux installer script)"),
                ("f", "Finish Wizard"),
                ("p", "Previous Step"),
                ("j", "Jump to step"),
                ("q", "Quit"),
            ]
        )

        if choice == "1":
            print()
            for idx, (name, code) in enumerate(SUPPORTED_DEVICES, 1):
                print(f"    [{idx}] {name} ({code})")
            print()
            raw = self.ui.prompt_text(f"Choose device (1-{len(SUPPORTED_DEVICES)})")
            if raw.isdigit():
                i = int(raw) - 1
                if 0 <= i < len(SUPPORTED_DEVICES):
                    self.selected_device = SUPPORTED_DEVICES[i]
                    self.logger.info(f"Device selected: {self.selected_device[0]} ({self.selected_device[1]})")
                    print(
                        self.ui.green(
                            f"\n  Download the HyperOS ROM for '{self.selected_device[1]}' from:\n  {XIAOMI_EU_URL}"
                        )
                    )
                    print("  Extract the ZIP to a folder on your Linux PC, then choose option [4].")
                    self.ui.pause()
            return "stay"

        if choice == "2":
            print()
            ok, msg = self.verify.verify_adb_connection(retries=1)
            self.ui.kv("ADB Status", msg, "ok" if ok else "danger")
            self.ui.pause()
            return "stay"

        if choice == "3":
            print()
            self.logger.info("Boot to Fastboot for ROM installation requested")
            res = self.runner.run_bundled_script("boot_into_fastboot.sh")
            if res.ok:
                print("\n  Waiting for Fastboot device...")
                fb_ok, fb_msg = self.verify.verify_fastboot_mode(retries=15, delay_sec=1.5)
                self.ui.kv("Fastboot Status", fb_msg, "ok" if fb_ok else "warn")
            else:
                fb_ok, fb_msg = self.verify.verify_fastboot_mode(retries=2, delay_sec=1.0)
                self.ui.kv("Fastboot Status", fb_msg, "ok" if fb_ok else "danger")
            self.ui.pause()
            return "stay"

        if choice == "4":
            print()
            raw_path = self.ui.prompt_text("Enter path to extracted Xiaomi.eu ROM folder")
            if not raw_path:
                return "stay"
            folder = Path(os.path.expanduser(raw_path)).resolve()
            if not folder.is_dir():
                self.ui.box("Folder Not Found", [f"Not a valid directory: {folder}"], kind="danger")
                self.ui.pause()
                return "stay"

            self.logger.info(f"ROM folder selected: {folder}")
            matches = find_xiaomi_eu_linux_installers(folder)
            if not matches:
                self.ui.box(
                    "Linux Installer Script Not Found",
                    [
                        f"Could not find a Xiaomi.eu Linux installer script (e.g. {ROM_INSTALLER_PRIORITY[0]}) under:",
                        f"  {folder}",
                        "Make sure you extracted the Xiaomi.eu Fastboot ROM ZIP completely.",
                    ],
                    kind="danger",
                )
            elif len(matches) > 1:
                self.logger.warning(f"Multiple Xiaomi.eu installers found under: {folder}")
                print(self.ui.yellow("\n  Multiple Linux flash scripts were found:"))
                for idx, m in enumerate(matches, 1):
                    print(f"    [{idx}] {m}")
                pick = self.ui.prompt_text(f"Select which script to use (1-{len(matches)}) or blank to cancel")
                if pick.isdigit() and 1 <= int(pick) <= len(matches):
                    self.selected_rom_script = matches[int(pick) - 1]
                    self.logger.info(f"Installer selected: {self.selected_rom_script}")
                    print(self.ui.green(f"  [OK] Selected: {self.selected_rom_script}"))
            else:
                self.selected_rom_script = matches[0]
                self.logger.info(f"Installer found: {self.selected_rom_script}")
                self.ui.box("Installer Found", [str(self.selected_rom_script)], kind="ok")
            self.ui.pause()
            return "stay"

        if choice == "5":
            print()
            if self.selected_rom_script is None or not self.selected_rom_script.is_file():
                self.ui.box(
                    "No ROM Script Selected",
                    ["Please choose option [4] first to locate your extracted Xiaomi.eu ROM script."],
                    kind="warn",
                )
                self.ui.pause()
                return "stay"

            fb_ok, fb_msg = self.verify.verify_fastboot_mode(retries=2, delay_sec=1.0)
            if not fb_ok:
                self.ui.box(
                    "Fastboot Device Not Detected",
                    [fb_msg, "Boot your phone into Fastboot mode (option [3]) before flashing the ROM."],
                    kind="danger",
                )
                self.ui.pause()
                return "stay"

            self.ui.box(
                "CONFIRM ROM FLASH",
                [
                    f"Script: {self.selected_rom_script}",
                    f"Working dir: {self.selected_rom_script.parent}",
                    "NOTE: First-install Xiaomi.eu scripts FORMAT user data!",
                    "Do NOT unplug the phone until flashing completes.",
                ],
                kind="warn",
            )
            if not self.ui.confirm_yes("Run Xiaomi.eu Linux installer now?", strict=True):
                return "stay"

            print()
            res = self.runner.run_external_rom_script(self.selected_rom_script)
            print()
            if res.ok:
                self.statuses[8] = "done"
                self.ui.box(
                    "Xiaomi.eu Installer Completed",
                    ["The Xiaomi.eu installer exited with code 0. Wait for your phone to boot into HyperOS."],
                    kind="ok",
                )
            else:
                self.ui.box(
                    "Installer Exited With Errors",
                    [f"Exit code: {res.exit_code}. Please review the installer output above."],
                    kind="danger",
                )
            self.ui.pause()
            return "stay"

        if choice == "f":
            if self.statuses[8] == "pending":
                self.statuses[8] = "skipped"
            return "next"
        if choice == "p":
            return "prev"
        if choice == "j":
            return "jump"
        return "quit"


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="xiaomi-sm8850-BL-unlocker",
        description="Xiaomi SM8850 Bootloader Unlocker & Flash Tool (Linux Terminal Edition)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--step",
        type=int,
        default=0,
        choices=range(len(STEP_SHORT_NAMES)),
        metavar="0-8",
        help="Start the wizard directly at step N (0=Welcome .. 8=Custom ROM).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Run non-interactive system & device diagnostics and exit.",
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable ANSI colors.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    base_dir = Path(__file__).resolve().parent.parent
    use_color = False if args.no_color else None
    wizard = Xiaomi17Wizard(base_dir=base_dir, use_color=use_color)
    if args.check:
        return wizard.run_diagnostics()
    return wizard.run(start_step=args.step)


if __name__ == "__main__":
    sys.exit(main())
