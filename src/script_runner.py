"""Safe script runner with path validation and live output streaming."""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

from .logger import SessionLogger


@dataclass
class ScriptResult:
    exit_code: int
    output: str
    timed_out: bool = False
    cancelled: bool = False
    error_message: str = ""

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out and not self.cancelled


class ScriptRunner:
    """Executes bundled shell scripts (or an explicit user-confirmed ROM installer)."""

    def __init__(self, base_dir: Path, logger: SessionLogger) -> None:
        self.base_dir = base_dir.resolve()
        self.scripts_dir = (self.base_dir / "resources" / "scripts").resolve()
        self.logger = logger

    def _validate_bundled_script(self, script_name: str) -> Path:
        if (
            not script_name
            or ".." in script_name
            or "/" in script_name
            or "\\" in script_name
            or "~" in script_name
        ):
            self.logger.error(f"SECURITY BLOCK: Unsafe script name rejected: {script_name}")
            raise ValueError(f"Unsafe script name rejected: {script_name}")

        candidate = (self.scripts_dir / script_name).resolve()
        try:
            candidate.relative_to(self.scripts_dir)
        except ValueError as exc:
            self.logger.error(f"SECURITY: Script path not in allowed directory: {candidate}")
            raise ValueError(f"Script path outside allowed directory: {candidate}") from exc

        if not candidate.is_file():
            self.logger.error(f"Script not found: {candidate}")
            raise FileNotFoundError(f"Script not found: {candidate}")
        return candidate

    def run_bundled_script(
        self,
        script_name: str,
        args: Optional[Iterable[str]] = None,
        timeout_sec: Optional[int] = None,
        stream: bool = True,
    ) -> ScriptResult:
        script_path = self._validate_bundled_script(script_name)
        return self._run_bash_script(
            script_path=script_path,
            cwd=script_path.parent,
            args=list(args) if args else [],
            timeout_sec=timeout_sec,
            stream=stream,
        )

    def run_external_rom_script(
        self,
        script_path: Path,
        timeout_sec: Optional[int] = None,
        stream: bool = True,
    ) -> ScriptResult:
        resolved = script_path.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"ROM installer script not found: {resolved}")
        return self._run_bash_script(
            script_path=resolved,
            cwd=resolved.parent,
            args=[],
            timeout_sec=timeout_sec,
            stream=stream,
            interactive=True,
        )

    def _run_bash_script(
        self,
        script_path: Path,
        cwd: Path,
        args: List[str],
        timeout_sec: Optional[int],
        stream: bool,
        interactive: bool = False,
    ) -> ScriptResult:
        cmd = ["bash", str(script_path), *args]
        self.logger.info(f"Starting script: {script_path} (args={args}, cwd={cwd})")

        env = os.environ.copy()
        if interactive:
            # Allow interactive stdin prompts inside third-party scripts (e.g., Xiaomi.eu confirmation)
            try:
                proc = subprocess.run(cmd, cwd=str(cwd), env=env, timeout=timeout_sec, check=False)
                self.logger.info(f"Interactive script completed with exit code: {proc.returncode}")
                return ScriptResult(exit_code=proc.returncode, output="")
            except subprocess.TimeoutExpired:
                self.logger.error(f"Script timed out after {timeout_sec}s: {script_path}")
                return ScriptResult(
                    exit_code=-1,
                    output="",
                    timed_out=True,
                    error_message=f"Operation timed out after {timeout_sec} seconds",
                )
            except KeyboardInterrupt:
                self.logger.warning(f"Script cancelled by user: {script_path}")
                return ScriptResult(
                    exit_code=130,
                    output="",
                    cancelled=True,
                    error_message="Operation cancelled by user",
                )

        collected: List[str] = []
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                collected.append(line)
                self.logger.info(f"[SCRIPT OUTPUT] {line.rstrip()}")
                if stream:
                    sys.stdout.write(line)
                    sys.stdout.flush()
            exit_code = proc.wait(timeout=timeout_sec)
            self.logger.info(f"Script completed with exit code: {exit_code}")
            return ScriptResult(exit_code=exit_code, output="".join(collected))
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            self.logger.error(f"Operation timed out after {timeout_sec} seconds")
            return ScriptResult(
                exit_code=-1,
                output="".join(collected),
                timed_out=True,
                error_message=f"Operation timed out after {timeout_sec} seconds",
            )
        except KeyboardInterrupt:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            self.logger.warning("Operation cancelled by user")
            return ScriptResult(
                exit_code=130,
                output="".join(collected),
                cancelled=True,
                error_message="Operation cancelled by user",
            )
