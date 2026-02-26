param(
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"
$AppName = "DesktopTimeTracker"

python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt

$pyInstallerArgs = @(
    "--noconfirm",
    "--clean",
    "--windowed",
    "--name", $AppName,
    "main.py"
)

if ($OneFile) {
    $pyInstallerArgs += "--onefile"
}

python -m PyInstaller @pyInstallerArgs

if ($OneFile) {
    $exePath = "dist\\$AppName.exe"
} else {
    $exePath = "dist\\$AppName\\$AppName.exe"
}

Write-Host ""
Write-Host "Build complete."
Write-Host "Executable: $exePath"
