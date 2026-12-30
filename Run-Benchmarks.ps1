#Requires -Version 5.1
<#
.SYNOPSIS
    Strictly serial benchmark orchestrator with synchronized PresentMon + nvidia-smi/psutil capture.
.DESCRIPTION
    Reads Configs\benchmark_matrix.json and Configs\ablation_matrix.json as single source of truth.
    Enforces a Windows Mutex + process check so no two benchmark runs can ever overlap.
    Performs pre-flight checks (Power Plan, Idle VRAM > 2.5 GB, PresentMon, packaged .exe).
    If an engine executable is missing, logs a clean NOT_TESTED ledger record and NEVER fabricates metrics.
#>

[CmdletBinding()]
param(
    [ValidateSet('All', 'UnityURP', 'UnityHDRP', 'UE5')]
    [string]$Engine = 'All',
    [ValidateSet('Core', 'Ablation', 'Screenshots', 'Full')]
    [string]$Suite = 'Full',
    [int]$WarmupSeconds = -1,
    [int]$DurationSeconds = -1,
    [int]$RepeatsOverride = -1,
    [int]$CooldownSeconds = 5,
    [string]$FilterId = '',
    [switch]$DryRun,
    [switch]$SkipColdStart
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = $PSScriptRoot
. (Join-Path $RepoRoot 'Tools\Build\Find-Toolchains.ps1')

function Resolve-ScenarioName {
    param([int]$Cars, [string]$ExplicitScenario = '')
    if (-not [string]::IsNullOrWhiteSpace($ExplicitScenario)) { return $ExplicitScenario }
    switch ($Cars) {
        1  { return 'single_tt' }
        5  { return 'pack_5' }
        10 { return 'pack_10' }
        22 { return 'grid_22' }
        default { return 'pack_10' }
    }
}

function Build-EngineCliArgs {
    param(
        [string]$EngineKey,
        [string]$Scenario,
        [string]$Weather,
        [int]$Cars,
        [string]$Camera,
        [string]$Quality,
        [string]$Ablation,
        [int]$Width,
        [int]$Height,
        [int]$Warmup,
        [int]$Duration,
        [int]$Seed,
        [int]$CpuSimLoad,
        [int]$CaptureShots,
        [string]$OutputDir
    )
    $argsList = New-Object System.Collections.ArrayList

    # Engine-native resolution / fullscreen / startup CVar flags
    if ($EngineKey -eq 'ue5') {
        [void]$argsList.Add("-ResX=$Width")
        [void]$argsList.Add("-ResY=$Height")
        [void]$argsList.Add('-Fullscreen')
        [void]$argsList.Add('-nosound')
        # In UE 5.5-5.7 r.Lumen.HardwareRayTracing is ECVF_ReadOnly at runtime; pass via startup -dpcvars
        if (($Quality -ieq 'ultra') -or ($Ablation -ieq 'hwrt_on')) {
            [void]$argsList.Add('-dpcvars="r.Lumen.HardwareRayTracing=1"')
        }
        else {
            [void]$argsList.Add('-dpcvars="r.Lumen.HardwareRayTracing=0"')
        }
    }
    else {
        [void]$argsList.Add('-screen-width')
        [void]$argsList.Add([string]$Width)
        [void]$argsList.Add('-screen-height')
        [void]$argsList.Add([string]$Height)
        [void]$argsList.Add('-screen-fullscreen')
        [void]$argsList.Add('1')
    }

    # Unified CLI contract from Configs/benchmark_matrix.json
    $pairs = @(
        @('--scenario', $Scenario),
        @('--weather', $Weather),
        @('--cars', [string]$Cars),
        @('--camera', $Camera),
        @('--quality', $Quality),
        @('--ablation', $Ablation),
        @('--width', [string]$Width),
        @('--height', [string]$Height),
        @('--warmup', [string]$Warmup),
        @('--duration', [string]$Duration),
        @('--seed', [string]$Seed),
        @('--cpu-sim-load', [string]$CpuSimLoad),
        @('--capture-shots', [string]$CaptureShots),
        @('--output-dir', $OutputDir)
    )
    foreach ($p in $pairs) {
        [void]$argsList.Add($p[0])
        [void]$argsList.Add($p[1])
    }
    return @($argsList.ToArray())
}

function Format-CommandPreview {
    param([string]$Exe, [string[]]$ArgArray)
    $escaped = foreach ($a in $ArgArray) {
        if ($a -match '\s') { "`"$a`"" } else { $a }
    }
    return "`"$Exe`" " + ($escaped -join ' ')
}

# Load locked JSON contracts
$benchCfgPath = Join-Path $RepoRoot 'Configs\benchmark_matrix.json'
$ablationCfgPath = Join-Path $RepoRoot 'Configs\ablation_matrix.json'
if (-not (Test-Path -LiteralPath $benchCfgPath) -or -not (Test-Path -LiteralPath $ablationCfgPath)) {
    Write-Error 'Missing locked contract files in Configs\ (benchmark_matrix.json / ablation_matrix.json).'
    exit 1
}

$benchCfg = Get-Content -LiteralPath $benchCfgPath -Raw -Encoding UTF8 | ConvertFrom-Json
$ablationCfg = Get-Content -LiteralPath $ablationCfgPath -Raw -Encoding UTF8 | ConvertFrom-Json

$effectiveWarmup = $(if ($WarmupSeconds -ge 0) { $WarmupSeconds } else { [int]$benchCfg.rules.warmup_seconds })
$effectiveDuration = $(if ($DurationSeconds -gt 0) { $DurationSeconds } else { [int]$benchCfg.rules.capture_seconds })
$fixedSeed = [int]$benchCfg.rules.fixed_seed

# Enforce STRICT SERIAL EXECUTION via named Windows Mutex
$mutexName = 'Local\FormulaRacingBenchmark_SerialLock'
$createdNew = $false
$mutex = New-Object System.Threading.Mutex($false, $mutexName, [ref]$createdNew)
$hasLock = $false
try {
    $hasLock = $mutex.WaitOne(0)
}
catch [System.Threading.AbandonedMutexException] {
    $hasLock = $true
}

if (-not $hasLock) {
    Write-Error 'SERIAL EXECUTION LOCK HELD: Another Formula-Racing-Benchmark run is already in progress. Parallel execution is strictly forbidden.'
    $mutex.Dispose()
    exit 10
}

$logDir = Join-Path $RepoRoot 'Results\Logs'
$lockFile = Join-Path $logDir '.benchmark.lock'

try {
    if (-not $DryRun) {
        if (-not (Test-Path -LiteralPath $logDir)) {
            New-Item -ItemType Directory -Path $logDir -Force | Out-Null
        }
        $lockPayload = [PSCustomObject]@{
            pid           = $PID
            started_utc   = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
            engine        = $Engine
            suite         = $Suite
        } | ConvertTo-Json
        Write-Utf8NoBomFile -Path $lockFile -Content $lockPayload
    }

    # Check if PresentMon is already active
    $activePm = @(Get-Process -Name 'PresentMon_x64', 'PresentMon' -ErrorAction SilentlyContinue)
    if ($activePm.Count -gt 0 -and (-not $DryRun)) {
        Write-Error ("PresentMon is already running (PID={0}). Stop active capture sessions before running serial benchmarks." -f $activePm[0].Id)
        exit 11
    }

    # Pre-flight hardware & toolchain check
    $inv = Get-ToolchainInventory -RepoRoot $RepoRoot
    $hw = $inv.hardware
    $pmExe = $inv.toolchains.presentmon.exe_path
    $pyExe = $inv.toolchains.python.exe_path
    $sidecarScript = Join-Path $RepoRoot 'Tools\Benchmark\telemetry_sidecar.py'

    Write-Host ''
    Write-Host '========================================================================' -ForegroundColor Cyan
    Write-Host '  Formula-Racing-Benchmark | Serial Benchmark Runner / 串行基准测试调度' -ForegroundColor Cyan
    Write-Host '========================================================================' -ForegroundColor Cyan
    Write-Host ("Mode            : {0} | Engine: {1} | Suite: {2}" -f $(if ($DryRun) { 'DRY-RUN' } else { 'LIVE EXECUTION' }), $Engine, $Suite)
    Write-Host ("Timing Contract : Warmup={0}s | Capture={1}s | Seed={2} | Cooldown={3}s" -f $effectiveWarmup, $effectiveDuration, $fixedSeed, $CooldownSeconds)
    Write-Host ("Serial Lock     : ACQUIRED ({0})" -f $mutexName) -ForegroundColor Green
    Write-Host ("PresentMon      : {0}" -f $(if ($null -ne $pmExe) { $pmExe } else { 'NOT_INSTALLED' }))
    Write-Host ("Telemetry Side  : {0}" -f $sidecarScript)
    Write-Host ("Power Plan      : {0} ({1})" -f $hw.power_plan.name, $hw.power_plan.guid) -ForegroundColor $(if ($hw.power_plan.power_plan_warning) { 'Yellow' } else { 'Green' })
    if ($null -ne $hw.vram_used_mib) {
        Write-Host ("Idle GPU VRAM   : {0} MiB / {1} MiB ({2}%)" -f $hw.vram_used_mib, $hw.vram_total_mib, $hw.vram_used_pct) -ForegroundColor $(if ($hw.high_idle_vram_warning) { 'Yellow' } else { 'Green' })
    }

    if ($hw.power_plan.power_plan_warning) {
        Write-Warning ("PRE-FLIGHT WARNING: Power plan is '{0}'. Switch to High Performance / Ultimate Performance for valid benchmark numbers!" -f $hw.power_plan.name)
    }
    if ($hw.high_idle_vram_warning) {
        Write-Warning ("PRE-FLIGHT WARNING: Idle GPU VRAM is {0} MiB (> 2560 MiB / 2.5 GB threshold). Close Wallpaper Engine, browsers, and GPU overlays before live benchmarking!" -f $hw.vram_used_mib)
    }

    $engineMap = @(
        @{ Arg = 'UnityURP';  Key = 'unity_urp';  Label = 'Unity URP' },
        @{ Arg = 'UnityHDRP'; Key = 'unity_hdrp'; Label = 'Unity HDRP' },
        @{ Arg = 'UE5';       Key = 'ue5';        Label = 'Unreal Engine 5' }
    )

    $selectedEngines = @()
    if ($Engine -eq 'All') {
        $selectedEngines = $engineMap
    }
    else {
        $selectedEngines = @($engineMap | Where-Object { $_.Arg -eq $Engine })
    }

    $ledgerEntries = New-Object System.Collections.ArrayList
    $plannedTotalRuns = 0
    $executedRuns = 0
    $notTestedEngines = 0

    foreach ($eng in $selectedEngines) {
        $engineKey = $eng.Key
        $engineLabel = $eng.Label
        $exePath = Resolve-PackagedExecutable -RepoRoot $RepoRoot -EngineKey $engineKey

        Write-Host ''
        Write-Host '------------------------------------------------------------------------' -ForegroundColor Cyan
        Write-Host ("Engine: {0} ({1})" -f $engineLabel, $engineKey) -ForegroundColor Cyan
        Write-Host ("Packaged EXE: {0}" -f $(if ($null -ne $exePath) { $exePath } else { 'MISSING (NOT_BUILT)' }))
        Write-Host '------------------------------------------------------------------------' -ForegroundColor Cyan

        # Build test list for this engine from locked configs
        $cases = New-Object System.Collections.ArrayList

        if ($Suite -eq 'Core' -or $Suite -eq 'Full') {
            foreach ($c in $benchCfg.core_matrix) {
                if (-not [string]::IsNullOrWhiteSpace($FilterId) -and ($c.id -notmatch $FilterId)) {
                    continue
                }
                $cpuLoad = 0
                if ($null -ne $c.PSObject.Properties['cpu_sim_load']) {
                    $cpuLoad = [int]$c.cpu_sim_load
                }
                $reps = [int]$c.repeats
                if ($RepeatsOverride -gt 0) { $reps = $RepeatsOverride }

                [void]$cases.Add([PSCustomObject]@{
                    id           = [string]$c.id
                    suite        = 'core'
                    experiment   = [string]$c.experiment
                    scenario     = Resolve-ScenarioName -Cars ([int]$c.cars)
                    weather      = [string]$c.weather
                    cars         = [int]$c.cars
                    camera       = [string]$c.camera
                    quality      = [string]$c.quality
                    ablation     = 'none'
                    width        = [int]$c.resolution[0]
                    height       = [int]$c.resolution[1]
                    cpu_sim_load = $cpuLoad
                    capture_shots = 0
                    repeats      = $reps
                })
            }
        }

        if ($Suite -eq 'Ablation' -or $Suite -eq 'Full') {
            $abEngine = $ablationCfg.$engineKey
            if ($null -ne $abEngine) {
                $baseCtx = $ablationCfg.baseline_context
                foreach ($ac in $abEngine.cases) {
                    if (-not [string]::IsNullOrWhiteSpace($FilterId) -and ($ac.id -notmatch $FilterId)) {
                        continue
                    }
                    $reps = 1
                    if ($RepeatsOverride -gt 0) { $reps = $RepeatsOverride }

                    [void]$cases.Add([PSCustomObject]@{
                        id           = [string]$ac.id
                        suite        = 'ablation'
                        experiment   = 'Ablation'
                        scenario     = Resolve-ScenarioName -Cars ([int]$baseCtx.cars)
                        weather      = [string]$abEngine.weather_default
                        cars         = [int]$baseCtx.cars
                        camera       = [string]$baseCtx.camera
                        quality      = [string]$abEngine.baseline_tier
                        ablation     = [string]$ac.flag
                        width        = [int]$baseCtx.resolution[0]
                        height       = [int]$baseCtx.resolution[1]
                        cpu_sim_load = 0
                        capture_shots = 0
                        repeats      = $reps
                    })
                }
            }
        }

        if ($Suite -eq 'Screenshots' -or $Suite -eq 'Full') {
            if ([string]::IsNullOrWhiteSpace($FilterId) -or ('SCREENSHOT_BATCH' -match $FilterId)) {
                [void]$cases.Add([PSCustomObject]@{
                    id           = 'SCREENSHOT_BATCH'
                    suite        = 'screenshots'
                    experiment   = 'Visual'
                    scenario     = 'showcase'
                    weather      = 'sunny_noon'
                    cars         = 22
                    camera       = 'tcam'
                    quality      = 'quality'
                    ablation     = 'none'
                    width        = [int]$benchCfg.resolutions.primary[0]
                    height       = [int]$benchCfg.resolutions.primary[1]
                    cpu_sim_load = 0
                    capture_shots = 1
                    repeats      = 1
                })
            }
        }

        $caseArray = @($cases.ToArray())
        $engineRunCount = 0
        foreach ($ca in $caseArray) { $engineRunCount += $ca.repeats }
        $plannedTotalRuns += $engineRunCount

        if ($null -eq $exePath) {
            $notTestedEngines++
            Write-Host ("  [NOT_TESTED] Packaged executable missing for {0}. Skipping {1} cases ({2} runs). ZERO fake metrics generated." -f $engineLabel, $caseArray.Count, $engineRunCount) -ForegroundColor Yellow

            if ($DryRun) {
                $sampleExe = "<Builds\$($eng.Arg)\FormulaBenchmark.exe>"
                $previewList = New-Object System.Collections.ArrayList
                foreach ($pc in @($caseArray | Select-Object -First 3)) { [void]$previewList.Add($pc) }
                foreach ($pc in @($caseArray | Where-Object { ($_.quality -ieq 'ultra') -or ($_.ablation -ieq 'hwrt_on') })) {
                    if (-not $previewList.Contains($pc)) { [void]$previewList.Add($pc) }
                }
                Write-Host ("  [DRY-RUN PREVIEW] Representative planned commands out of {0} total runs:" -f $engineRunCount) -ForegroundColor DarkGray
                foreach ($pc in $previewList) {
                    $previewOutDir = Join-Path (Join-Path (Join-Path $RepoRoot 'Results\RawData') $engineKey) (Join-Path $pc.id 'run_1')
                    if ($pc.suite -eq 'screenshots') {
                        $previewOutDir = Join-Path (Join-Path $RepoRoot 'Results\Screenshots') $engineKey
                    }
                    $cli = Build-EngineCliArgs -EngineKey $engineKey -Scenario $pc.scenario -Weather $pc.weather -Cars $pc.cars -Camera $pc.camera -Quality $pc.quality -Ablation $pc.ablation -Width $pc.width -Height $pc.height -Warmup $effectiveWarmup -Duration $effectiveDuration -Seed $fixedSeed -CpuSimLoad $pc.cpu_sim_load -CaptureShots $pc.capture_shots -OutputDir $previewOutDir
                    Write-Host ("    -> [{0} x{1}] {2}" -f $pc.id, $pc.repeats, (Format-CommandPreview -Exe $sampleExe -ArgArray $cli)) -ForegroundColor Gray
                }
            }

            foreach ($ca in $caseArray) {
                [void]$ledgerEntries.Add([PSCustomObject]@{
                    engine        = $engineKey
                    test_id       = $ca.id
                    suite         = $ca.suite
                    repeat        = 0
                    status        = 'NOT_TESTED'
                    reason        = 'EXECUTABLE_MISSING'
                    timestamp_utc = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
                    output_dir    = $null
                })
            }
            continue
        }

        $exeName = Split-Path -Leaf $exePath

        # 1. Separate Cold Start Run (never mixed with steady-state FPS)
        if ((-not $SkipColdStart) -and ($Suite -ne 'Screenshots')) {
            $coldDir = Join-Path (Join-Path (Join-Path $RepoRoot 'Results\RawData') $engineKey) 'COLD_START'
            $coldArgs = Build-EngineCliArgs -EngineKey $engineKey -Scenario 'single_tt' -Weather 'sunny_noon' -Cars 1 -Camera 'tcam' -Quality 'balanced' -Ablation 'none' -Width 1920 -Height 1200 -Warmup 5 -Duration 5 -Seed $fixedSeed -CpuSimLoad 0 -CaptureShots 0 -OutputDir $coldDir
            Write-Host ("  [COLD_START] {0}" -f (Format-CommandPreview -Exe $exePath -ArgArray $coldArgs)) -ForegroundColor Cyan

            if (-not $DryRun) {
                if (-not (Test-Path -LiteralPath $coldDir)) { New-Item -ItemType Directory -Path $coldDir -Force | Out-Null }
                $swCold = [System.Diagnostics.Stopwatch]::StartNew()
                $coldProc = Start-Process -FilePath $exePath -ArgumentList $coldArgs -PassThru
                $coldExited = $coldProc.WaitForExit(300000)
                $swCold.Stop()
                if (-not $coldExited) {
                    try { $coldProc.Kill() } catch { }
                }
                $coldJson = [PSCustomObject]@{
                    engine            = $engineKey
                    type              = 'cold_start'
                    timestamp_utc     = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
                    wall_time_s       = [math]::Round($swCold.Elapsed.TotalSeconds, 3)
                    completed_cleanly = $coldExited
                    exit_code         = $(if ($coldExited) { $coldProc.ExitCode } else { -1 })
                } | ConvertTo-Json -Depth 5
                Write-Utf8NoBomFile -Path (Join-Path $coldDir 'cold_start.json') -Content $coldJson
                Start-Sleep -Seconds $CooldownSeconds
            }
        }

        # 2. Execute each case serially
        foreach ($ca in $caseArray) {
            for ($rep = 1; $rep -le $ca.repeats; $rep++) {
                if ($ca.suite -eq 'screenshots') {
                    $runDir = Join-Path (Join-Path $RepoRoot 'Results\Screenshots') $engineKey
                    $runWarmup = 5
                    $runDuration = 10
                }
                else {
                    $runDir = Join-Path (Join-Path (Join-Path $RepoRoot 'Results\RawData') $engineKey) (Join-Path $ca.id ("run_{0}" -f $rep))
                    $runWarmup = $effectiveWarmup
                    $runDuration = $effectiveDuration
                }

                $cliArgs = Build-EngineCliArgs -EngineKey $engineKey -Scenario $ca.scenario -Weather $ca.weather -Cars $ca.cars -Camera $ca.camera -Quality $ca.quality -Ablation $ca.ablation -Width $ca.width -Height $ca.height -Warmup $runWarmup -Duration $runDuration -Seed $fixedSeed -CpuSimLoad $ca.cpu_sim_load -CaptureShots $ca.capture_shots -OutputDir $runDir
                $pmCsv = Join-Path $runDir 'presentmon.csv'
                $telCsv = Join-Path $runDir 'system_telemetry.csv'
                $stopFile = Join-Path $runDir '.stop_sidecar'

                Write-Host ("  [{0} | {1} | run {2}/{3}]" -f $engineKey, $ca.id, $rep, $ca.repeats) -ForegroundColor Cyan
                Write-Host ("    Engine     : {0}" -f (Format-CommandPreview -Exe $exePath -ArgArray $cliArgs))

                if ($ca.suite -ne 'screenshots') {
                    if ($null -ne $pmExe) {
                        Write-Host ("    PresentMon : `"{0}`" --process_name {1} --output_file `"{2}`" --delay {3} --timed {4} --no_console_stats --terminate_after_timed --terminate_on_proc_exit --stop_existing_session" -f $pmExe, $exeName, $pmCsv, $runWarmup, $runDuration)
                    }
                    if ($null -ne $pyExe) {
                        Write-Host ("    Sidecar    : `"{0}`" `"{1}`" --process-name {2} --output `"{3}`" --delay {4} --duration {5} --interval 1.0 --stop-on-exit" -f $pyExe, $sidecarScript, $exeName, $telCsv, $runWarmup, $runDuration)
                    }
                }

                if ($DryRun) {
                    continue
                }

                if (-not (Test-Path -LiteralPath $runDir)) {
                    New-Item -ItemType Directory -Path $runDir -Force | Out-Null
                }
                if (Test-Path -LiteralPath $stopFile) {
                    Remove-Item -LiteralPath $stopFile -Force -ErrorAction SilentlyContinue
                }

                $runStartUtc = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
                $swRun = [System.Diagnostics.Stopwatch]::StartNew()
                $engProc = Start-Process -FilePath $exePath -ArgumentList $cliArgs -PassThru

                $pmProc = $null
                $sidecarProc = $null
                if ($ca.suite -ne 'screenshots') {
                    Start-Sleep -Milliseconds 750
                    if ($null -ne $pmExe) {
                        $pmArgs = @(
                            '--process_name', $exeName,
                            '--output_file', $pmCsv,
                            '--delay', [string]$runWarmup,
                            '--timed', [string]$runDuration,
                            '--no_console_stats',
                            '--terminate_after_timed',
                            '--terminate_on_proc_exit',
                            '--stop_existing_session'
                        )
                        $pmProc = Start-Process -FilePath $pmExe -ArgumentList $pmArgs -NoNewWindow -PassThru
                    }
                    if ($null -ne $pyExe -and (Test-Path -LiteralPath $sidecarScript)) {
                        $sidecarArgs = @(
                            $sidecarScript,
                            '--pid', [string]$engProc.Id,
                            '--process-name', $exeName,
                            '--output', $telCsv,
                            '--delay', [string]$runWarmup,
                            '--duration', [string]$runDuration,
                            '--interval', '1.0',
                            '--stop-file', $stopFile,
                            '--stop-on-exit'
                        )
                        $sidecarProc = Start-Process -FilePath $pyExe -ArgumentList $sidecarArgs -NoNewWindow -PassThru
                    }
                }

                $timeoutMs = ($runWarmup + $runDuration + 180) * 1000
                $exitedCleanly = $engProc.WaitForExit($timeoutMs)
                $swRun.Stop()

                if (-not $exitedCleanly) {
                    Write-Warning ("    Engine process timed out after {0}s; terminating PID={1}" -f ($timeoutMs / 1000), $engProc.Id)
                    try { $engProc.Kill() } catch { }
                }

                # Signal graceful shutdown to sidecar and wait for both capture tools
                if ($null -ne $sidecarProc) {
                    Write-Utf8NoBomFile -Path $stopFile -Content 'stop'
                    if (-not $sidecarProc.WaitForExit(15000)) {
                        try { $sidecarProc.Kill() } catch { }
                    }
                    Remove-Item -LiteralPath $stopFile -Force -ErrorAction SilentlyContinue
                }

                if ($null -ne $pmProc) {
                    if (-not $pmProc.WaitForExit(15000)) {
                        try { $pmProc.Kill() } catch { }
                    }
                }

                $runExitCode = $(if ($exitedCleanly) { $engProc.ExitCode } else { -1 })
                $runStatus = $(if ($exitedCleanly -and $runExitCode -eq 0) { 'COMPLETED' } else { 'FAILED' })
                $executedRuns++

                $metaObj = [PSCustomObject]@{
                    schema_version    = '1.0.0'
                    engine            = $engineKey
                    test_id           = $ca.id
                    suite             = $ca.suite
                    experiment        = $ca.experiment
                    repeat            = $rep
                    status            = $runStatus
                    started_utc       = $runStartUtc
                    elapsed_wall_s    = [math]::Round($swRun.Elapsed.TotalSeconds, 3)
                    exit_code         = $runExitCode
                    exe_path          = $exePath
                    presentmon_csv    = $(if (Test-Path -LiteralPath $pmCsv) { $pmCsv } else { $null })
                    telemetry_csv     = $(if (Test-Path -LiteralPath $telCsv) { $telCsv } else { $null })
                    power_plan_name   = $hw.power_plan.name
                    power_plan_guid   = $hw.power_plan.guid
                    preflight_vram_mb = $hw.vram_used_mib
                    config            = $ca
                }
                Write-Utf8NoBomFile -Path (Join-Path $runDir 'run_meta.json') -Content ($metaObj | ConvertTo-Json -Depth 8)

                [void]$ledgerEntries.Add([PSCustomObject]@{
                    engine        = $engineKey
                    test_id       = $ca.id
                    suite         = $ca.suite
                    repeat        = $rep
                    status        = $runStatus
                    reason        = $(if ($runStatus -eq 'COMPLETED') { 'OK' } else { "EXIT_CODE_$runExitCode" })
                    timestamp_utc = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
                    output_dir    = $runDir
                })

                Write-Host ("    Result : {0} (Elapsed={1:N1}s, ExitCode={2})" -f $runStatus, $swRun.Elapsed.TotalSeconds, $runExitCode) -ForegroundColor $(if ($runStatus -eq 'COMPLETED') { 'Green' } else { 'Red' })
                if ($CooldownSeconds -gt 0) {
                    Start-Sleep -Seconds $CooldownSeconds
                }
            }
        }
    }

    Write-Host ''
    Write-Host '========================================================================' -ForegroundColor Cyan
    Write-Host ("Benchmark Orchestration Summary | Planned Runs: {0} | Executed: {1} | Missing-EXE Engines: {2}" -f $plannedTotalRuns, $executedRuns, $notTestedEngines) -ForegroundColor Cyan
    Write-Host '========================================================================' -ForegroundColor Cyan

    if (-not $DryRun) {
        $ledgerPath = Join-Path $logDir 'benchmark_run_ledger.json'
        $ledgerObj = [PSCustomObject]@{
            schema_version    = '1.0.0'
            timestamp_utc     = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
            engine_filter     = $Engine
            suite             = $Suite
            planned_runs      = $plannedTotalRuns
            executed_runs     = $executedRuns
            power_plan        = $hw.power_plan
            preflight_vram_mb = $hw.vram_used_mib
            entries           = @($ledgerEntries.ToArray())
        }
        Write-Utf8NoBomFile -Path $ledgerPath -Content ($ledgerObj | ConvertTo-Json -Depth 8)
        Write-Host ("Run ledger written to: {0}" -f $ledgerPath) -ForegroundColor Green
    }
    else {
        Write-Host 'DryRun complete. Zero files written to Results\.' -ForegroundColor Green
    }
}
finally {
    if (-not $DryRun -and (Test-Path -LiteralPath $lockFile)) {
        Remove-Item -LiteralPath $lockFile -Force -ErrorAction SilentlyContinue
    }
    if ($hasLock) {
        try { $mutex.ReleaseMutex() } catch { }
    }
    $mutex.Dispose()
}

exit 0
