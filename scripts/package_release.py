#!/usr/bin/env python3
"""Create a single Windows release ZIP containing the app and source tree."""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VERSION_FILE = ROOT / "VERSION"
EXE_PATH = ROOT / "dist" / "ADByteLite.exe"
EXCLUDED_DIRS = {
    ".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", "build", "dist", "release", "htmlcov",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".pyd", ".spec", ".zip", ".sha256"}


def read_version() -> str:
    try:
        version = DEFAULT_VERSION_FILE.read_text(encoding="utf-8-sig").strip()
    except OSError as exc:
        raise SystemExit(f"Could not read VERSION: {exc}") from exc
    if not version or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", version):
        raise SystemExit(f"Invalid version string in VERSION: {version!r}")
    return version


def should_skip(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    if any(part in EXCLUDED_DIRS for part in relative.parts):
        return True
    if path.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    if path.name in {".DS_Store", "Thumbs.db"}:
        return True
    return False


def package(version: str) -> Path:
    if not EXE_PATH.is_file():
        raise SystemExit(
            f"Windows executable not found: {EXE_PATH}\n"
            "Build it first with PyInstaller (see build_windows.bat)."
        )

    release_dir = ROOT / "release"
    release_dir.mkdir(parents=True, exist_ok=True)
    folder_name = f"ADByteLite-{version}-Windows-x64"
    staging = release_dir / folder_name
    archive_path = release_dir / f"{folder_name}.zip"
    checksum_path = release_dir / f"{folder_name}.zip.sha256"

    if staging.exists():
        shutil.rmtree(staging)
    if archive_path.exists():
        archive_path.unlink()
    if checksum_path.exists():
        checksum_path.unlink()
    staging.mkdir(parents=True)

    # Copy every tracked-style project file, keeping the GitHub project layout.
    for source in ROOT.iterdir():
        if source.name in EXCLUDED_DIRS or source.name in {"dist", "release"}:
            continue
        if source.is_file():
            if should_skip(source):
                continue
            shutil.copy2(source, staging / source.name)
        elif source.is_dir():
            if should_skip(source):
                continue
            destination = staging / source.name
            shutil.copytree(
                source,
                destination,
                ignore=shutil.ignore_patterns(
                    "__pycache__", "*.pyc", ".DS_Store", "Thumbs.db", ".venv", "venv"
                ),
            )

    shutil.copy2(EXE_PATH, staging / "ADByteLite.exe")

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for file_path in sorted(staging.rglob("*")):
            if file_path.is_file():
                archive.write(file_path, file_path.relative_to(release_dir))

    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    checksum_path.write_text(f"{digest}  {archive_path.name}\n", encoding="ascii")

    print(f"Created: {archive_path}")
    print(f"SHA-256: {digest}")
    return archive_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=None, help="Override VERSION for this package")
    args = parser.parse_args()
    version = args.version or read_version()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", version):
        parser.error("version must contain only letters, numbers, dot, underscore, plus, or hyphen")
    package(version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
