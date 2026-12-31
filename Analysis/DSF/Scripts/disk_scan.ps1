#requires -Version 5.1
<#
Project Slipstream - disk_scan.ps1
Read-only disk footprint scan launcher.

Delegates the heavy tree walk to Scripts\disk_scan_core.py (Python stdlib, fast os.scandir),
because per-file WMI/P-Invoke enumeration in Windows PowerShell 5.1 was ~10x slower.
The core script:
  - counts logical bytes and allocated bytes (cluster-rounded / GetCompressedFileSizeW)
  - de-duplicates hard links by (st_dev, st_ino) across all scanned items
  - skips junctions/symlinks (reparse points) instead of double-counting
  - never deletes, moves, compresses or modifies anything

Outputs (default):
  Results\Disk_Usage.csv
  Results\Disk_Scan_Raw.json
#>
[CmdletBinding()]
param(
    [string]$OutDir = "",
    [switch]$SkipCaches,
    [string]$PythonExe = ""
)
$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $ScriptDir
$core = Join-Path $ScriptDir "disk_scan_core.py"
if (-not (Test-Path -LiteralPath $core)) { throw "Missing core script: $core" }
if ([string]::IsNullOrWhiteSpace($OutDir)) { $OutDir = Join-Path $Root "Results" }

if ([string]::IsNullOrWhiteSpace($PythonExe)) {
    $candidates = @("python", "python3", "py")
    foreach ($c in $candidates) {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source) { $PythonExe = $cmd.Source; break }
    }
}
if ([string]::IsNullOrWhiteSpace($PythonExe)) { throw "Python interpreter not found. Pass -PythonExe." }

$argsList = @("-B", $core, "--out", $OutDir)
if ($SkipCaches) { $argsList += "--skip-caches" }
& $PythonExe @argsList
if ($LASTEXITCODE -ne 0) { throw ("disk_scan_core.py failed with exit code " + $LASTEXITCODE) }
