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
    [ValidateRange(0,3600)][int]$CooldownSeconds = 5,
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
            [void]$argsList.Add('-dpcvars=r.Lumen.HardwareRayTracing=1')
        }
        else {
            [void]$argsList.Add('-dpcvars=r.Lumen.HardwareRayTracing=0')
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
    $batchId = [DateTime]::UtcNow.ToString("yyyyMMdd'T'HHmmssfffffff'Z'") + '_' + [Guid]::NewGuid().ToString('N')
    $inv = Get-ToolchainInventory -RepoRoot $RepoRoot
    $hw = $inv.hardware
    $pmExe = $inv.toolchains.presentmon.exe_path
    $pyExe = $inv.toolchains.python.exe_path

    Write-Host ''
    Write-Host '========================================================================' -ForegroundColor Cyan
    Write-Host '  Formula-Racing-Benchmark | Serial Benchmark Runner / 串行基准测试调度' -ForegroundColor Cyan
    Write-Host '========================================================================' -ForegroundColor Cyan
    Write-Host ("Mode            : {0} | Engine: {1} | Suite: {2}" -f $(if ($DryRun) { 'DRY-RUN' } else { 'LIVE EXECUTION' }), $Engine, $Suite)
    Write-Host ("Timing Contract : Warmup={0}s | Capture={1}s | Seed={2} | Cooldown={3}s" -f $effectiveWarmup, $effectiveDuration, $fixedSeed, $CooldownSeconds)
    Write-Host ("Serial Lock     : ACQUIRED ({0})" -f $mutexName) -ForegroundColor Green
    Write-Host ("PresentMon      : {0}" -f $(if ($null -ne $pmExe) { $pmExe } else { 'NOT_INSTALLED' }))
    Write-Host ("Batch ID        : {0}" -f $batchId)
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

    $batchDir = Join-Path (Join-Path $RepoRoot 'Results\RawData') $batchId
    $jobs = New-Object System.Collections.ArrayList
    $plannedTotalRuns = 0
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
                        supported    = ($null -eq $ac.PSObject.Properties['supported'] -or [bool]$ac.supported)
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

        if ($null -eq $exePath) { $notTestedEngines++ }
        if ($caseArray.Count -gt 0 -and (-not $SkipColdStart) -and $Suite -ne 'Screenshots') {
            $cold = [PSCustomObject]@{
                id = 'COLD_START'; suite = 'cold'; experiment = 'Launch'; scenario = 'single_tt'
                weather = 'sunny_noon'; cars = 1; camera = 'tcam'; quality = 'balanced'; ablation = 'none'
                width = 1920; height = 1200; cpu_sim_load = 0; capture_shots = 0; repeats = 1
            }
            $caseArray = @($cold) + $caseArray
        }
        foreach ($ca in $caseArray) {
            if ($ca.id -notmatch '^[A-Za-z0-9_]+$') { throw 'Invalid case ID' }
            $supported = ($null -eq $ca.PSObject.Properties['supported'] -or [bool]$ca.supported)
            for ($rep = 1; $rep -le $ca.repeats; $rep++) {
                $runDir = Join-Path $batchDir ("{0}\{1}\run_{2}" -f $engineKey,$ca.id,$rep)
                $runWarmup = $effectiveWarmup
                $runDuration = $effectiveDuration
                if ($ca.suite -eq 'screenshots') {
                    $runDir = Join-Path $RepoRoot ("Results\Screenshots\{0}\{1}" -f $batchId,$engineKey)
                    $runWarmup = 5
                    $runDuration = 10
                }
                if ($ca.suite -eq 'cold') {
                    $runWarmup = 5
                    $runDuration = 5
                }
                $cliArgs = Build-EngineCliArgs -EngineKey $engineKey -Scenario $ca.scenario -Weather $ca.weather -Cars $ca.cars -Camera $ca.camera -Quality $ca.quality -Ablation $ca.ablation -Width $ca.width -Height $ca.height -Warmup $runWarmup -Duration $runDuration -Seed $fixedSeed -CpuSimLoad $ca.cpu_sim_load -CaptureShots $ca.capture_shots -OutputDir $runDir
                [void]$jobs.Add([PSCustomObject]@{
                    engine = $engineKey; test_id = $ca.id; suite = $ca.suite; experiment = $ca.experiment
                    repeat = $rep; config = $ca; supported = $supported; exe_path = $exePath
                    warmup_seconds = $runWarmup; duration_seconds = $runDuration; seed = $fixedSeed
                    cli = @($cliArgs); output_dir = $runDir
                })
                if ($DryRun -and $rep -eq 1) {
                    $label = $(if (-not $supported) { 'UNSUPPORTED' } elseif (-not $exePath) { 'NOT_BUILT' } else { 'PLAN' })
                    Write-Host ("  [{0} | {1} x{2}] {3}" -f $label, $ca.id, $ca.repeats, (Format-CommandPreview -Exe $exePath -ArgArray $cliArgs))
                }
            }
        }
    }

    Write-Host ("Planned Runs: {0} (including unsupported slots, excluding cold starts) | Missing-EXE Engines: {1}" -f $plannedTotalRuns, $notTestedEngines)
    if ($plannedTotalRuns -eq 0) { throw 'No cases matched the supplied filter.' }
    if (-not $DryRun) {
        if (-not $pyExe) { throw 'Python is required for capture validation.' }
        $plan = [PSCustomObject]@{
            batch_id = $batchId; jobs = @($jobs.ToArray()); cooldown = $CooldownSeconds
            hardware = $hw; presentmon = $pmExe; presentmon_version = $inv.toolchains.presentmon.version
        }
        New-Item -ItemType Directory -Path $batchDir -ErrorAction Stop | Out-Null
        Write-Utf8NoBomFile -Path (Join-Path $batchDir 'plan.json') -Content ($plan | ConvertTo-Json -Depth 12)
        & $pyExe -B (Join-Path $RepoRoot 'Tools\Benchmark\run_batch.py') $batchDir
        if ($LASTEXITCODE -ne 0) { throw "Incomplete benchmark batch. Inspect $batchDir" }
    }
    else {
        Write-Host 'DryRun complete. Zero files written to Results\.'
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
