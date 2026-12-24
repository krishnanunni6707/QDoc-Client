param(
    [switch]$Debug,
    [switch]$Installer
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$venvPath = Join-Path $PSScriptRoot ".venv"
$venvPython = Join-Path $venvPath "Scripts\python.exe"
$venvActivate = Join-Path $venvPath "Scripts\Activate.ps1"

if (-not (Test-Path $venvPython)) {
    & python -m venv $venvPath
}
. $venvActivate
& $venvPython -m pip install -r requirements.txt pyinstaller

$versionText = Get-Content -Raw -Path (Join-Path $PSScriptRoot "version.py")
if ($versionText -notmatch 'VERSION\s*=\s*"([^"]+)"') {
    throw "VERSION was not found in version.py."
}
$version = $Matches[1]

Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $PSScriptRoot "build")
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $PSScriptRoot "dist")
Get-ChildItem -Path $PSScriptRoot -Filter "*.spec" -File | Remove-Item -Force

$versionInfoPath = Join-Path $PSScriptRoot "build\version_info.txt"
New-Item -ItemType Directory -Force -Path (Split-Path $versionInfoPath) | Out-Null
@"
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=($($version.Replace(".", ",")), 0),
    prodvers=($($version.Replace(".", ",")), 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          '040904B0',
          [
            StringStruct('CompanyName', 'Krishnanunni H Pillai'),
            StringStruct('ProductName', 'QDoc Local Printer Engine'),
            StringStruct('FileDescription', 'QDoc Local Printer Engine — Created by Krishnanunni H Pillai'),
            StringStruct('FileVersion', '$version'),
            StringStruct('ProductVersion', '$version'),
            StringStruct('LegalCopyright', 'Copyright (c) 2026 Krishnanunni H Pillai')
          ]
        )
      ]
    ),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@ | Set-Content -Path $versionInfoPath -Encoding ASCII

$pyinstallerArgs = @(
    "--onefile",
    "--name", "qdoc_client",
    "--icon", "QDoc-logo-.ico",
    "--add-data", "logo.png;.",
    "--hidden-import", "pystray._win32",
    "--hidden-import", "win32timezone",
    "--version-file", $versionInfoPath
)
if ($Debug) {
    $pyinstallerArgs += "--console"
} else {
    $pyinstallerArgs += "--noconsole"
}

$sumatraPath = Join-Path $PSScriptRoot "vendor\SumatraPDF.exe"
if (Test-Path $sumatraPath) {
    $pyinstallerArgs += @("--add-data", "vendor\SumatraPDF.exe;vendor")
} elseif ($Debug) {
    Write-Warning "vendor\SumatraPDF.exe is missing; the debug executable will not include SumatraPDF."
} else {
    throw "vendor\SumatraPDF.exe is required for release builds."
}

& $venvPython -m PyInstaller @pyinstallerArgs "qdoc_client.py"

$clientPath = Join-Path $PSScriptRoot "dist\qdoc_client.exe"
if (-not (Test-Path $clientPath)) {
    throw "PyInstaller did not produce '$clientPath'."
}
$fileVersion = (Get-Item $clientPath).VersionInfo.FileVersion
if ($fileVersion -notlike "$version*") {
    throw "Executable version '$fileVersion' does not match VERSION '$version'."
}

$versionOutput = & $clientPath --version 2>$null
if ($LASTEXITCODE -ne 0 -or $versionOutput -notmatch [regex]::Escape($version)) {
    throw "Post-build version smoke test failed."
}

function Sign-Artifact([string]$path) {
    $signtool = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if (-not $signtool) {
        throw "QDOC_SIGN_CERT_PATH and QDOC_SIGN_CERT_PASSWORD are set, but signtool.exe was not found."
    }
    & $signtool.Source sign /fd SHA256 /f $env:QDOC_SIGN_CERT_PATH /p $env:QDOC_SIGN_CERT_PASSWORD /tr "http://timestamp.digicert.com" /td SHA256 $path
}

$certificateConfigured = $env:QDOC_SIGN_CERT_PATH -and $env:QDOC_SIGN_CERT_PASSWORD
if ($certificateConfigured) {
    Sign-Artifact (Join-Path $PSScriptRoot "dist\qdoc_client.exe")
} else {
    Write-Output "Skipping signing for qdoc_client.exe and the installer (certificate environment variables are unset)."
}

if ($Installer) {
    $isccCandidates = @(
        $env:ISCC_PATH
        "C:\Program Files\Inno Setup 6\ISCC.exe"
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    )
    $iscc = $isccCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if ($iscc) {
        Write-Output "Using Inno Setup compiler: $iscc"
        & $iscc "/DAppVersion=$version" (Join-Path $PSScriptRoot "installer.iss")
        $setupPath = Join-Path $PSScriptRoot "installer_out\QDoc-Setup-$version.exe"
        if ($certificateConfigured) {
            if (Test-Path $setupPath) {
                Sign-Artifact $setupPath
            } else {
                throw "Inno Setup did not produce '$setupPath'."
            }
        }
    } else {
        Write-Warning "Inno Setup 6 was not found at '$iscc'; skipping installer build."
    }
}

$artifacts = @()
if (Test-Path $clientPath) { $artifacts += $clientPath }
$setupPath = Join-Path $PSScriptRoot "installer_out\QDoc-Setup-$version.exe"
if (Test-Path $setupPath) { $artifacts += $setupPath }

Write-Output "Output artifacts:"
foreach ($artifact in $artifacts) {
    $hash = (Get-FileHash -Algorithm SHA256 -Path $artifact).Hash
    Write-Output "$artifact"
    Write-Output "SHA256: $hash"
}
