#Requires -Version 5.1
<#
.SYNOPSIS
    Headless Release build orchestrator for Unity URP, Unity HDRP, and Unreal Engine 5.
.DESCRIPTION
    Executes unattended standalone Windows x64 Release builds:
      - Unity URP / HDRP : Unity.exe -batchmode -quit -executeMethod <...BuildWindowsRelease>
      - Unreal Engine 5  : RunUAT.bat BuildCookRun -clientconfig=Shipping (or Development)
    Measures Build Time (s), Build Output Size (MB), and Project Disk Usage (MB),
    writes Results\Logs\build_summary.json, and cleanly marks uninstalled engines as
    NOT_BUILT (ENGINE_NOT_INSTALLED) without crashing remaining engines.
#>

[CmdletBinding()]
param(
    [ValidateSet('All', 'UnityURP', 'UnityHDRP', 'UE5')]
    [string]$Engine = 'All',
    [ValidateSet('Shipping', 'Development')]
    [string]$UE5Config = 'Shipping',
    [string]$UnityExe = '',
    [string]$UE5Root = '',
    [switch]$Clean,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = $PSScriptRoot
. (Join-Path $RepoRoot 'Tools\Build\Find-Toolchains.ps1')

$inv = Get-ToolchainInventory -RepoRoot $RepoRoot
$logDir = Join-Path $RepoRoot 'Results\Logs'
$buildsRoot = Join-Path $RepoRoot 'Builds'
if (-not (Test-Path -LiteralPath $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
if (-not (Test-Path -LiteralPath $buildsRoot)) { New-Item -ItemType Directory -Path $buildsRoot -Force | Out-Null }

$resolvedUnityExe = $UnityExe
if ([string]::IsNullOrWhiteSpace($resolvedUnityExe)) {
    $resolvedUnityExe = $inv.toolchains.unity.preferred_unity6_exe
}

$resolvedRunUat = $null
if (-not [string]::IsNullOrWhiteSpace($UE5Root)) {
    $candUat = Join-Path $UE5Root 'Engine\Build\BatchFiles\RunUAT.bat'
    if (Test-Path -LiteralPath $candUat) { $resolvedRunUat = $candUat }
}
else {
    $resolvedRunUat = $inv.toolchains.ue5.preferred_run_uat
}

$targets = @()
if ($Engine -eq 'All') {
    $targets = @('UnityURP', 'UnityHDRP', 'UE5')
}
else {
    $targets = @($Engine)
}

Write-Host '========================================================================' -ForegroundColor Cyan
Write-Host '  Formula-Racing-Benchmark | Headless Release Build / 独立发布版构建' -ForegroundColor Cyan
Write-Host '========================================================================' -ForegroundColor Cyan

$buildRecords = New-Object System.Collections.ArrayList
$hadFailure = $false

foreach ($target in $targets) {
    if ($target -eq 'UnityURP' -or $target -eq 'UnityHDRP') {
        $engineKey = $(if ($target -eq 'UnityURP') { 'unity_urp' } else { 'unity_hdrp' })
        $projectRel = $(if ($target -eq 'UnityURP') { 'Unity-URP' } else { 'Unity-HDRP' })
        $projectDir = Join-Path $RepoRoot $projectRel
        $outDir = Join-Path $buildsRoot $projectRel
        $fallbackMethod = $(if ($target -eq 'UnityURP') { 'FormulaBenchmark.URP.Editor.ProjectBootstrap.BuildWindowsRelease' } else { 'FormulaBenchmark.HDRP.Editor.ProjectBootstrap.BuildWindowsRelease' })
        $buildMethod = Resolve-UnityExecuteMethod -ProjectDir $projectDir -MethodName 'BuildWindowsRelease' -FallbackFullMethod $fallbackMethod
        $logFile = Join-Path $logDir ("build_{0}.log" -f $engineKey)
        $projDiskMB = Get-DirectorySizeMB -Path $projectDir

        Write-Host ''
        Write-Host ("[{0}] Output: {1} | Method: {2}" -f $target, $outDir, $buildMethod) -ForegroundColor Cyan

        if ([string]::IsNullOrWhiteSpace($resolvedUnityExe) -or -not (Test-Path -LiteralPath $resolvedUnityExe)) {
            Write-Host '  Status : NOT_BUILT (ENGINE_NOT_INSTALLED)' -ForegroundColor Yellow
            [void]$buildRecords.Add([PSCustomObject]@{
                engine          = $engineKey
                status          = 'NOT_BUILT (ENGINE_NOT_INSTALLED)'
                config          = 'Release'
                build_time_s    = $null
                build_size_mb   = $null
                project_disk_mb = $projDiskMB
                exe_path        = $null
                log_file        = $logFile
                note            = 'Unity 6 LTS Editor not installed.'
            })
            continue
        }

        if ($Clean -and (Test-Path -LiteralPath $outDir) -and (-not $DryRun)) {
            Remove-Item -LiteralPath $outDir -Recurse -Force -ErrorAction SilentlyContinue
        }

        $unityArgs = @(
            '-batchmode',
            '-quit',
            '-projectPath', $projectDir,
            '-executeMethod', $buildMethod,
            '-buildOutputDir', $outDir,
            '-logFile', $logFile
        )
        Write-Host ("  Command: `"{0}`" {1}" -f $resolvedUnityExe, ($unityArgs -join ' '))

        if ($DryRun) {
            [void]$buildRecords.Add([PSCustomObject]@{
                engine          = $engineKey
                status          = 'DRY_RUN'
                config          = 'Release'
                build_time_s    = $null
                build_size_mb   = $null
                project_disk_mb = $projDiskMB
                exe_path        = $null
                log_file        = $logFile
                note            = 'DryRun mode: build not executed.'
            })
            continue
        }

        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $proc = Start-Process -FilePath $resolvedUnityExe -ArgumentList $unityArgs -NoNewWindow -Wait -PassThru
        $sw.Stop()

        $builtExe = Resolve-PackagedExecutable -RepoRoot $RepoRoot -EngineKey $engineKey
        $buildSizeMB = Get-DirectorySizeMB -Path $outDir
        $projDiskMB = Get-DirectorySizeMB -Path $projectDir

        if ($proc.ExitCode -eq 0 -and $null -ne $builtExe) {
            $statusStr = 'BUILT'
            Write-Host ("  Status : BUILT | Time: {0:N1}s | BuildSize: {1:N1} MB | ProjectDisk: {2:N1} MB" -f $sw.Elapsed.TotalSeconds, $buildSizeMB, $projDiskMB) -ForegroundColor Green
        }
        else {
            $statusStr = 'BUILD_FAILED'
            $hadFailure = $true
            Write-Host ("  Status : BUILD_FAILED (ExitCode={0}, Log={1})" -f $proc.ExitCode, $logFile) -ForegroundColor Red
        }

        [void]$buildRecords.Add([PSCustomObject]@{
            engine          = $engineKey
            status          = $statusStr
            config          = 'Release'
            build_time_s    = [math]::Round($sw.Elapsed.TotalSeconds, 2)
            build_size_mb   = $buildSizeMB
            project_disk_mb = $projDiskMB
            exe_path        = $builtExe
            exit_code       = $proc.ExitCode
            log_file        = $logFile
            note            = ''
        })
    }
    elseif ($target -eq 'UE5') {
        $uePaths = Resolve-UE5ProjectPaths -RepoRoot $RepoRoot
        $outDir = Join-Path $buildsRoot 'UE5'
        $logFile = Join-Path $logDir 'build_ue5.log'
        $projDiskMB = Get-DirectorySizeMB -Path $uePaths.project_dir

        Write-Host ''
        Write-Host ("[UE5] Output: {0} (Config: {1})" -f $outDir, $UE5Config) -ForegroundColor Cyan

        if ([string]::IsNullOrWhiteSpace($resolvedRunUat) -or -not (Test-Path -LiteralPath $resolvedRunUat)) {
            Write-Host '  Status : NOT_BUILT (ENGINE_NOT_INSTALLED)' -ForegroundColor Yellow
            [void]$buildRecords.Add([PSCustomObject]@{
                engine          = 'ue5'
                status          = 'NOT_BUILT (ENGINE_NOT_INSTALLED)'
                config          = $UE5Config
                build_time_s    = $null
                build_size_mb   = $null
                project_disk_mb = $projDiskMB
                exe_path        = $null
                log_file        = $logFile
                note            = 'Unreal Engine 5 installation not found.'
            })
            continue
        }

        if (-not $inv.toolchains.vs2022_msvc.msvc_cl_found) {
            Write-Host '  Status : NOT_BUILT (MSVC_NOT_INSTALLED)' -ForegroundColor Yellow
            [void]$buildRecords.Add([PSCustomObject]@{
                engine          = 'ue5'
                status          = 'NOT_BUILT (MSVC_NOT_INSTALLED)'
                config          = $UE5Config
                build_time_s    = $null
                build_size_mb   = $null
                project_disk_mb = $projDiskMB
                exe_path        = $null
                log_file        = $logFile
                note            = 'Visual Studio 2022 MSVC C++ compiler (cl.exe) required to build UE5 C++ target.'
            })
            continue
        }

        if ([string]::IsNullOrWhiteSpace($uePaths.uproject)) {
            Write-Host '  Status : NOT_BUILT (UPROJECT_MISSING)' -ForegroundColor Yellow
            [void]$buildRecords.Add([PSCustomObject]@{
                engine          = 'ue5'
                status          = 'NOT_BUILT (UPROJECT_MISSING)'
                config          = $UE5Config
                build_time_s    = $null
                build_size_mb   = $null
                project_disk_mb = $projDiskMB
                exe_path        = $null
                log_file        = $logFile
                note            = 'No .uproject file found in Unreal-Engine/.'
            })
            continue
        }

        if ($Clean -and (Test-Path -LiteralPath $outDir) -and (-not $DryRun)) {
            Remove-Item -LiteralPath $outDir -Recurse -Force -ErrorAction SilentlyContinue
        }

        $uatArgs = @(
            'BuildCookRun',
            "-project=`"$($uePaths.uproject)`"",
            '-noP4',
            '-platform=Win64',
            "-clientconfig=$UE5Config",
            '-cook',
            '-allmaps',
            '-build',
            '-stage',
            '-pak',
            '-archive',
            "-archivedirectory=`"$outDir`"",
            '-utf8output',
            '-unattended'
        )
        Write-Host ("  Command: `"{0}`" {1}" -f $resolvedRunUat, ($uatArgs -join ' '))

        if ($DryRun) {
            [void]$buildRecords.Add([PSCustomObject]@{
                engine          = 'ue5'
                status          = 'DRY_RUN'
                config          = $UE5Config
                build_time_s    = $null
                build_size_mb   = $null
                project_disk_mb = $projDiskMB
                exe_path        = $null
                log_file        = $logFile
                note            = 'DryRun mode: build not executed.'
            })
            continue
        }

        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $cmdLine = "`"`"$resolvedRunUat`" $($uatArgs -join ' ')`""
        & cmd.exe /c $cmdLine 2>&1 | Tee-Object -FilePath $logFile
        $exitCode = $LASTEXITCODE
        $sw.Stop()

        $builtExe = Resolve-PackagedExecutable -RepoRoot $RepoRoot -EngineKey 'ue5'
        $buildSizeMB = Get-DirectorySizeMB -Path $outDir
        $projDiskMB = Get-DirectorySizeMB -Path $uePaths.project_dir

        if ($exitCode -eq 0 -and $null -ne $builtExe) {
            $statusStr = 'BUILT'
            Write-Host ("  Status : BUILT | Time: {0:N1}s | BuildSize: {1:N1} MB | ProjectDisk: {2:N1} MB" -f $sw.Elapsed.TotalSeconds, $buildSizeMB, $projDiskMB) -ForegroundColor Green
        }
        else {
            $statusStr = 'BUILD_FAILED'
            $hadFailure = $true
            Write-Host ("  Status : BUILD_FAILED (ExitCode={0}, Log={1})" -f $exitCode, $logFile) -ForegroundColor Red
        }

        [void]$buildRecords.Add([PSCustomObject]@{
            engine          = 'ue5'
            status          = $statusStr
            config          = $UE5Config
            build_time_s    = [math]::Round($sw.Elapsed.TotalSeconds, 2)
            build_size_mb   = $buildSizeMB
            project_disk_mb = $projDiskMB
            exe_path        = $builtExe
            exit_code       = $exitCode
            log_file        = $logFile
            note            = ''
        })
    }
}

$summary = [PSCustomObject]@{
    schema_version = '1.0.0'
    timestamp_utc  = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    dry_run        = [bool]$DryRun
    builds         = @($buildRecords.ToArray())
}

if (-not $DryRun) {
    $summaryPath = Join-Path $logDir 'build_summary.json'
    Write-Utf8NoBomFile -Path $summaryPath -Content ($summary | ConvertTo-Json -Depth 8)
    Write-Host ''
    Write-Host ("Build summary written to: {0}" -f $summaryPath) -ForegroundColor Green
}

if ($hadFailure) { exit 1 }
exit 0
