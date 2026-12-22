param([switch]$LocalModels)
# Builds the portable app in dist\WhistleDictation.
#   -LocalModels  also puts every other speech model from this project's models\ folder into
#                 the build, for use on this computer. Release ZIPs leave those out.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot

function Add-ModelFile([string]$Source, [string]$Target) {
    # A hard link where the disk allows it (same drive: instant, no extra space), else a copy.
    if ((Test-Path -LiteralPath $Target -PathType Leaf) -and
        ((Get-Item -LiteralPath $Target).Length -eq (Get-Item -LiteralPath $Source).Length)) { return }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Target) | Out-Null
    Remove-Item -LiteralPath $Target -Force -ErrorAction SilentlyContinue
    try {
        New-Item -ItemType HardLink -Path $Target -Target $Source -ErrorAction Stop | Out-Null
    } catch {
        Copy-Item -LiteralPath $Source -Destination $Target -Force
    }
}

function Add-ModelFolder([string]$Source, [string]$Target) {
    $prefix = $Source.TrimEnd('\') + '\'
    foreach ($file in (Get-ChildItem -LiteralPath $Source -Recurse -File -Force)) {
        if ($file.Name -like '*.partial' -or $file.FullName.Contains('\.cache\')) { continue }
        Add-ModelFile $file.FullName (Join-Path $Target $file.FullName.Substring($prefix.Length))
    }
}

Push-Location -LiteralPath $projectRoot
try {
    $env:PYTHONPATH = Join-Path $projectRoot 'src'
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $projectRoot '.cache\pyinstaller'
    $output = Join-Path $projectRoot 'dist\WhistleDictation'
    $kept = Join-Path $projectRoot 'dist\WhistleDictation.kept'
    $running = Get-Process -Name WhistleDictation -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path.StartsWith($output, [System.StringComparison]::OrdinalIgnoreCase) }
    if ($running) { throw 'Whistle Dictation is running from dist\WhistleDictation. Quit it from the tray menu, then build again.' }
    if (Test-Path -LiteralPath $kept) {
        throw 'dist\WhistleDictation.kept is left over from an interrupted build. Move its data and models folders back into dist\WhistleDictation, delete the empty folder, then build again.'
    }
    # PyInstaller empties the output folder. Settings, history and downloaded models of a build
    # that is in use are moved aside first and put back afterwards.
    try {
        foreach ($name in @('data', 'models')) {
            $inUse = Join-Path $output $name
            if (Test-Path -LiteralPath $inUse) {
                New-Item -ItemType Directory -Force -Path $kept | Out-Null
                Move-Item -LiteralPath $inUse -Destination (Join-Path $kept $name)
            }
        }
        # PyInstaller reports its progress on the error stream. Through cmd it arrives as plain
        # output, so the build also works when the caller redirects every stream to a log file.
        & cmd /c '.venv\Scripts\python.exe -m PyInstaller --noconfirm WhistleDictation.spec 2>&1'
        if ($LASTEXITCODE -ne 0) { throw 'Executable build failed.' }
    } finally {
        if (Test-Path -LiteralPath $kept) {
            New-Item -ItemType Directory -Force -Path $output | Out-Null
            foreach ($name in @('data', 'models')) {
                $saved = Join-Path $kept $name
                if (Test-Path -LiteralPath $saved) { Move-Item -LiteralPath $saved -Destination (Join-Path $output $name) }
            }
            Remove-Item -LiteralPath $kept
        }
    }
    $models = Join-Path $projectRoot 'models'
    $destination = Join-Path $output 'models'
    New-Item -ItemType Directory -Force -Path $destination | Out-Null
    foreach ($name in @('libneedle.dll','whistle.cact','manifest.json')) {
        if (-not (Test-Path -LiteralPath (Join-Path $models $name))) {
            throw "models\$name is missing. Run Setup.ps1 to download the pinned runtime."
        }
        Copy-Item -LiteralPath (Join-Path $models $name) -Destination $destination -Force
    }
    # Shipped in every build: the fast GPU model and the fast CPU model. Together with the app
    # they stay under the 2 GiB limit of a GitHub release file; the larger models are downloads.
    $bundled = [ordered]@{
        'cohere-transcribe-2.0-nano' = @('cohere-transcribe-2.0-nano-Q8_0.gguf', 'cohere_nano')
        'parakeet-tdt-0.6b-v3'       = @('encoder-model.int8.onnx', 'parakeet')
    }
    foreach ($folder in $bundled.Keys) {
        if (-not (Test-Path -LiteralPath (Join-Path $models "$folder\$($bundled[$folder][0])"))) {
            throw "models\$folder is missing. Download it with: .\.venv\Scripts\python.exe -m whistle_dictation --download $($bundled[$folder][1])"
        }
        Add-ModelFolder (Join-Path $models $folder) (Join-Path $destination $folder)
    }
    if ($LocalModels) {
        foreach ($folder in (Get-ChildItem -LiteralPath $models -Directory)) {
            if ($bundled.Contains($folder.Name)) { continue }
            Add-ModelFolder $folder.FullName (Join-Path $destination $folder.Name)
            Write-Host "Added models\$($folder.Name) for this computer (left out of release ZIPs)"
        }
    }
    Copy-Item -LiteralPath (Join-Path $projectRoot 'docs\PORTABLE.md') -Destination (Join-Path $output 'README.md') -Force
    Copy-Item -LiteralPath (Join-Path $projectRoot 'docs') -Destination $output -Recurse -Force
    Copy-Item -LiteralPath (Join-Path $projectRoot 'THIRD_PARTY.md') -Destination (Join-Path $output 'THIRD_PARTY.md') -Force
    Copy-Item -LiteralPath (Join-Path $projectRoot 'LICENSE') -Destination (Join-Path $output 'LICENSE') -Force
    Copy-Item -LiteralPath (Join-Path $projectRoot 'settings.example.json') -Destination (Join-Path $output 'settings.example.json') -Force
    & '.\.venv\Scripts\python.exe' scripts\collect_licenses.py
    if ($LASTEXITCODE -ne 0) { throw 'Dependency license collection failed.' }
    Write-Host 'Built dist\WhistleDictation\WhistleDictation.exe. Keep the entire folder together.'
} finally {
    Pop-Location
}
