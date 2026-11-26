# Changelog

All notable changes to ADByte Lite are documented here.

## [2.0.0] - 2026-11-27

### Added
- Refactored grayscale desktop interface built with CustomTkinter.
- Separated ADB command execution into `adb_service.py`.
- Offline backend tests for command arguments, device-state parsing, and safe archive extraction.
- Automated Windows x64 build and single-ZIP GitHub Release workflow.
- SHA-256 checksums for packaged releases.
- Dependabot configuration for Python dependencies and GitHub Actions.

### Notes
- Android SDK Platform-Tools are not bundled. Install them from the official Android Developers download page and point ADByte Lite to `adb.exe`.
- The performance preview remains simulated, matching the original application's behavior.
