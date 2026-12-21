"""Session file logger mirroring the Windows tool's logging behavior."""

from __future__ import annotations

import datetime
import platform
import traceback
from pathlib import Path
from typing import Optional

from . import __version__


class SessionLogger:
    """Writes timestamped session logs to logs/flashtool_YYYYMMDD_HHMMSS.log."""

    def __init__(self, base_dir: Path) -> None:
        self.logs_dir = base_dir / "logs"
        self.log_file: Optional[Path] = None
        self.file_logging_available = False

        try:
            self.logs_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            self.log_file = self.logs_dir / f"flashtool_{stamp}.log"
            self.file_logging_available = True
            self.info("=== Xiaomi 17 Unlock & Flash Tool (Linux) Session Started ===")
            self.info(f"Application Version: {__version__}")
            self.info(f"OS: {platform.platform()}")
            self.info(f"Log File: {self.log_file}")
        except OSError:
            self.log_file = None
            self.file_logging_available = False

    def _write(self, level: str, message: str) -> None:
        if not self.file_logging_available or self.log_file is None:
            return
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        line = f"[{now}] [{level:<7}] {message}\n"
        try:
            with self.log_file.open("a", encoding="utf-8") as handle:
                handle.write(line)
        except OSError:
            self.file_logging_available = False

    def info(self, message: str) -> None:
        self._write("INFO", message)

    def warning(self, message: str) -> None:
        self._write("WARNING", message)

    def error(self, message: str) -> None:
        self._write("ERROR", message)

    def exception(self, context: str, exc: BaseException) -> None:
        self._write("ERROR", f"Context: {context} | Exception: {type(exc).__name__} - {exc}")
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)).strip()
        if tb:
            self._write("ERROR", f"Stack Trace:\n{tb}")
