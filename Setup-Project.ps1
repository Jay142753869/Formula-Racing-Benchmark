#Requires -Version 5.1
<#
.SYNOPSIS
    Headless project initialization for Unity URP, Unity HDRP, and Unreal Engine 5.
.DESCRIPTION
    Auto-discovers installed editors via Tools\Build\Find-Toolchains.ps1 and executes:
      - Unity URP  : Unity.exe -batchmode -quit -projectPath Unity-URP -executeMethod <...SetupProject>
      - Unity HDRP : Unity.exe -batchmode -quit -projectPath Unity-HDRP -executeMethod <...SetupProject>
      - UE5        : UnrealEditor-Cmd.exe <*.uproject> -run=pythonscript -script=<setup_ue5_project.py>
    If an engine is not installed on this machine, cleanly records NOT_INSTALLED without aborting remaining engines.
#>

[CmdletBinding()]
param(
    [ValidateSet('All', 'UnityURP', 'UnityHDRP', 'UE5')]
    [string]$Engine = 'All',
    [string]$UnityExe = '',
    [string]$UE5Root = '',
    [switch]$NoGraphics,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = $PSScriptRoot
. (Join-Path $RepoRoot 'Tools\Build\Find-Toolchains.ps1')

$inv = Get-ToolchainInventory -RepoRoot $RepoRoot
$logDir = Join-Path $RepoRoot 'Results\Logs'
if (-not (Test-Path -LiteralPath $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}

$resolvedUnityExe = $UnityExe
if ([string]::IsNullOrWhiteSpace($resolvedUnityExe)) {
    $resolvedUnityExe = $inv.toolchains.unity.preferred_unity6_exe
}

$resolvedUE5Cmd = $null
if (-not [string]::IsNullOrWhiteSpace($UE5Root)) {
    $candCmd = Join-Path $UE5Root 'Engine\Binaries\Win64\UnrealEditor-Cmd.exe'
    if (Test-Path -LiteralPath $candCmd) { $resolvedUE5Cmd = $candCmd }
}
else {
    $resolvedUE5Cmd = $inv.toolchains.ue5.preferred_editor_cmd
}

$targets = @()
if ($Engine -eq 'All') {
    $targets = @('UnityURP', 'UnityHDRP', 'UE5')
}
else {
    $targets = @($Engine)
}

Write-Host '========================================================================' -ForegroundColor Cyan
Write-Host '  Formula-Racing-Benchmark | Headless Project Setup / 自动化工程初始化' -ForegroundColor Cyan
Write-Host '========================================================================' -ForegroundColor Cyan

$results = New-Object System.Collections.ArrayList
$hadFailure = $false

foreach ($target in $targets) {
    if ($target -eq 'UnityURP' -or $target -eq 'UnityHDRP') {
        $engineKey = $(if ($target -eq 'UnityURP') { 'unity_urp' } else { 'unity_hdrp' })
        $projectRel = $(if ($target -eq 'UnityURP') { 'Unity-URP' } else { 'Unity-HDRP' })
        $projectDir = Join-Path $RepoRoot $projectRel
        $fallbackMethod = $(if ($target -eq 'UnityURP') { 'FormulaBenchmark.URP.Editor.ProjectBootstrap.SetupProject' } else { 'FormulaBenchmark.HDRP.Editor.ProjectBootstrap.SetupProject' })
        $execMethod = Resolve-UnityExecuteMethod -ProjectDir $projectDir -MethodName 'SetupProject' -FallbackFullMethod $fallbackMethod
        $logFile = Join-Path $logDir ("setup_{0}.log" -f $engineKey)

        Write-Host ''
        Write-Host ("[{0}] Project: {1} | Method: {2}" -f $target, $projectDir, $execMethod) -ForegroundColor Cyan

        if ([string]::IsNullOrWhiteSpace($resolvedUnityExe) -or -not (Test-Path -LiteralPath $resolvedUnityExe)) {
            Write-Host ("  Status : NOT_INSTALLED (Unity 6 LTS Editor not found. Install Unity 6 via Unity Hub.)") -ForegroundColor Yellow
            [void]$results.Add([PSCustomObject]@{
                engine         = $engineKey
                status         = 'NOT_INSTALLED'
                editor_path    = $null
                execute_method = $execMethod
                elapsed_s      = 0.0
                exit_code      = $null
                log_file       = $logFile
                note           = 'Unity 6 LTS Editor not installed on this machine.'
            })
            continue
        }

        if (-not (Test-Path -LiteralPath (Join-Path $projectDir 'ProjectSettings'))) {
            Write-Host ("  Status : PROJECT_INCOMPLETE (Missing ProjectSettings in {0})" -f $projectDir) -ForegroundColor Yellow
            [void]$results.Add([PSCustomObject]@{
                engine         = $engineKey
                status         = 'PROJECT_INCOMPLETE'
                editor_path    = $resolvedUnityExe
                execute_method = $execMethod
                elapsed_s      = 0.0
                exit_code      = $null
                log_file       = $logFile
                note           = 'Unity project directory does not contain ProjectSettings yet.'
            })
            continue
        }

        $unityArgs = New-Object System.Collections.ArrayList
        [void]$unityArgs.Add('-batchmode')
        if ($NoGraphics) { [void]$unityArgs.Add('-nographics') }
        [void]$unityArgs.Add('-quit')
        [void]$unityArgs.Add('-projectPath')
        [void]$unityArgs.Add($projectDir)
        [void]$unityArgs.Add('-executeMethod')
        [void]$unityArgs.Add($execMethod)
        [void]$unityArgs.Add('-logFile')
        [void]$unityArgs.Add($logFile)
        $argArr = @($unityArgs.ToArray())

        Write-Host ("  Command: `"{0}`" {1}" -f $resolvedUnityExe, ($argArr -join ' '))
        if ($DryRun) {
            [void]$results.Add([PSCustomObject]@{
                engine         = $engineKey
                status         = 'DRY_RUN'
                editor_path    = $resolvedUnityExe
                execute_method = $execMethod
                elapsed_s      = 0.0
                exit_code      = 0
                log_file       = $logFile
                note           = 'DryRun mode: command not executed.'
            })
            continue
        }

        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $proc = Start-Process -FilePath $resolvedUnityExe -ArgumentList $argArr -NoNewWindow -Wait -PassThru
        $sw.Stop()

        $statusStr = $(if ($proc.ExitCode -eq 0) { 'SUCCESS' } else { 'FAILED' })
        if ($proc.ExitCode -ne 0) { $hadFailure = $true }
        $color = $(if ($proc.ExitCode -eq 0) { 'Green' } else { 'Red' })
        Write-Host ("  Status : {0} (ExitCode={1}, Elapsed={2:N1}s, Log={3})" -f $statusStr, $proc.ExitCode, $sw.Elapsed.TotalSeconds, $logFile) -ForegroundColor $color

        [void]$results.Add([PSCustomObject]@{
            engine         = $engineKey
            status         = $statusStr
            editor_path    = $resolvedUnityExe
            execute_method = $execMethod
            elapsed_s      = [math]::Round($sw.Elapsed.TotalSeconds, 2)
            exit_code      = $proc.ExitCode
            log_file       = $logFile
            note           = ''
        })
    }
    elseif ($target -eq 'UE5') {
        $uePaths = Resolve-UE5ProjectPaths -RepoRoot $RepoRoot
        $logFile = Join-Path $logDir 'setup_ue5.log'

        Write-Host ''
        Write-Host ("[UE5] Project: {0}" -f $uePaths.project_dir) -ForegroundColor Cyan

        if ([string]::IsNullOrWhiteSpace($resolvedUE5Cmd) -or -not (Test-Path -LiteralPath $resolvedUE5Cmd)) {
            Write-Host '  Status : NOT_INSTALLED (Unreal Engine 5 Editor not found. Install UE 5.5/5.6/5.7 via Epic Games Launcher.)' -ForegroundColor Yellow
            [void]$results.Add([PSCustomObject]@{
                engine       = 'ue5'
                status       = 'NOT_INSTALLED'
                editor_path  = $null
                uproject     = $uePaths.uproject
                setup_script = $uePaths.setup_script
                elapsed_s    = 0.0
                exit_code    = $null
                log_file     = $logFile
                note         = 'Unreal Engine 5 installation not found on this machine.'
            })
            continue
        }

        if ([string]::IsNullOrWhiteSpace($uePaths.uproject) -or [string]::IsNullOrWhiteSpace($uePaths.setup_script)) {
            Write-Host ("  Status : PROJECT_INCOMPLETE (uproject={0}, setup_script={1})" -f $uePaths.uproject, $uePaths.setup_script) -ForegroundColor Yellow
            [void]$results.Add([PSCustomObject]@{
                engine       = 'ue5'
                status       = 'PROJECT_INCOMPLETE'
                editor_path  = $resolvedUE5Cmd
                uproject     = $uePaths.uproject
                setup_script = $uePaths.setup_script
                elapsed_s    = 0.0
                exit_code    = $null
                log_file     = $logFile
                note         = 'Missing .uproject or setup_ue5_project.py inside Unreal-Engine/.'
            })
            continue
        }

        $ueArgs = @(
            "`"$($uePaths.uproject)`"",
            '-run=pythonscript',
            "-script=`"$($uePaths.setup_script)`"",
            '-AllowCommandletRendering',
            '-unattended',
            '-nop4',
            '-nosplash',
            '-stdout',
            '-FullStdOutLogOutput',
            "-abslog=`"$logFile`""
        )
        Write-Host ("  Command: `"{0}`" {1}" -f $resolvedUE5Cmd, ($ueArgs -join ' '))

        if ($DryRun) {
            [void]$results.Add([PSCustomObject]@{
                engine       = 'ue5'
                status       = 'DRY_RUN'
                editor_path  = $resolvedUE5Cmd
                uproject     = $uePaths.uproject
                setup_script = $uePaths.setup_script
                elapsed_s    = 0.0
                exit_code    = 0
                log_file     = $logFile
                note         = 'DryRun mode: command not executed.'
            })
            continue
        }

        $sw = [System.Diagnostics.Stopwatch]::StartNew()
        $proc = Start-Process -FilePath $resolvedUE5Cmd -ArgumentList $ueArgs -NoNewWindow -Wait -PassThru
        $sw.Stop()

        $statusStr = $(if ($proc.ExitCode -eq 0) { 'SUCCESS' } else { 'FAILED' })
        if ($proc.ExitCode -ne 0) { $hadFailure = $true }
        $color = $(if ($proc.ExitCode -eq 0) { 'Green' } else { 'Red' })
        Write-Host ("  Status : {0} (ExitCode={1}, Elapsed={2:N1}s, Log={3})" -f $statusStr, $proc.ExitCode, $sw.Elapsed.TotalSeconds, $logFile) -ForegroundColor $color

        [void]$results.Add([PSCustomObject]@{
            engine       = 'ue5'
            status       = $statusStr
            editor_path  = $resolvedUE5Cmd
            uproject     = $uePaths.uproject
            setup_script = $uePaths.setup_script
            elapsed_s    = [math]::Round($sw.Elapsed.TotalSeconds, 2)
            exit_code    = $proc.ExitCode
            log_file     = $logFile
            note         = ''
        })
    }
}

$summary = [PSCustomObject]@{
    schema_version = '1.0.0'
    timestamp_utc  = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
    dry_run        = [bool]$DryRun
    results        = @($results.ToArray())
}

if (-not $DryRun) {
    $summaryPath = Join-Path $logDir 'setup_summary.json'
    Write-Utf8NoBomFile -Path $summaryPath -Content ($summary | ConvertTo-Json -Depth 8)
    Write-Host ''
    Write-Host ("Setup summary written to: {0}" -f $summaryPath) -ForegroundColor Green
}

if ($hadFailure) { exit 1 }
exit 0
