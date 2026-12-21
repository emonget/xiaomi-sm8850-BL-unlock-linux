"""ADB, Fastboot, and Device Verification services (ported from C# original)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from .logger import SessionLogger

# Exact HyperOS patch cutoff extracted from the original Xiaomi17FlashTool.dll
PATCHED_HYPEROS_VERSION: Tuple[int, int, int] = (3, 0, 304)

HYPEROS_VERSION_PROPERTIES: Tuple[str, ...] = (
    "ro.mi.os.version.incremental",
    "ro.system.build.version.incremental",
    "ro.build.version.incremental",
    "ro.vendor.build.version.incremental",
)

PROP_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")
BATTERY_LEVEL_RE = re.compile(r"level:\s*(\d+)")


@dataclass
class CommandResult:
    exit_code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


@dataclass
class HyperOsCompatibilityResult:
    was_detected: bool
    detected_version: str
    is_patched: bool
    message: str
    source_property: str = ""


@dataclass
class BootloaderStatusResult:
    readable: bool
    is_unlocked: bool
    flash_locked: str
    device_state: str
    verified_boot_state: str
    message: str


def _resolve_tool(base_dir: Path, name: str, env_var: str) -> Optional[Path]:
    override = os.environ.get(env_var)
    if override:
        p = Path(override)
        if p.is_file() and os.access(p, os.X_OK):
            return p

    bundled = base_dir / "resources" / "bin" / name
    if bundled.is_file() and os.access(bundled, os.X_OK):
        return bundled

    system_bin = shutil.which(name)
    if system_bin:
        return Path(system_bin)
    return None


class AdbService:
    """Wrapper around the adb binary."""

    def __init__(self, base_dir: Path, logger: SessionLogger) -> None:
        self.base_dir = base_dir
        self.logger = logger
        self._path: Optional[Path] = _resolve_tool(base_dir, "adb", "XIAOMI17_ADB")
        if self._path:
            self.logger.info(f"AdbService: Initialized successfully ({self._path})")
        else:
            self.logger.warning("AdbService: adb binary not found")

    def refresh(self) -> None:
        self._path = _resolve_tool(self.base_dir, "adb", "XIAOMI17_ADB")

    @property
    def is_available(self) -> bool:
        return self._path is not None

    @property
    def binary_path(self) -> Optional[Path]:
        return self._path

    def run(self, args: List[str], timeout_sec: int = 30) -> CommandResult:
        if self._path is None:
            self.refresh()
        if self._path is None:
            return CommandResult(exit_code=127, stdout="", stderr="Error: adb not found")
        try:
            proc = subprocess.run(
                [str(self._path), *args],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                check=False,
            )
            if proc.stderr.strip():
                self.logger.info(f"AdbService stderr: {proc.stderr.strip()}")
            self.logger.info(f"AdbService: '{' '.join(args)}' exit code: {proc.returncode}")
            return CommandResult(proc.returncode, proc.stdout, proc.stderr)
        except subprocess.TimeoutExpired:
            self.logger.error(f"AdbService timeout running: {' '.join(args)}")
            return CommandResult(exit_code=124, stdout="", stderr="ADB command timed out")
        except OSError as exc:
            self.logger.exception("AdbService.run", exc)
            return CommandResult(exit_code=1, stdout="", stderr=f"Failed to start ADB process: {exc}")

    def list_devices(self) -> Tuple[List[str], List[str], List[str], List[str]]:
        """Returns (authorized_serials, unauthorized_serials, offline_serials, no_permissions_serials)."""
        res = self.run(["devices"], timeout_sec=15)
        authorized: List[str] = []
        unauthorized: List[str] = []
        offline: List[str] = []
        no_permissions: List[str] = []
        if not res.ok:
            return authorized, unauthorized, offline, no_permissions
        for line in res.stdout.splitlines():
            line = line.strip()
            if not line or line.startswith("List of devices"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial = parts[0]
            rest = line[len(serial) :].strip().lower()
            if rest.startswith("device"):
                authorized.append(serial)
            elif rest.startswith("unauthorized"):
                unauthorized.append(serial)
            elif rest.startswith("offline"):
                offline.append(serial)
            elif rest.startswith("no permissions"):
                no_permissions.append(serial)
        return authorized, unauthorized, offline, no_permissions

    def is_device_connected(self) -> bool:
        authorized, _, _, _ = self.list_devices()
        connected = len(authorized) > 0
        self.logger.info(f"AdbService: Device connected: {connected}")
        return connected

    def get_prop(self, prop_name: str) -> Optional[str]:
        if not PROP_NAME_RE.match(prop_name):
            self.logger.warning(f"AdbService: Rejected invalid property name '{prop_name}'")
            return None
        res = self.run(["shell", "getprop", prop_name], timeout_sec=15)
        if not res.ok:
            return None
        value = res.stdout.strip()
        return value if value else None

    def reboot_bootloader(self) -> CommandResult:
        return self.run(["reboot", "bootloader"], timeout_sec=30)

    def reboot(self) -> CommandResult:
        return self.run(["reboot"], timeout_sec=30)


class FastbootService:
    """Wrapper around the fastboot binary."""

    def __init__(self, base_dir: Path, logger: SessionLogger) -> None:
        self.base_dir = base_dir
        self.logger = logger
        self._path: Optional[Path] = _resolve_tool(base_dir, "fastboot", "XIAOMI17_FASTBOOT")
        if self._path:
            self.logger.info(f"FastbootService: Initialized successfully ({self._path})")
        else:
            self.logger.warning("FastbootService: fastboot binary not found")

    def refresh(self) -> None:
        self._path = _resolve_tool(self.base_dir, "fastboot", "XIAOMI17_FASTBOOT")

    @property
    def is_available(self) -> bool:
        return self._path is not None

    @property
    def binary_path(self) -> Optional[Path]:
        return self._path

    def run(self, args: List[str], timeout_sec: int = 30) -> CommandResult:
        if self._path is None:
            self.refresh()
        if self._path is None:
            return CommandResult(exit_code=127, stdout="", stderr="Error: fastboot not found")
        try:
            proc = subprocess.run(
                [str(self._path), *args],
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                check=False,
            )
            self.logger.info(f"FastbootService: '{' '.join(args)}' exit code: {proc.returncode}")
            return CommandResult(proc.returncode, proc.stdout, proc.stderr)
        except subprocess.TimeoutExpired:
            self.logger.error(f"FastbootService timeout running: {' '.join(args)}")
            return CommandResult(exit_code=124, stdout="", stderr="Fastboot command timed out")
        except OSError as exc:
            self.logger.exception("FastbootService.run", exc)
            return CommandResult(exit_code=1, stdout="", stderr=f"Failed to start Fastboot process: {exc}")

    def list_devices_detailed(self) -> Tuple[List[str], List[str]]:
        """Returns (fastboot_serials, no_permissions_serials)."""
        res = self.run(["devices"], timeout_sec=15)
        devices: List[str] = []
        no_permissions: List[str] = []
        if not res.ok:
            return devices, no_permissions
        for line in res.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial = parts[0]
            rest = line[len(serial) :].strip().lower()
            if rest.startswith("fastboot"):
                devices.append(serial)
            elif rest.startswith("no permissions"):
                no_permissions.append(serial)
        return devices, no_permissions

    def list_devices(self) -> List[str]:
        devices, _ = self.list_devices_detailed()
        return devices

    def is_device_in_fastboot(self) -> bool:
        in_fb = len(self.list_devices()) > 0
        self.logger.info(f"FastbootService: Device in fastboot: {in_fb}")
        return in_fb


class DeviceVerificationService:
    """High-level device checks matching the Windows app's DeviceVerificationService."""

    def __init__(self, adb: AdbService, fastboot: FastbootService, logger: SessionLogger) -> None:
        self.adb = adb
        self.fastboot = fastboot
        self.logger = logger

    def verify_adb_connection(self, retries: int = 1, delay_sec: float = 1.5) -> Tuple[bool, str]:
        self.logger.info("Verifying ADB connection")
        for attempt in range(1, retries + 1):
            authorized, unauthorized, offline, no_permissions = self.adb.list_devices()
            if authorized:
                self.logger.info("ADB device connection verified")
                return True, f"Device connected via ADB ({', '.join(authorized)})"
            if no_permissions:
                msg = (
                    f"Device detected ({', '.join(no_permissions)}) but NO PERMISSIONS. "
                    "Install/update udev rules ('./resources/scripts/setup_linux.sh --install-udev'), "
                    "replug USB, and run 'adb kill-server'."
                )
                self.logger.warning(msg)
                if attempt == retries:
                    return False, msg
            elif unauthorized:
                msg = (
                    f"Device detected ({', '.join(unauthorized)}) but UNAUTHORIZED. "
                    "Accept the 'Allow USB debugging' dialog on your phone."
                )
                self.logger.warning(msg)
                if attempt == retries:
                    return False, msg
            elif offline:
                msg = f"Device detected ({', '.join(offline)}) but OFFLINE. Reconnect USB cable."
                self.logger.warning(msg)
                if attempt == retries:
                    return False, msg
            if attempt < retries:
                self.logger.info(f"ADB verification attempt {attempt} failed, retrying...")
                time.sleep(delay_sec)
        self.logger.info("No device connected via ADB")
        return False, "No device connected via ADB"

    def verify_fastboot_mode(self, retries: int = 1, delay_sec: float = 1.5) -> Tuple[bool, str]:
        self.logger.info("Verifying device in Fastboot mode")
        for attempt in range(1, retries + 1):
            devices, no_permissions = self.fastboot.list_devices_detailed()
            if devices:
                self.logger.info("Device is in Fastboot mode")
                return True, f"Device is in Fastboot mode ({', '.join(devices)})"
            if no_permissions:
                msg = (
                    f"Fastboot device detected ({', '.join(no_permissions)}) but NO PERMISSIONS. "
                    "Install/update udev rules ('./resources/scripts/setup_linux.sh --install-udev') and replug USB."
                )
                self.logger.warning(msg)
                if attempt == retries:
                    return False, msg
            if attempt < retries:
                self.logger.info(f"Fastboot verification attempt {attempt} failed, retrying...")
                time.sleep(delay_sec)
        self.logger.info("Device not detected in Fastboot mode")
        return False, "Device not detected in Fastboot mode"

    def check_battery_level(self) -> Optional[int]:
        self.logger.info("Checking battery level")
        res = self.adb.run(["shell", "dumpsys", "battery"], timeout_sec=15)
        if not res.ok:
            self.logger.warning("Battery level check failed")
            return None
        match = BATTERY_LEVEL_RE.search(res.stdout)
        if not match:
            self.logger.warning("Battery level could not be parsed")
            return None
        level = int(match.group(1))
        self.logger.info(f"Battery level: {level}%")
        return level

    def check_hyperos_compatibility(self) -> HyperOsCompatibilityResult:
        self.logger.info("Checking HyperOS compatibility")
        for prop in HYPEROS_VERSION_PROPERTIES:
            val = self.adb.get_prop(prop)
            if not val:
                continue
            match = VERSION_RE.search(val)
            if not match:
                self.logger.info(
                    f"HyperOS version property '{prop}' did not contain a comparable version: {val}"
                )
                continue
            parsed = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
            ver_str = f"{parsed[0]}.{parsed[1]}.{parsed[2]}"
            is_patched = parsed >= PATCHED_HYPEROS_VERSION
            if is_patched:
                msg = (
                    f"{ver_str}. This version is too new (>= 3.0.304). "
                    "The security bug is already patched. Sorry, we cannot unlock this device."
                )
            else:
                msg = (
                    f"{ver_str}. This version is below the known patch level (3.0.304) "
                    "and can still be tested."
                )
            self.logger.info(f"HyperOS version detected from '{prop}': {val} | Patched: {is_patched}")
            return HyperOsCompatibilityResult(
                was_detected=True,
                detected_version=val,
                is_patched=is_patched,
                message=msg,
                source_property=prop,
            )

        return HyperOsCompatibilityResult(
            was_detected=False,
            detected_version="",
            is_patched=False,
            message=(
                "Could not read the HyperOS version from the device. "
                "You can still continue if the ADB connection is working."
            ),
        )

    def check_bootloader_status(self) -> BootloaderStatusResult:
        self.logger.info("Checking bootloader status")
        flash_locked = self.adb.get_prop("ro.boot.flash.locked") or ""
        device_state = self.adb.get_prop("ro.boot.vbmeta.device_state") or ""
        verified_boot = self.adb.get_prop("ro.boot.verifiedbootstate") or ""

        if not flash_locked and not device_state and not verified_boot:
            return BootloaderStatusResult(
                readable=False,
                is_unlocked=False,
                flash_locked="",
                device_state="",
                verified_boot_state="",
                message=(
                    "Could not read the bootloader state from the device. "
                    "Make sure ADB is authorized and the device is fully booted."
                ),
            )

        is_unlocked = (
            flash_locked.strip() == "0"
            or device_state.strip().lower() == "unlocked"
            or verified_boot.strip().lower() == "orange"
        )
        self.logger.info(
            f"Bootloader status | flash.locked={flash_locked}, "
            f"vbmeta.device_state={device_state}, verifiedbootstate={verified_boot}, "
            f"unlocked={is_unlocked}"
        )
        if is_unlocked:
            msg = "Bootloader status confirmed: unlocked. Step 7 can continue."
        else:
            msg = (
                "Bootloader status still appears to be locked. The unlock was most likely "
                "not successful. Please go back to Step 4 and run Phase 2 again."
            )
        return BootloaderStatusResult(
            readable=True,
            is_unlocked=is_unlocked,
            flash_locked=flash_locked or "unknown",
            device_state=device_state or "unknown",
            verified_boot_state=verified_boot or "unknown",
            message=msg,
        )
