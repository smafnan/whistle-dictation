param([switch]$Hidden)
$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$turboModelPath = Join-Path $projectRoot 'models\whisper-large-v3-turbo\model.bin'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Run Setup.ps1 first and wait for it to finish successfully.'
}
if (-not (Test-Path -LiteralPath $turboModelPath)) {
    throw 'Whisper Turbo is not installed. Run Setup.ps1 and wait for the model download and doctor checks to pass.'
}
$pythonPath = Join-Path $projectRoot '.venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Run Setup.ps1 first.'
}
$env:PYTHONPATH = Join-Path $projectRoot 'src'
$launchArgs = @('-m', 'whistle_dictation')
if ($Hidden) { $launchArgs += '--hidden' }
& $pythonPath @launchArgs
if ($LASTEXITCODE -ne 0) { throw 'Whistle Dictation exited with an error. Check data\app.log.' }
