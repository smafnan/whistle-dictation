param(
    [string]$Version = '',
    [string]$Compiler = '',
    [switch]$NoRunningCheck,
    [switch]$KeepPayload
)
# Builds releases\Whistle-v<version>-windows-x64-setup.exe from the release ZIP of the same
# version, so the Setup program installs exactly the files of the portable release.
# Run scripts\PackageRelease.ps1 first. Needs Inno Setup 6 (ISCC.exe); see installer\Whistle.iss.
#
# -NoRunningCheck builds a twin that does not ask to quit a running Whistle. It exists to try
#  the installer on a PC where another copy is in use; its name says so. Never hand it out.
# -KeepPayload leaves the unpacked ZIP under .cache\installer, to compare an installation with.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$workPath = $null
Push-Location -LiteralPath $projectRoot
try {
    if (-not $Version) {
        $Version = & '.\.venv\Scripts\python.exe' -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
        if ($LASTEXITCODE -ne 0) { throw 'Could not read project version.' }
    }
    if ($Version -notmatch '^\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?$') {
        throw 'Release version must be a semantic version, such as 0.1.0.'
    }
    if (-not $Compiler) {
        $candidates = @()
        foreach ($base in @($env:LOCALAPPDATA, ${env:ProgramFiles(x86)}, $env:ProgramFiles)) {
            if ($base) { $candidates += (Join-Path $base 'Programs\Inno Setup 6\ISCC.exe'), (Join-Path $base 'Inno Setup 6\ISCC.exe') }
        }
        $Compiler = $candidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
        if (-not $Compiler) {
            $onPath = Get-Command 'ISCC.exe' -ErrorAction SilentlyContinue
            if ($onPath) { $Compiler = $onPath.Source }
        }
    }
    if (-not $Compiler -or -not (Test-Path -LiteralPath $Compiler -PathType Leaf)) {
        throw 'Inno Setup 6 is required: ISCC.exe was not found. Install it, or pass -Compiler <path to ISCC.exe>.'
    }

    $releasePath = Join-Path $projectRoot 'releases'
    $zipName = "Whistle-v$Version-windows-x64.zip"
    $zipPath = Join-Path $releasePath $zipName
    if (-not (Test-Path -LiteralPath $zipPath -PathType Leaf)) {
        throw "releases\$zipName is missing. Run scripts\PackageRelease.ps1 first."
    }
    $expected = $null
    $sumsPath = Join-Path $releasePath 'SHA256SUMS.txt'
    if (Test-Path -LiteralPath $sumsPath -PathType Leaf) {
        foreach ($line in (Get-Content -LiteralPath $sumsPath)) {
            if ($line -match '^([0-9A-Fa-f]{64})\s+\*?(.+)$' -and $Matches[2].Trim() -eq $zipName) { $expected = $Matches[1].ToLowerInvariant() }
        }
    }
    $zipHash = (Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($expected -and $zipHash -ne $expected) { throw "$zipName does not match its line in releases\SHA256SUMS.txt." }
    if ($expected) { Write-Host "$zipName matches SHA256SUMS.txt" }
    else { Write-Warning "releases\SHA256SUMS.txt has no line for $zipName; its checksum was not checked." }

    $workRoot = Join-Path $projectRoot '.cache\installer'
    $workPath = Join-Path $workRoot "Whistle-v$Version"
    $workPrefix = [System.IO.Path]::GetFullPath($workRoot).TrimEnd('\') + '\'
    if (-not [System.IO.Path]::GetFullPath($workPath).StartsWith($workPrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw 'The work folder escaped .cache\installer.'
    }
    if (Test-Path -LiteralPath $workPath) { Remove-Item -LiteralPath $workPath -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $workPath | Out-Null
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($zipPath, $workPath)
    $payload = Join-Path $workPath 'Whistle'
    if (-not (Test-Path -LiteralPath (Join-Path $payload 'Whistle.exe') -PathType Leaf)) {
        throw "$zipName does not hold Whistle\Whistle.exe."
    }
    if (Test-Path -LiteralPath (Join-Path $payload 'data')) {
        throw "$zipName holds a data folder. Settings must never be part of an installer."
    }

    # Setup's two pictures, drawn from the app's own mark.
    $artPath = Join-Path $workPath 'art'
    $previousPythonPath = $env:PYTHONPATH
    $env:PYTHONPATH = Join-Path $projectRoot 'src'
    try {
        & '.\.venv\Scripts\python.exe' 'scripts\make_installer_art.py' $artPath | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Could not draw the pictures of the Setup program.' }
    } finally {
        $env:PYTHONPATH = $previousPythonPath
    }

    $outputName = "Whistle-v$Version-windows-x64-setup"
    if ($NoRunningCheck) { $outputName += '-norunningcheck' }
    $setupPath = Join-Path $releasePath ($outputName + '.exe')
    $arguments = @('/Qp', "/DAppVersion=$Version", "/DFileVersion=$(($Version -replace '-.*$', '') + '.0')",
                   "/DPayloadDir=$payload", "/DArtDir=$artPath", "/DOutputDir=$releasePath", "/DOutputName=$outputName")
    if ($NoRunningCheck) { $arguments += '/DNoRunningCheck' }
    $arguments += (Join-Path $projectRoot 'installer\Whistle.iss')
    & $Compiler @arguments
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup stopped with exit code $LASTEXITCODE." }
    if (-not (Test-Path -LiteralPath $setupPath -PathType Leaf)) { throw "Inno Setup did not write $setupPath." }

    $hash = (Get-FileHash -LiteralPath $setupPath -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $outputName.exe" | Set-Content -LiteralPath ($setupPath + '.sha256') -Encoding ascii
    $setupBytes = (Get-Item -LiteralPath $setupPath).Length
    Write-Host ("Built $setupPath ({0:N2} GB)" -f ($setupBytes / 1GB))
    if ($setupBytes -ge 2GB) { Write-Warning 'The Setup program is 2 GiB or larger: the release host does not accept a file of that size.' }
    Write-Host "SHA256 $hash"
} finally {
    if ($workPath -and -not $KeepPayload -and (Test-Path -LiteralPath $workPath)) {
        Remove-Item -LiteralPath $workPath -Recurse -Force
    }
    Pop-Location
}
