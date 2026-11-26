"""Small offline tests for ADBService; no Android device is required."""

import os
import tempfile
import unittest
import zipfile
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adb_service import ADBService


class ADBServiceTests(unittest.TestCase):
    def test_command_normalization_preserves_list_arguments(self):
        value = ADBService._normalize_command(["install", "C:/My Files/app.apk"])
        self.assertEqual(value, ["install", "C:/My Files/app.apk"])

    def test_safe_extract_zip_extracts_normal_members(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            archive_path = base / "package.xapk"
            destination = base / "out"
            destination.mkdir()
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("base.apk", b"apk-data")
            ADBService.safe_extract_zip(archive_path, destination)
            self.assertEqual((destination / "base.apk").read_bytes(), b"apk-data")

    def test_safe_extract_zip_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            archive_path = base / "unsafe.xapk"
            destination = base / "out"
            destination.mkdir()
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("../outside.txt", b"not allowed")
            with self.assertRaises(ValueError):
                ADBService.safe_extract_zip(archive_path, destination)
            self.assertFalse((base / "outside.txt").exists())

    @unittest.skipIf(os.name == "nt", "This fixture uses a POSIX shebang executable.")
    def test_device_parser_uses_explicit_adb_states(self):
        with tempfile.TemporaryDirectory() as temp:
            fake_adb = Path(temp) / "adb"
            fake_adb.write_text(
                "#!/usr/bin/env python3\n"
                "print('List of devices attached')\n"
                "print('SERIAL001 device product:test model:pixel')\n"
                "print('SERIAL002 unauthorized usb:1-1')\n",
                encoding="utf-8",
            )
            fake_adb.chmod(0o755)
            service = ADBService(fake_adb)
            self.assertEqual(
                service.device_states(),
                {"SERIAL001": "device", "SERIAL002": "unauthorized"},
            )


if __name__ == "__main__":
    unittest.main()
