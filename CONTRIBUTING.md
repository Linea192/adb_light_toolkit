# Contributing

Thanks for helping improve ADByte Lite.

## Before opening a pull request

1. Use Python 3.10 or newer (the Windows release workflow currently builds with Python 3.12).
2. Install runtime and build dependencies:

   ```bash
   python -m pip install -r requirements.txt -r requirements-build.txt
   ```

3. Run the offline test suite:

   ```bash
   python -m unittest discover -s tests -v
   ```

4. Check Python syntax:

   ```bash
   python -m compileall -q main.py adb_service.py scripts tests
   ```

Keep ADB process logic in `adb_service.py` where practical, and avoid introducing interface colors outside the swatches documented in `README.md`.
