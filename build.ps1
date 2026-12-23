param(
    [switch]$Clean,
    [switch]$Zip,
    [string]$Suffix = ""
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $root
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw "Сначала создайте окружение и установите зависимости из requirements.txt и requirements-build.txt (см. README)."
}
$buildDir = Join-Path $root ("build" + $Suffix)
$distRoot = Join-Path $root ("dist" + $Suffix)
$appDir = Join-Path $distRoot "JkBmsMonitor"
if ($Clean) {
    foreach ($p in @($buildDir, $distRoot)) {
        if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Recurse -Force }
    }
}
$version = (& $python -c "import sys; sys.path.insert(0,'src'); import jkbms_monitor; print(jkbms_monitor.__version__)").Trim()
if ($LASTEXITCODE -ne 0) { throw "Не удалось определить версию" }

$mainArgs = @("-m", "PyInstaller", "--noconfirm", "--clean", "--workpath", $buildDir, "--distpath", $distRoot, "JkBmsMonitor.spec")
& $python @mainArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller (основное приложение) завершился с ошибкой $LASTEXITCODE" }

# Standalone transactional updater, copied to %TEMP% by the app before installing.
$updDist = Join-Path $buildDir "updater-dist"
$updWork = Join-Path $buildDir "updater-work"
$updSpec = Join-Path $updWork "spec"
New-Item -ItemType Directory -Force -Path $updDist, $updSpec | Out-Null
$pyiArgs = @("-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed", "--name", "JkBmsUpdater",
    "--icon", (Join-Path $root "assets\app.ico"), "--distpath", $updDist, "--workpath", (Join-Path $updWork "work"),
    "--specpath", $updSpec, (Join-Path $root "updater.py"))
& $python @pyiArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller (JkBmsUpdater) завершился с ошибкой $LASTEXITCODE" }
Copy-Item -LiteralPath (Join-Path $updDist "JkBmsUpdater.exe") -Destination (Join-Path $appDir "JkBmsUpdater.exe") -Force

if ($Zip) {
    $release = Join-Path $root "release"
    New-Item -ItemType Directory -Force -Path $release | Out-Null
    $stage = Join-Path $release "JkBmsMonitor-$version-windows-x64"
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $stage | Out-Null
    Copy-Item -LiteralPath $appDir -Destination (Join-Path $stage "JkBmsMonitor") -Recurse
    foreach ($fileName in @("README.md", "CHANGELOG.md", "LICENSE", "THIRD_PARTY_NOTICES.md")) {
        $fp = Join-Path $root $fileName
        if (Test-Path -LiteralPath $fp) { Copy-Item -LiteralPath $fp -Destination $stage }
    }
    foreach ($dirName in @("licenses", "docs", "screenshots")) {
        $dirPath = Join-Path $root $dirName
        if (Test-Path -LiteralPath $dirPath) { Copy-Item -LiteralPath $dirPath -Destination $stage -Recurse }
    }
    $zipPath = Join-Path $release "JkBmsMonitor-$version-windows-x64.zip"
    if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
    Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $zipPath -CompressionLevel Optimal
    Write-Host "ZIP: $zipPath"

    # OTA archive: contents of the one-folder app at the archive root (no docs).
    $updateZip = Join-Path $release "JkBmsMonitor-$version-update.zip"
    if (Test-Path -LiteralPath $updateZip) { Remove-Item -LiteralPath $updateZip -Force }
    Compress-Archive -Path (Join-Path $appDir "*") -DestinationPath $updateZip -CompressionLevel Optimal
    Write-Host "OTA ZIP: $updateZip"

    # latest.json for https://github.com/.../releases/latest/download/latest.json
    $notesPath = Join-Path $root "docs\RELEASE_NOTES_$version.md"
    $notes = if (Test-Path -LiteralPath $notesPath) { Get-Content -LiteralPath $notesPath -Raw -Encoding UTF8 } else { "JK BMS Monitor $version" }
    $sha = (Get-FileHash -LiteralPath $updateZip -Algorithm SHA256).Hash.ToLowerInvariant()
    $size = (Get-Item -LiteralPath $updateZip).Length
    $manifest = [ordered]@{
        schema = 1
        version = $version
        tag = "v$version"
        published_at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
        asset_name = "JkBmsMonitor-$version-update.zip"
        sha256 = $sha
        size = $size
        notes = $notes.Trim()
        release_url = "https://github.com/singularitypage/jkbms-monitor/releases/tag/v$version"
    } | ConvertTo-Json -Depth 5
    $manifestPath = Join-Path $release "latest.json"
    [IO.File]::WriteAllText($manifestPath, $manifest, [Text.UTF8Encoding]::new($false))
    $nl = [string][char]10
    $sums = @(
        "$((Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash.ToLowerInvariant())  $(Split-Path -Leaf $zipPath)",
        "$sha  $(Split-Path -Leaf $updateZip)"
    ) -join $nl
    [IO.File]::WriteAllText((Join-Path $release "SHA256SUMS.txt"), $sums + $nl, [Text.UTF8Encoding]::new($false))
    Write-Host "MANIFEST: $manifestPath"
    Write-Host "OTA SHA-256: $sha"
}
Write-Host "EXE: $(Join-Path $appDir 'JkBmsMonitor.exe')"
