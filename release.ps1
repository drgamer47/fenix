# Publish a Fenix update: every installed copy picks it up automatically (checks on start and hourly).
#   .\release.ps1              build and publish (notes come from FEATURES.md "### Unreleased")
#   .\release.ps1 -CheckOnly   show the version and notes that would be published; changes nothing
# Builds the Python backend and the installer, bumps the version, stamps FEATURES.md with it, creates a GitHub
# Release with the installer + latest.yml (what the app's updater reads), then commits and pushes the code.
param([switch]$CheckOnly)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Assert-Ok($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)" } }

# --- release notes from FEATURES.md ---
$featuresPath = Join-Path $PSScriptRoot "FEATURES.md"
$features = [IO.File]::ReadAllText($featuresPath)
$m = [regex]::Match($features, "(?ms)^### Unreleased[ \t]*\r?\n(.*?)(?=^### |\z)")
if (-not $m.Success) { throw "FEATURES.md has no '### Unreleased' section." }
$notes = $m.Groups[1].Value.Trim()
if (-not $notes) { throw "Nothing under '### Unreleased' in FEATURES.md. Add what changed there first." }

$current = (Get-Content desktop\package.json -Raw | ConvertFrom-Json).version
$parts = $current.Split("."); $next = "$($parts[0]).$($parts[1]).$([int]$parts[2] + 1)"
if ($CheckOnly) {
    Write-Host "Would release v$next (current v$current) with these notes:" -ForegroundColor Cyan
    Write-Host $notes
    return
}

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
} finally { Pop-Location }

# Stamp FEATURES.md: the Unreleased notes become this version's entry, with a fresh empty Unreleased above.
$stamped = "### Unreleased`n`n### v$version ($(Get-Date -Format yyyy-MM-dd))`n$notes`n`n"
$features = $features.Substring(0, $m.Index) + $stamped + $features.Substring($m.Index + $m.Length)
[IO.File]::WriteAllText($featuresPath, $features, (New-Object Text.UTF8Encoding $false))
$notesFile = Join-Path $env:TEMP "fenix-release-notes.md"
[IO.File]::WriteAllText($notesFile, $notes, (New-Object Text.UTF8Encoding $false))

Write-Host "Publishing GitHub release v$version..." -ForegroundColor Cyan
Push-Location desktop
try {
    gh release create "v$version" @files --title "Fenix $version" --notes-file $notesFile; Assert-Ok "gh release create"
} finally { Pop-Location }

git add -A; Assert-Ok "git add"
# Message via a file: Windows PowerShell mangles double quotes in native-command arguments.
$msgFile = Join-Path $env:TEMP "fenix-commit-message.txt"
[IO.File]::WriteAllText($msgFile, "Fenix $version`n`n$notes`n`nCo-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`n", (New-Object Text.UTF8Encoding $false))
git commit -q -F $msgFile; Assert-Ok "git commit"
git push -q; Assert-Ok "git push"
Write-Host "Released Fenix $version. Installed copies will update within the hour (or via tray > Check for updates)." -ForegroundColor Green
