# Publish a Fenix update: every installed copy picks it up automatically (checks on start and hourly).
#   .\release.ps1 "What changed"
# Builds the Python backend and the installer, bumps the version, creates a GitHub Release with the
# installer + latest.yml (what the app's updater reads), then commits and pushes the code.
param([string]$Notes = "Fenix update")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Assert-Ok($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)" } }

Write-Host "Bundling the Python backend..." -ForegroundColor Cyan
& .\.venv\Scripts\pyinstaller.exe fenix-backend.spec --noconfirm --log-level ERROR; Assert-Ok "PyInstaller"

Push-Location desktop
try {
    npm version patch --no-git-tag-version | Out-Null; Assert-Ok "Version bump"
    $version = (node -p "require('./package.json').version").Trim()
    Write-Host "Building Fenix $version installer..." -ForegroundColor Cyan
    npx electron-builder --win nsis --publish never; Assert-Ok "electron-builder"
    $files = "dist\Fenix-Setup-$version.exe", "dist\Fenix-Setup-$version.exe.blockmap", "dist\latest.yml"
    foreach ($f in $files) { if (-not (Test-Path $f)) { throw "Missing build output: $f" } }

    Write-Host "Publishing GitHub release v$version..." -ForegroundColor Cyan
    gh release create "v$version" @files --title "Fenix $version" --notes $Notes; Assert-Ok "gh release create"
} finally { Pop-Location }

git add -A; Assert-Ok "git add"
git commit -q -m "Fenix $version`n`n$Notes`n`nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"; Assert-Ok "git commit"
git push -q; Assert-Ok "git push"
Write-Host "Released Fenix $version. Installed copies will update within the hour (or via tray > Check for updates)." -ForegroundColor Green
