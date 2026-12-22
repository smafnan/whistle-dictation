param([string]$Version = '')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $projectRoot
try {
    if (-not $Version) {
        $Version = & '.\.venv\Scripts\python.exe' -c "import tomllib; print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])"
        if ($LASTEXITCODE -ne 0) { throw 'Could not read project version.' }
    }
    if ($Version -notmatch '^\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?$') {
        throw 'Release version must be a semantic version, such as 0.1.0.'
    }
    $sourcePath = Join-Path $projectRoot 'dist\WhistleDictation'
    if (-not (Test-Path -LiteralPath (Join-Path $sourcePath 'WhistleDictation.exe'))) {
        throw 'Run scripts\Build.ps1 before packaging a release.'
    }
    $manifest = Get-Content -LiteralPath (Join-Path $sourcePath 'models\manifest.json') -Raw | ConvertFrom-Json
    if ($manifest.architecture -ne 'win_amd64') {
        throw 'This release script currently packages the Windows AMD64 build only.'
    }
    foreach ($requiredFile in @('LICENSE','README.md','settings.example.json','models\libneedle.dll','models\whistle.cact','models\cohere-transcribe-2.0-nano\cohere-transcribe-2.0-nano-Q8_0.gguf','models\parakeet-tdt-0.6b-v3\encoder-model.int8.onnx','licenses\Cactus-Apache-2.0.txt','licenses\Python-LICENSE.txt','licenses\Whisper-Turbo-MIT.txt','licenses\Parakeet-CC-BY-4.0-NOTICE.txt','licenses\Cohere-Transcribe-Apache-2.0.txt','licenses\Cohere-Transcribe-NOTICE.txt','_internal\certifi\cacert.pem','_internal\transcribe_cpp_native-0.6.0.dist-info\entry_points.txt','_internal\transcribe_cpp_native\_native\transcribe.dll','_internal\transcribe_cpp_native\_native\ggml-vulkan.dll','licenses\transcribe-cpp-native\transcribe_cpp_native-0.6.0.dist-info\licenses\LICENSE')) {
        if (-not (Test-Path -LiteralPath (Join-Path $sourcePath $requiredFile) -PathType Leaf)) {
            throw "Incomplete distribution: $requiredFile"
        }
    }
    $releasePath = Join-Path $projectRoot 'releases'
    New-Item -ItemType Directory -Force -Path $releasePath | Out-Null
    $archivePath = Join-Path $releasePath "WhistleDictation-v$Version-windows-x64.zip"
    $partialPath = $archivePath + '.partial'
    $releasePrefix = [System.IO.Path]::GetFullPath($releasePath).TrimEnd('\') + '\'
    foreach ($targetPath in @($archivePath, $partialPath)) {
        if (-not [System.IO.Path]::GetFullPath($targetPath).StartsWith(
            $releasePrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
            throw 'Release output escaped the intended release directory.'
        }
    }
    # Only the models every build ships are packaged. Models added for this computer
    # (Build.ps1 -LocalModels) or downloaded later from Settings > Models stay out of the release.
    $bundledModels = @('libneedle.dll','whistle.cact','manifest.json','cohere-transcribe-2.0-nano','parakeet-tdt-0.6b-v3')
    $skippedModels = [ordered]@{}
    # Key and certificate files are left out so that no secret can slip into a release. The one
    # exception is the public list of certificate authorities: without it no model can be downloaded.
    $caBundle = '_internal/certifi/cacert.pem'
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $fileStream = [System.IO.File]::Open($partialPath, [System.IO.FileMode]::Create)
    $archive = New-Object System.IO.Compression.ZipArchive($fileStream, [System.IO.Compression.ZipArchiveMode]::Create)
    try {
        $sourcePrefix = $sourcePath.TrimEnd('\') + '\'
        foreach ($file in (Get-ChildItem -LiteralPath $sourcePath -Recurse -File -Force)) {
            if (-not $file.FullName.StartsWith($sourcePrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
                throw 'A package input escaped the distribution directory.'
            }
            $relativePath = $file.FullName.Substring($sourcePrefix.Length).Replace('\', '/')
            if ($relativePath.Split('/') -contains '.cache' -or
                $relativePath.StartsWith('data/', [System.StringComparison]::OrdinalIgnoreCase) -or
                ($file.Extension -in @('.log','.wav','.pem','.key','.pfx','.p12') -and $relativePath -ne $caBundle) -or
                $file.Name -like '.env*') { continue }
            $parts = $relativePath.Split('/')
            if ($parts[0] -eq 'models' -and $parts[1] -notin $bundledModels) {
                $skippedModels[$parts[1]] = $true
                continue
            }
            $entryName = 'WhistleDictation/' + $relativePath
            [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
                $archive, $file.FullName, $entryName, [System.IO.Compression.CompressionLevel]::Optimal
            ) | Out-Null
        }
    } finally {
        $archive.Dispose()
        $fileStream.Dispose()
    }
    Move-Item -LiteralPath $partialPath -Destination $archivePath -Force
    foreach ($name in $skippedModels.Keys) { Write-Host "Left out models\$name (not part of the build)" }
    $hash = (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $([System.IO.Path]::GetFileName($archivePath))" |
        Set-Content -LiteralPath (Join-Path $releasePath 'SHA256SUMS.txt') -Encoding ascii
    $archiveBytes = (Get-Item -LiteralPath $archivePath).Length
    Write-Host ("Packaged $archivePath ({0:N2} GB)" -f ($archiveBytes / 1GB))
    if ($archiveBytes -ge 2GB) { Write-Warning 'The ZIP is 2 GiB or larger: GitHub does not accept a release file of that size.' }
    Write-Host "SHA256 $hash"
} finally {
    Pop-Location
}
