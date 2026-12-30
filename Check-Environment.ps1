#Requires -Version 5.1
<#
.SYNOPSIS
    Checks hardware, toolchains, installed engines, PresentMon/NVML readiness, power plan, and idle VRAM.
.DESCRIPTION
    Calls Tools\Build\Find-Toolchains.ps1, writes a real machine snapshot to
    Results\Logs\environment_snapshot.json, prints a clear readiness matrix for
    Unity URP, Unity HDRP, UE5, Asset Generation, and PresentMon/NVML capture,
    and flags high idle VRAM (> 2.5 GB) or Balanced/Power Saver plan warnings.
#>

[CmdletBinding()]
param(
    [switch]$Strict,
    [switch]$Quiet
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = $PSScriptRoot
$HelperPath = Join-Path $RepoRoot 'Tools\Build\Find-Toolchains.ps1'
if (-not (Test-Path -LiteralPath $HelperPath)) {
    Write-Error "Required helper missing: $HelperPath"
    exit 1
}

. $HelperPath

$snapshot = Get-ToolchainInventory -RepoRoot $RepoRoot
$outPath = Join-Path $RepoRoot 'Results\Logs\environment_snapshot.json'
$jsonContent = $snapshot | ConvertTo-Json -Depth 10
Write-Utf8NoBomFile -Path $outPath -Content $jsonContent

if (-not $Quiet) {
    $hw = $snapshot.hardware
    $tc = $snapshot.toolchains
    $rd = $snapshot.readiness

    Write-Host ''
    Write-Host '========================================================================' -ForegroundColor Cyan
    Write-Host '  Formula-Racing-Benchmark | Environment Audit / 运行环境检测报告' -ForegroundColor Cyan
    Write-Host '========================================================================' -ForegroundColor Cyan
    Write-Host ("Timestamp (UTC) : {0}" -f $snapshot.timestamp_utc)
    Write-Host ("Device          : {0} {1}" -f $hw.device_manufacturer, $hw.device_model)
    Write-Host ("OS              : {0} (Build {1}, {2})" -f $hw.os_caption, $hw.os_build, $hw.os_arch)
    $coresDisp = $(if ($null -ne $hw.cpu_cores) { "$($hw.cpu_cores)C" } else { '?C' })
    Write-Host ("CPU             : {0} ({1} / {2}T)" -f $hw.cpu_name, $coresDisp, $hw.cpu_logical_processors)
    Write-Host ("GPU             : {0} | Driver {1}" -f $hw.gpu_name, $hw.gpu_driver)
    $dispStr = $(if (-not [string]::IsNullOrWhiteSpace($hw.display_resolution)) {
        if ($null -ne $hw.display_refresh_hz) { "$($hw.display_resolution) @ $($hw.display_refresh_hz) Hz" } else { $hw.display_resolution }
    } else { 'N/A' })
    Write-Host ("Display         : {0}" -f $dispStr)
    Write-Host ("System RAM      : {0} GB Total ({1} GB Free)" -f $hw.ram_total_gb, $hw.ram_free_gb)

    if ($null -ne $hw.vram_used_mib) {
        $vramColor = 'Green'
        if ($hw.high_idle_vram_warning) { $vramColor = 'Yellow' }
        Write-Host ("GPU Idle VRAM   : {0} MiB / {1} MiB ({2}%) | Temp: {3} C | Power: {4} W" -f `
            $hw.vram_used_mib, $hw.vram_total_mib, $hw.vram_used_pct, $hw.gpu_temp_c, $hw.gpu_power_w) -ForegroundColor $vramColor
    }
    else {
        Write-Host 'GPU Idle VRAM   : N/A (nvidia-smi unavailable)' -ForegroundColor Yellow
    }

    foreach ($driveKey in @('C:', 'D:')) {
        if ($hw.disks.Contains($driveKey)) {
            $d = $hw.disks[$driveKey]
            Write-Host ("Disk {0}         : {1} GB Free / {2} GB Total" -f $driveKey, $d.free_gb, $d.total_gb)
        }
    }

    $ppColor = 'Green'
    if ($hw.power_plan.power_plan_warning) { $ppColor = 'Yellow' }
    Write-Host ("Power Plan      : {0} ({1})" -f $hw.power_plan.name, $hw.power_plan.guid) -ForegroundColor $ppColor

    Write-Host ''
    Write-Host '--- Toolchain Detection / 工具链检测 ---' -ForegroundColor Cyan
    Write-Host ("Unity Hub       : {0} ({1})" -f $(if ($tc.unity.unity_hub_installed) { 'FOUND' } else { 'NOT_INSTALLED' }), $tc.unity.unity_hub_path)
    Write-Host ("Unity 6 Editors : {0} found (Preferred: {1})" -f $tc.unity.unity6_count, $(if ($null -ne $tc.unity.preferred_unity6_exe) { $tc.unity.preferred_unity6_exe } else { 'NONE' }))
    Write-Host ("Epic Launcher   : {0}" -f $(if ($tc.ue5.epic_launcher_installed) { 'FOUND' } else { 'NOT_INSTALLED' }))
    Write-Host ("UE5 Installs    : {0} found (Preferred: {1})" -f $tc.ue5.ue5_count, $(if ($null -ne $tc.ue5.preferred_ue5_root) { $tc.ue5.preferred_ue5_root } else { 'NONE' }))
    Write-Host ("VS2022 + MSVC   : {0} (cl.exe: {1})" -f $(if ($tc.vs2022_msvc.msvc_cl_found) { 'FOUND' } else { 'NOT_INSTALLED' }), $(if ($null -ne $tc.vs2022_msvc.msvc_cl_path) { $tc.vs2022_msvc.msvc_cl_path } else { 'NONE' }))
    Write-Host ("PresentMon      : {0} ({1} | v{2})" -f $(if ($tc.presentmon.installed) { 'FOUND' } else { 'NOT_INSTALLED' }), $tc.presentmon.exe_path, $tc.presentmon.version)
    Write-Host ("nvidia-smi      : {0} ({1})" -f $(if ($tc.nvidia_smi.installed) { 'FOUND' } else { 'NOT_INSTALLED' }), $tc.nvidia_smi.exe_path)
    Write-Host ("Python          : {0} ({1} | {2})" -f $(if ($tc.python.installed) { 'FOUND' } else { 'NOT_INSTALLED' }), $tc.python.version, $tc.python.exe_path)
    Write-Host ("Git             : {0} ({1})" -f $(if ($tc.git.installed) { 'FOUND' } else { 'NOT_INSTALLED' }), $tc.git.version)
    Write-Host ("Blender (Opt)   : {0} ({1})" -f $(if ($tc.blender.installed) { 'FOUND' } else { 'NOT_INSTALLED' }), $(if ($null -ne $tc.blender.exe_path) { $tc.blender.exe_path } else { 'Optional' }))
    Write-Host ("RenderDoc (Opt) : {0} ({1})" -f $(if ($tc.renderdoccmd.installed) { 'FOUND' } else { 'NOT_INSTALLED' }), $(if ($null -ne $tc.renderdoccmd.exe_path) { $tc.renderdoccmd.exe_path } else { 'Optional' }))

    Write-Host ''
    Write-Host '--- Readiness Matrix / 工程就绪度矩阵 ---' -ForegroundColor Cyan
    $rows = @(
        [PSCustomObject]@{ Component = 'Asset Generation (Python)'; Status = $(if ($rd.asset_generation) { 'READY' } else { 'BLOCKED' }); Detail = 'numpy + Pillow + scipy' },
        [PSCustomObject]@{ Component = 'Unity URP (Unity 6 LTS)';   Status = $(if ($rd.unity_urp_editor) { 'READY' } else { 'NOT_INSTALLED' }); Detail = $(if ($snapshot.packaged_builds.unity_urp.built) { 'Release EXE Built' } else { 'Editor/Build Pending' }) },
        [PSCustomObject]@{ Component = 'Unity HDRP (Unity 6 LTS)';  Status = $(if ($rd.unity_hdrp_editor) { 'READY' } else { 'NOT_INSTALLED' }); Detail = $(if ($snapshot.packaged_builds.unity_hdrp.built) { 'Release EXE Built' } else { 'Editor/Build Pending' }) },
        [PSCustomObject]@{ Component = 'Unreal Engine 5 + MSVC';    Status = $(if ($rd.ue5_editor_and_cpp) { 'READY' } else { 'NOT_INSTALLED' }); Detail = $(if ($snapshot.packaged_builds.ue5.built) { 'Release EXE Built' } else { 'UE5/VS2022 Pending' }) },
        [PSCustomObject]@{ Component = 'PresentMon / NVML Capture'; Status = $(if ($rd.presentmon_nvml) { 'READY' } else { 'BLOCKED' }); Detail = 'PresentMon_x64 + nvidia-smi + psutil' },
        [PSCustomObject]@{ Component = 'Analysis & Charting';       Status = $(if ($rd.analysis_and_charts) { 'READY' } else { 'BLOCKED' }); Detail = 'pandas + matplotlib + Pillow' }
    )
    $rows | Format-Table -AutoSize

    if ($snapshot.warnings.Count -gt 0) {
        Write-Host '--- Warnings & Blockers / 风险警告与阻塞项 ---' -ForegroundColor Yellow
        foreach ($w in $snapshot.warnings) {
            Write-Host ("  [WARN] {0}" -f $w) -ForegroundColor Yellow
        }
        Write-Host ''
    }

    Write-Host ("Snapshot saved to: {0}" -f $outPath) -ForegroundColor Green
}

if ($Strict) {
    $allEnginesReady = $snapshot.readiness.unity_urp_editor -and $snapshot.readiness.unity_hdrp_editor -and $snapshot.readiness.ue5_editor_and_cpp -and $snapshot.readiness.presentmon_nvml
    if (-not $allEnginesReady) {
        Write-Warning 'Strict mode failed: one or more required engines/toolchains are missing.'
        exit 2
    }
}

exit 0
