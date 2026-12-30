#Requires -Version 5.1
<#
.SYNOPSIS
    Runs statistical benchmark analysis and screenshot comparison composition.
.DESCRIPTION
    Invokes:
      1. python Tools\Analysis\analyze_benchmarks.py
      2. python Tools\Capture\compose_comparisons.py
    Produces Results\CSV\benchmark_master_table.csv, Results\CSV\ablation_deltas.csv,
    charts for completed runs, side-by-side comparison PNGs, and Results\BENCHMARK_SUMMARY_AUTO.md
    with every unexecuted cell clearly marked NOT_TESTED.
#>

[CmdletBinding()]
param(
    [switch]$SkipComparisons,
    [switch]$SkipCharts,
    [string]$BatchId = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = $PSScriptRoot
$pyCmd = Get-Command 'python' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($null -eq $pyCmd) {
    Write-Error 'Python interpreter not found on PATH.'
    exit 1
}

$analyzeScript = Join-Path $RepoRoot 'Tools\Analysis\analyze_benchmarks.py'
$composeScript = Join-Path $RepoRoot 'Tools\Capture\compose_comparisons.py'

if (-not (Test-Path -LiteralPath $analyzeScript)) {
    Write-Error "Missing analysis script: $analyzeScript"
    exit 1
}
if (-not $SkipComparisons -and (-not (Test-Path -LiteralPath $composeScript))) {
    Write-Error "Missing comparison composer script: $composeScript"
    exit 1
}

Write-Host '========================================================================' -ForegroundColor Cyan
Write-Host '  Formula-Racing-Benchmark | Generate Analysis & Report / 汇总分析与出图' -ForegroundColor Cyan
Write-Host '========================================================================' -ForegroundColor Cyan

$analyzeArgs = @($analyzeScript, '--repo-root', $RepoRoot)
$composeArgs = @($composeScript, '--repo-root', $RepoRoot)
if ($BatchId) {
    $analyzeArgs += @('--batch-id', $BatchId)
    $composeArgs += @('--batch-id', $BatchId)
}
if ($SkipCharts) {
    $analyzeArgs += '--no-charts'
}

Write-Host '[1/2] Running statistical benchmark analyzer...' -ForegroundColor Cyan
& $pyCmd.Source @analyzeArgs
if ($LASTEXITCODE -ne 0) {
    Write-Error ("analyze_benchmarks.py failed with exit code {0}" -f $LASTEXITCODE)
    exit $LASTEXITCODE
}

if (-not $SkipComparisons) {
    Write-Host ''
    Write-Host '[2/2] Running side-by-side screenshot comparison composer...' -ForegroundColor Cyan
    & $pyCmd.Source @composeArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Error ("compose_comparisons.py failed with exit code {0}" -f $LASTEXITCODE)
        exit $LASTEXITCODE
    }
}

Write-Host ''
Write-Host 'Report & artifact generation finished successfully.' -ForegroundColor Green
Write-Host ("  Master CSV : {0}" -f (Join-Path $RepoRoot 'Results\CSV\benchmark_master_table.csv'))
Write-Host ("  Summary MD : {0}" -f (Join-Path $RepoRoot 'Results\BENCHMARK_SUMMARY_AUTO.md'))
exit 0
