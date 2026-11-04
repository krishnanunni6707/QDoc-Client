# Build and packaging

## Prerequisites

- Python 3.11 or newer
- Inno Setup 6 for installer builds
- Optional Windows SDK `signtool.exe` for signing

## Commands

Run these from the project root:

```powershell
.\build.ps1
.\build.ps1 -Debug
.\build.ps1 -Installer
```

The script creates `.venv` when needed, installs the pinned runtime dependencies and PyInstaller, and builds `dist\qdoc_client.exe`. Installer output goes to `installer_out\QDoc-Setup-<version>.exe`.

The build warns when `vendor\SumatraPDF.exe` is absent, so the resulting executable will not contain that printing resource. Optional signing uses `QDOC_SIGN_CERT_PATH` and `QDOC_SIGN_CERT_PASSWORD`.

## Clean-VM test checklist

1. Install the generated setup.
2. Place a valid license for the machine in `%APPDATA%\QDoc\license.key`.
3. Link the web application origin.
4. Select a printer and print a test document.
5. Uninstall and confirm the optional `%APPDATA%\QDoc` cleanup prompt.
6. Reinstall and repeat the license, link, and print checks.
