#Requires -Version 5.1
<#
.SYNOPSIS
    Generates all procedural 3D shared assets, textures, sky HDRIs, and circuit data.
.DESCRIPTION
    Invokes python Tools\AssetGenerator\generate_all.py, validates SharedAssets\asset_manifest.json
    and every referenced file on disk, and logs total elapsed time.
#>

[CmdletBinding()]
param(
    [string[]]$ExtraArgs = @(),
    [switch]$SkipManifestFileCheck
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = $PSScriptRoot
$HelperPath = Join-Path $RepoRoot 'Tools\Build\Find-Toolchains.ps1'
. $HelperPath

$GeneratorScript = Join-Path $RepoRoot 'Tools\AssetGenerator\generate_all.py'
$ManifestPath = Join-Path $RepoRoot 'SharedAssets\asset_manifest.json'
$LogPath = Join-Path $RepoRoot 'Results\Logs\generate_assets.log'

$pyCmd = Get-Command 'python' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($null -eq $pyCmd) {
    Write-Error 'Python interpreter not found on PATH. Install Python 3.10+ before running Generate-Assets.ps1.'
    exit 1
}

if (-not (Test-Path -LiteralPath $GeneratorScript)) {
    Write-Error "Asset generator script not found: $GeneratorScript"
    exit 1
}

$logDir = Split-Path -Parent $LogPath
if (-not (Test-Path -LiteralPath $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

Write-Host '========================================================================' -ForegroundColor Cyan
Write-Host '  Formula-Racing-Benchmark | Generate Shared Assets / 生成共享原创资产' -ForegroundColor Cyan
Write-Host '========================================================================' -ForegroundColor Cyan
Write-Host ("Python    : {0}" -f $pyCmd.Source)
Write-Host ("Generator : {0}" -f $GeneratorScript)

$sw = [System.Diagnostics.Stopwatch]::StartNew()
$argList = @($GeneratorScript) + $ExtraArgs
& $pyCmd.Source @argList 2>&1 | Tee-Object -FilePath $LogPath
$exitCode = $LASTEXITCODE
$sw.Stop()

if ($exitCode -ne 0) {
    Write-Error ("Asset generation failed with exit code {0}. See log: {1}" -f $exitCode, $LogPath)
    exit $exitCode
}

Write-Host ''
Write-Host ("Asset generation completed in {0:N2} seconds. Validating manifest..." -f $sw.Elapsed.TotalSeconds) -ForegroundColor Green

if (-not (Test-Path -LiteralPath $ManifestPath)) {
    Write-Error "Expected asset manifest not found: $ManifestPath"
    exit 2
}

try {
    $manifestRaw = Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8
    $manifest = $manifestRaw | ConvertFrom-Json
}
catch {
    Write-Error ("Failed to parse JSON manifest {0}: {1}" -f $ManifestPath, $_.Exception.Message)
    exit 3
}

$checkedCount = 0
$missingPaths = New-Object System.Collections.ArrayList

if (-not $SkipManifestFileCheck) {
    # Recursively inspect manifest strings that look like relative SharedAssets/... paths
    $inspectNode = $null
    $inspectNode = {
        param([object]$Node)
        if ($null -eq $Node) { return }
        if ($Node -is [string]) {
            if ($Node -match '^(SharedAssets[/\\]|Cars[/\\]|Tracks[/\\]|Textures[/\\]|Environment[/\\]|Previews[/\\])' -and $Node -match '\.[A-Za-z0-9]{2,5}$') {
                $rel = $Node -replace '/', '\'
                $candidateA = Join-Path $RepoRoot $rel
                $candidateB = Join-Path (Join-Path $RepoRoot 'SharedAssets') $rel
                $exists = (Test-Path -LiteralPath $candidateA) -or (Test-Path -LiteralPath $candidateB)
                $script:checkedCount++
                if (-not $exists) {
                    [void]$script:missingPaths.Add($Node)
                }
            }
            return
        }
        if ($Node -is [System.Collections.IDictionary]) {
            foreach ($k in $Node.Keys) {
                & $inspectNode $Node[$k]
            }
            return
        }
        if ($Node -is [System.Collections.IEnumerable] -and -not ($Node -is [string])) {
            foreach ($item in $Node) {
                & $inspectNode $item
            }
            return
        }
        if ($Node -is [System.Management.Automation.PSCustomObject]) {
            foreach ($prop in $Node.PSObject.Properties) {
                & $inspectNode $prop.Value
            }
        }
    }

    & $inspectNode $manifest
}

Write-Host ("Manifest validated : {0}" -f $ManifestPath)
Write-Host ("Referenced files   : {0} verified, {1} missing" -f $checkedCount, $missingPaths.Count)
Write-Host ("Elapsed time       : {0:N2} s" -f $sw.Elapsed.TotalSeconds)

if ($missingPaths.Count -gt 0) {
    Write-Warning 'Missing files referenced in asset_manifest.json:'
    foreach ($mp in $missingPaths) {
        Write-Warning ("  - {0}" -f $mp)
    }
    exit 4
}

Write-Host 'Asset pipeline verification PASSED.' -ForegroundColor Green
exit 0
