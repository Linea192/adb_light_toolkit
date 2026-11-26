"""ADB process and device helpers for ADByte Lite.

This module deliberately contains no GUI code so its command handling can be
unit-tested independently from the desktop interface.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Sequence


class ADBService:
    """Locate and execute Android Debug Bridge commands."""

    LEGACY_ADB_PATH = Path(
        r"D:\android version\ADB and Fastboot++ v1.1.1 Portable\adb.exe"
    )

    def __init__(self, adb_path: str | os.PathLike[str] | None = None) -> None:
        self.adb_path: Path | None = None
        if adb_path:
            candidate = Path(adb_path).expanduser()
            if candidate.is_file():
                self.adb_path = candidate.resolve()
        if self.adb_path is None:
            self.adb_path = self.discover_adb()

    @staticmethod
    def _binary_name() -> str:
        return "adb.exe" if os.name == "nt" else "adb"

    @classmethod
    def discover_adb(cls) -> Path | None:
        """Find an existing ADB binary beside the app or on PATH."""
        binary = cls._binary_name()
        app_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
        working_dir = Path.cwd()

        candidates: list[Path] = []
        env_adb = os.environ.get("ADB")
        if env_adb:
            candidates.append(Path(env_adb).expanduser())

        for base in (app_dir, working_dir, app_dir.parent):
            candidates.extend(
                [
                    base / binary,
                    base / "platform-tools" / binary,
                    base / "platform_tools" / binary,
                    base / "adb" / binary,
                ]
            )

        candidates.append(cls.LEGACY_ADB_PATH)
        path_adb = shutil.which("adb")
        if path_adb:
            candidates.append(Path(path_adb))

        seen: set[str] = set()
        for candidate in candidates:
            try:
                resolved = candidate.expanduser().resolve()
                key = os.path.normcase(str(resolved))
                if key in seen:
                    continue
                seen.add(key)
                if resolved.is_file():
                    return resolved
            except (OSError, RuntimeError):
                continue
        return None

    def set_adb_path(self, path: str | os.PathLike[str]) -> Path:
        candidate = Path(path).expanduser().resolve()
        if not candidate.is_file():
            raise FileNotFoundError(f"ADB executable was not found: {candidate}")
        if candidate.name.lower() not in {"adb", "adb.exe"}:
            raise ValueError("Choose the Android Debug Bridge executable (adb or adb.exe).")
        self.adb_path = candidate
        return candidate

    @staticmethod
    def _normalize_command(command: str | Sequence[str]) -> list[str]:
        if isinstance(command, str):
            # This matches the original app's handling of its plain ADB command
            # strings. Commands that contain paths or spaces should be supplied
            # as a list, as the UI does for file operations.
            return command.split()
        return [str(part) for part in command]

    def run(
        self,
        command: str | Sequence[str],
        *,
        timeout: int = 30,
        root: bool = False,
    ) -> str:
        """Run an ADB command and return stdout, stderr, or a readable error.

        ``root`` is retained as a descriptive flag for compatibility with the
        original interface. Root commands already contain their ``su -c``
        segment, so this method does not wrap them a second time.
        """
        del root  # The command list itself defines whether `su` is used.
        if self.adb_path is None or not self.adb_path.is_file():
            return (
                "Error: ADB executable not found. Install Android Platform-Tools, "
                "put adb.exe beside ADByte Lite, or choose it with the ADB path button."
            )

        args = self._normalize_command(command)
        full_command = [str(self.adb_path), *args]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

        try:
            result = subprocess.run(
                full_command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
                creationflags=creationflags,
            )
            output = (result.stdout or "").strip()
            error = (result.stderr or "").strip()
            if output:
                return output
            if error:
                return error
            if result.returncode != 0:
                return f"Command failed with exit code {result.returncode}."
            return ""
        except subprocess.TimeoutExpired:
            return f"Error: ADB command timed out after {timeout} seconds."
        except FileNotFoundError:
            return f"Error: ADB executable not found at {self.adb_path}."
        except OSError as exc:
            return f"Error: {exc}"

    def device_states(self) -> dict[str, str]:
        """Return {serial: state} from `adb devices`."""
        output = self.run(["devices", "-l"])
        states: dict[str, str] = {}
        for line in output.splitlines():
            line = line.strip()
            if not line or line.lower().startswith("list of devices") or line.lower().startswith("* daemon"):
                continue
            parts = line.split()
            if len(parts) >= 2 and parts[1] in {
                "device", "offline", "unauthorized", "recovery", "bootloader",
                "sideload", "rescue", "no",
            }:
                states[parts[0]] = parts[1]
        return states

    def installed_packages(self) -> tuple[list[str], set[str], str]:
        """Load third-party packages using the original fallback sequence."""
        commands = [
            ["shell", "pm", "list", "packages", "-s", "-3", "-u", "-i"],
            ["shell", "pm", "list", "packages", "-s", "-3"],
            ["shell", "pm", "list", "packages", "-3"],
        ]
        output = ""
        for command in commands:
            output = self.run(command)
            if "package:" in output and not output.startswith("Error:"):
                break
        if not output or output.startswith("Error:"):
            return [], set(), output

        packages = sorted(
            {
                line.split(":", 1)[1].strip()
                for line in output.splitlines()
                if line.startswith("package:") and ":" in line
            },
            key=str.casefold,
        )
        disabled_output = self.run(["shell", "pm", "list", "packages", "-d"])
        disabled = {
            line.split(":", 1)[1].strip()
            for line in disabled_output.splitlines()
            if line.startswith("package:") and ":" in line
        }
        return packages, disabled, output

    def application_label(self, package: str) -> str:
        """Extract an app label from dumpsys using the source's patterns."""
        output = self.run(["shell", "dumpsys", "package", package])
        if not output or output.startswith("Error:"):
            return package

        patterns = [
            r'application: label=([\'"])(.*?)\1',
            r'package:.*?labelRes=.*?label=([\'"])(.*?)\1',
            r'Package \[.*?\] \(.*?\):.*?name=.*? label=([\'"])(.*?)\1',
        ]
        for pattern in patterns:
            match = re.search(pattern, output, re.DOTALL)
            if match:
                return match.group(2).strip() or package
        return package

    @staticmethod
    def safe_extract_zip(zip_path: str | os.PathLike[str], destination: str | os.PathLike[str]) -> None:
        """Extract a ZIP while rejecting paths that escape the destination."""
        import zipfile

        destination_path = Path(destination).resolve()
        with zipfile.ZipFile(zip_path, "r") as archive:
            for member in archive.infolist():
                target = (destination_path / member.filename).resolve()
                try:
                    target.relative_to(destination_path)
                except ValueError as exc:
                    raise ValueError(f"Unsafe archive member path: {member.filename}") from exc
            archive.extractall(destination_path)
