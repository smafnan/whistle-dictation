param([switch]$SkipModel, [switch]$SkipDev)
$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$previousEnvironment = @{}
foreach ($variableName in @('TEMP','TMP','PIP_CACHE_DIR','PYTHONPATH','NEEDLE_TELEMETRY','DO_NOT_TRACK','UV_CACHE_DIR')) {
    $previousEnvironment[$variableName] = [Environment]::GetEnvironmentVariable($variableName, 'Process')
}
Push-Location -LiteralPath $projectRoot
try {
    New-Item -ItemType Directory -Force -Path '.cache','models','data' | Out-Null
    $env:TEMP = Join-Path $projectRoot '.cache'
    $env:TMP = $env:TEMP
    $env:PIP_CACHE_DIR = Join-Path $projectRoot '.cache\pip'
    $env:PYTHONPATH = Join-Path $projectRoot 'src'
    $env:NEEDLE_TELEMETRY = '0'
    $env:DO_NOT_TRACK = '1'
    $pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $pythonPath)) {
        if (Get-Command py -ErrorAction SilentlyContinue) {
            & py -3.12 -m venv .venv
        } else {
            & python -m venv .venv
        }
        if ($LASTEXITCODE -ne 0) { throw 'Creating Python environment failed. Install Python 3.12 (64-bit).' }
    }
    & $pythonPath -c "import sys; assert sys.version_info[:2] == (3,12), 'Use Python 3.12 (64-bit)'; assert sys.maxsize > 2**32, 'Use 64-bit Python'"
    if ($LASTEXITCODE -ne 0) { throw 'This setup requires 64-bit Python 3.12.' }
    $requirements = if ($SkipDev) { 'requirements.lock.txt' } else { 'requirements-dev.lock.txt' }
    & $pythonPath -m pip install --disable-pip-version-check -r $requirements
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
    if (-not $SkipModel) {
        & $pythonPath -m whistle_dictation --download-model
        if ($LASTEXITCODE -ne 0) { throw 'Cactus Whistle runtime download failed. Setup stopped; Run.cmd is not ready.' }
        & $pythonPath -m whistle_dictation --download-turbo
        if ($LASTEXITCODE -ne 0) { throw 'Whisper Turbo download failed. Setup stopped; Run.cmd is not ready.' }
        & $pythonPath -m whistle_dictation --download-parakeet
        if ($LASTEXITCODE -ne 0) { throw 'Parakeet download failed. Setup stopped; Run.cmd is not ready.' }
        & $pythonPath -m whistle_dictation --download-gpu
        if ($LASTEXITCODE -ne 0) { Write-Warning 'A GPU speech model could not be downloaded; the CPU models still work. Download it later in Settings > Models.' }
        & $pythonPath -m whistle_dictation --doctor
        if ($LASTEXITCODE -ne 0) { throw 'Model/runtime checks failed. Setup stopped; see the doctor output above.' }
    }
    Write-Host 'Setup complete. Run Run.cmd, click into any textbox, hold Right Ctrl and speak; double-tap Right Ctrl for hands-free. On its first start the app uses the best model this computer can run; if you used an earlier version, choose the new model under Settings > General > Speech model.'
} finally {
    foreach ($variableName in $previousEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($variableName, $previousEnvironment[$variableName], 'Process')
    }
    Pop-Location
}
