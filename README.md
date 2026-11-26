# ADByte Lite

A lightweight Windows desktop utility for Android Debug Bridge (ADB), with a focused grayscale interface based only on the supplied Light / Dark palette.

## Download the portable app

The GitHub Actions release workflow creates one ZIP per version. Each ZIP contains:

- `ADByteLite.exe` — standalone Windows x64 application
- Complete Python source (`main.py`, `adb_service.py`)
- Offline tests
- Build and launch scripts
- README, changelog, version information, and GitHub workflow files
- A separate `.sha256` checksum asset is published alongside the ZIP

Extract the ZIP and run `ADByteLite.exe`. No Python installation is required to run the bundled executable. Android SDK Platform-Tools (including `adb.exe`) must be installed separately. The app can discover ADB on `PATH` or let you select the executable from its sidebar.

> **ADB distribution note:** Google’s Android SDK licence restricts redistribution of the SDK. ADByte Lite therefore does not bundle `adb.exe` or the Android Platform-Tools package. Download Platform-Tools from the [official Android Developers page](https://developer.android.com/tools/releases/platform-tools).

## Why CustomTkinter?

The original program is a Tkinter desktop app. **CustomTkinter** keeps the application lightweight and Python-native while providing modern rounded controls, scrollable panels, and consistent styling. The installed-app list remains a standard `ttk.Treeview`, which is a better fit for sortable, multi-column data than a collection of custom labels.

The UI uses only the grayscale hex colors shown in the supplied Light / Dark reference swatches. It has a two-mode appearance switch and introduces no extra accent colors.

## Features

- ADB connection status and root availability check
- Installed third-party app list, app-name lookup, filtering, and refresh
- APK install, XAPK extraction and `install-multiple`, uninstall, disable, enable, and `pm clear`
- Pull files from the device and push local files to the device
- Reboot, bootloader, recovery, screenshot, `getprop`, and device-list commands
- Animation scale, refresh-rate presets, and GPU renderer toggle
- Performance monitor and graph (the original source simulates these values; they are clearly marked as simulated)
- SetEdit permission, zRAM, swappiness, kernel tweaks, CPU governor, and thermal profile controls
- Saved APK / XAPK installation shortcuts
- Existing shortcuts are loaded from the original `~/.adb_manager_pro/shortcuts.json` location

## Requirements for running from source

- Windows 10 / 11 (the UI is cross-platform, but the included launcher and release build target Windows)
- Python 3.10 or newer
- Android SDK Platform-Tools (`adb.exe`)

## Run from source

```powershell
py -3 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python main.py
```

Or double-click `run_adbyte_lite.bat`.

## Run tests

The backend tests do not need a phone or ADB installation:

```powershell
python -m unittest discover -s tests -v
python -m compileall -q main.py adb_service.py scripts tests
```

## Build locally on Windows

```powershell
.\build_windows.bat
```

The standalone executable is created at `dist\ADByteLite.exe`. To create the same single-ZIP portable package used by GitHub Actions, run:

```powershell
python scripts/package_release.py
```

The result is written to `release/` with a SHA-256 checksum.

## Publish this repository on GitHub

1. Create an empty GitHub repository (for example, `ADByte-Lite`). Do not pre-create a README or licence if you are uploading this folder as-is.
2. Open a terminal in this project folder and run:

   ```bash
   git init
   git add .
   git commit -m "Initial ADByte Lite repository"
   git branch -M main
   git remote add origin https://github.com/YOUR-USERNAME/ADByte-Lite.git
   git push -u origin main
   ```

3. GitHub Actions will run tests and build a Windows x64 ZIP on pushes to `main` and pull requests. The ZIP is available under the workflow run's **Artifacts** section.
4. To publish a public versioned release, update `VERSION` (for example, `2.0.1`), commit and push the change, then create and push a matching version tag:

   ```bash
   git add VERSION
   git commit -m "Prepare v2.0.1 release"
   git push
   git tag -a v2.0.1 -m "ADByte Lite v2.0.1"
   git push origin v2.0.1
   ```

5. The `Build and release ADByte Lite` workflow runs on that tag, tests the project, builds `ADByteLite.exe`, creates one ZIP with the executable and full source tree, computes its SHA-256 checksum, and publishes or updates the GitHub Release. No personal access token or extra GitHub secret is required; the workflow uses the repository's `GITHUB_TOKEN`.

### Automatic dependency updates

Dependabot checks the Python dependency declarations and GitHub Actions used by the workflow every week. It opens pull requests for updates so they can be reviewed and merged. A merged update to `main` automatically triggers a fresh test and build.

### What “automatic updates” means

The repository automatically rebuilds artifacts when code is pushed and publishes updated release assets when a new version tag is pushed. It does **not** silently update an already-installed copy of the app on a user's PC. Users install a newer release ZIP to update their local copy.

## Important behavior notes

- `Clear app data` uses the original `adb shell pm clear <package>` command. Android's `pm clear` removes app data as well as cache, so the UI asks for confirmation and names the operation accurately.
- Uninstall asks for confirmation before running the original `adb uninstall --user 0 <package>` command.
- Root commands require a rooted device and may not be supported by every kernel.
- Performance values are simulated by the original program. They are not read from the connected Android device.
- Existing settings are saved under `%USERPROFILE%\.adbyte_lite\config.json`. Existing shortcuts continue to load from `%USERPROFILE%\.adb_manager_pro\shortcuts.json`.

## Versioning

The `VERSION` file is the source of the app's displayed version. Use tags in the form `vMAJOR.MINOR.PATCH`, such as `v2.0.1`. The release workflow copies the tag version into the packaged build so the executable and source ZIP show the version being released.

## Licence

No software licence has been selected for this repository. Before making the repository public, add a licence that you have the right to grant. Without a licence, standard copyright restrictions apply to reuse and redistribution.
