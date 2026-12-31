#requires -Version 5.1
<#
Project Slipstream - hardware_scan.ps1
Read-only hardware/environment detection. Writes Results/Hardware.json.
No system changes, no installs, no benchmarks. Distinguishes TARGET spec from ACTUAL detection.
#>
[CmdletBinding()]
param(
    [string]$OutFile = "",
    [switch]$Pretty
)
$ErrorActionPreference = "SilentlyContinue"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $ScriptDir
if ([string]::IsNullOrWhiteSpace($OutFile)) { $OutFile = Join-Path $Root "Results\Hardware.json" }

function Safe-Str([object]$v) { if ($null -eq $v) { return "UNKNOWN" } $s = [string]$v; if ([string]::IsNullOrWhiteSpace($s)) { return "UNKNOWN" } return $s.Trim() }
function Round2([double]$v) { return [math]::Round($v, 2) }

$target = [ordered]@{
    device       = "Lenovo Legion Y7000P IRX9"
    cpu          = "Intel Core i7-14700HX"
    gpu          = "NVIDIA GeForce RTX 4070 Laptop 8GB"
    ram_gb       = 16
    ram_type     = "DDR5"
    storage      = "1TB NVMe SSD"
}

$notes = New-Object System.Collections.Generic.List[string]

# ---- OS ----
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$bios = Get-CimInstance Win32_BIOS
$osInfo = [ordered]@{
    caption     = Safe-Str $os.Caption
    version     = Safe-Str $os.Version
    build       = Safe-Str $os.BuildNumber
    architecture = Safe-Str $os.OSArchitecture
    locale      = Safe-Str $os.Locale
    install_date = if ($os.InstallDate) { $os.InstallDate.ToString("yyyy-MM-dd") } else { "UNKNOWN" }
    hostname    = Safe-Str $env:COMPUTERNAME
    manufacturer = Safe-Str $cs.Manufacturer
    model       = Safe-Str $cs.Model
    bios_version = Safe-Str $bios.SMBIOSBIOSVersion
}

# ---- CPU ----
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$cpuInfo = [ordered]@{
    model            = Safe-Str $cpu.Name
    manufacturer     = Safe-Str $cpu.Manufacturer
    cores            = if ($cpu.NumberOfCores) { [int]$cpu.NumberOfCores } else { $null }
    threads          = if ($cpu.NumberOfLogicalProcessors) { [int]$cpu.NumberOfLogicalProcessors } else { $null }
    max_clock_mhz    = if ($cpu.MaxClockSpeed) { [int]$cpu.MaxClockSpeed } else { $null }
    base_clock_mhz   = if ($cpu.PSObject.Properties["CurrentClockSpeed"]) { [int]$cpu.CurrentClockSpeed } else { $null }
    l3_cache_kb      = if ($cpu.L3CacheSize) { [int]$cpu.L3CacheSize } else { $null }
    socket           = Safe-Str $cpu.SocketDesignation
}

# ---- GPU ----
$gpus = @()
$nv = $null
$smi = "nvidia-smi"
try { $nv = & $smi --query-gpu=name,memory.total,memory.used,driver_version,utilization.gpu,temperature.gpu,power.draw,power.limit --format=csv,noheader,nounits 2>$null } catch { $nv = $null }
foreach ($v in (Get-CimInstance Win32_VideoController)) {
    $isNv = ($v.Name -match "NVIDIA")
    $vramMb = $null
    if ($isNv -and $nv) {
        $first = ($nv | Select-Object -First 1)
        $parts = $first -split ","
        if ($parts.Count -ge 2) {
            try { $vramMb = [int]([double]$parts[1].Trim()) } catch { }
        }
    } elseif ($v.AdapterRAM) {
        $vramMb = [int]([math]::Round(([double]$v.AdapterRAM) / 1MB))
        if ($vramMb -eq 4096 -or $vramMb -eq 2048) { $notes.Add("WMI AdapterRAM for '$($v.Name)' reports " + $vramMb + " MB (WMI 32-bit cap); treat as unreliable.") }
    }
    $g = [ordered]@{
        name             = Safe-Str $v.Name
        vendor           = if ($v.Name -match "NVIDIA") { "NVIDIA" } elseif ($v.Name -match "Intel") { "Intel" } elseif ($v.Name -match "AMD") { "AMD" } else { "UNKNOWN" }
        vram_mb          = $vramMb
        driver_version   = Safe-Str $v.DriverVersion
        driver_date      = if ($v.DriverDate) { $v.DriverDate.ToString("yyyy-MM-dd") } else { "UNKNOWN" }
        pnp_device_id    = Safe-Str $v.PNPDeviceID
        is_primary       = $false
    }
    $gpus += $g
}
if ($gpus.Count -gt 0) { $gpus[0].is_primary = $true }

# nvidia-smi live telemetry (snapshot only; no load generated)
$nvSnapshot = $null
if ($nv) {
    $first = ($nv | Select-Object -First 1)
    $p = $first -split ","
    if ($p.Count -ge 8) {
        $nvSnapshot = [ordered]@{
            source         = "nvidia-smi"
            vram_total_mib = $p[1].Trim()
            vram_used_mib  = $p[2].Trim()
            driver_version = $p[3].Trim()
            gpu_util_pct   = $p[4].Trim()
            temp_c         = $p[5].Trim()
            power_w        = $p[6].Trim()
            power_limit_w  = $p[7].Trim()
            note           = "Single instantaneous snapshot, idle state; not a benchmark result."
        }
    }
}

# ---- Memory ----
$dimms = @()
$totalRam = 0
foreach ($m in (Get-CimInstance Win32_PhysicalMemory)) {
    $capGb = 0
    if ($m.Capacity) { $capGb = [math]::Round(([double]$m.Capacity) / 1GB, 2); $totalRam += [double]$m.Capacity }
    $type = "UNKNOWN"
    switch ([int]$m.SMBIOSMemoryType) {
        34 { $type = "DDR5" }
        26 { $type = "DDR4" }
        24 { $type = "DDR3" }
        21 { $type = "DDR2" }
        default { $type = "SMBIOS_" + [string]$m.SMBIOSMemoryType }
    }
    $dimms += [ordered]@{
        bank_label          = Safe-Str $m.DeviceLocator
        manufacturer        = Safe-Str $m.Manufacturer
        part_number         = Safe-Str $m.PartNumber
        capacity_gb         = $capGb
        type                = $type
        configured_speed_mt = if ($m.ConfiguredClockSpeed) { [int]$m.ConfiguredClockSpeed } else { $null }
        rated_speed_mt      = if ($m.Speed) { [int]$m.Speed } else { $null }
        configured_voltage_mv = if ($m.ConfiguredVoltage) { [int]$m.ConfiguredVoltage } else { $null }
        form_factor         = if ($m.FormFactor -eq 12) { "SODIMM" } else { Safe-Str $m.FormFactor }
    }
}
$memoryInfo = [ordered]@{
    total_gb_reported = if ($cs.TotalPhysicalMemory) { Round2 ([double]$cs.TotalPhysicalMemory / 1GB) } else { $null }
    total_gb_modules  = if ($totalRam -gt 0) { Round2 ($totalRam / 1GB) } else { $null }
    module_count      = $dimms.Count
    channels_populated = $dimms.Count
    modules           = $dimms
    pagefile          = @()
}
foreach ($pf in (Get-CimInstance Win32_PageFileUsage)) {
    $memoryInfo.pagefile += [ordered]@{ name = Safe-Str $pf.Name; allocated_mb = [int]$pf.AllocatedBaseSize; current_usage_mb = [int]$pf.CurrentUsage }
}
if ($dimms.Count -lt 2) { $notes.Add("Only " + $dimms.Count + " physical memory module(s) detected; single-channel memory layout limits bandwidth.") }

# ---- Disks ----
$disks = @()
$phys = @{}
foreach ($pd in (Get-PhysicalDisk)) { $phys[[string]$pd.DeviceId] = $pd }
foreach ($ld in (Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3")) {
    $size = [math]::Round(([double]$ld.Size) / 1GB, 2)
    $free = [math]::Round(([double]$ld.FreeSpace) / 1GB, 2)
    $used = [math]::Round($size - $free, 2)
    $disks += [ordered]@{
        drive_letter     = Safe-Str $ld.DeviceID
        volume_label     = Safe-Str $ld.VolumeName
        filesystem       = Safe-Str $ld.FileSystem
        total_gb         = $size
        free_gb          = $free
        used_gb          = $used
        used_percent     = if ($size -gt 0) { Round2 (100.0 * $used / $size) } else { $null }
    }
}
$physicalDisks = @()
foreach ($pd in (Get-PhysicalDisk)) {
    $physicalDisks += [ordered]@{
        friendly_name = Safe-Str $pd.FriendlyName
        media_type    = if ($pd.MediaType) { [string]$pd.MediaType } else { "UNKNOWN" }
        bus_type      = if ($pd.BusType) { [string]$pd.BusType } else { "UNKNOWN" }
        size_gb       = if ($pd.Size) { Round2 ([double]$pd.Size / 1GB) } else { $null }
        health        = if ($pd.HealthStatus) { [string]$pd.HealthStatus } else { "UNKNOWN" }
    }
}
if ($physicalDisks.Count -eq 0) { $notes.Add("Get-PhysicalDisk returned no data; physical media/bus type UNKNOWN.") }
$storageInfo = [ordered]@{ volumes = $disks; physical_disks = $physicalDisks }

# ---- Display ----
$monitor = $null
$primary = $null
try { $primary = Get-CimInstance Win32_VideoController | Where-Object { $_.CurrentHorizontalResolution -gt 0 } | Select-Object -First 1 } catch { }
$mon = @()
foreach ($vc in (Get-CimInstance Win32_VideoController)) {
    if ($vc.CurrentHorizontalResolution -gt 0) {
        $mon += [ordered]@{
            adapter = Safe-Str $vc.Name
            width = [int]$vc.CurrentHorizontalResolution
            height = [int]$vc.CurrentVerticalResolution
            refresh_hz = if ($vc.CurrentRefreshRate) { [int]$vc.CurrentRefreshRate } else { $null }
            bits_per_pixel = if ($vc.CurrentBitsPerPixel) { [int]$vc.CurrentBitsPerPixel } else { $null }
        }
    }
}
$panelSize = $null
try {
    $mi = Get-CimInstance -Namespace root\wmi -ClassName WmiMonitorBasicDisplayParams | Select-Object -First 1
    if ($mi) { $panelSize = [ordered]@{ width_cm = [double]$mi.MaxHorizontalImageSize; height_cm = [double]$mi.MaxVerticalImageSize } }
} catch { }
$displayInfo = [ordered]@{ active_modes = $mon; panel_physical = $panelSize }
if ($displayInfo.active_modes.Count -gt 0) {
    $displayInfo.primary = $displayInfo.active_modes[0]
}

# ---- Power plan ----
$powerGuid = "UNKNOWN"
$powerName = "UNKNOWN"
try {
    $out = (& powercfg /getactivescheme) -join " "
    if ($out -match "([0-9a-fA-F-]{36})") { $powerGuid = $Matches[1] }
    if ($out -match "\(([^)]+)\)\s*$") { $powerName = $Matches[1] }
} catch { }
$battery = $null
try {
    $bat = Get-CimInstance Win32_Battery | Select-Object -First 1
    if ($bat) { $battery = [ordered]@{ status = [int]$bat.BatteryStatus; estimated_charge_pct = if ($null -ne $bat.EstimatedChargeRemaining) { [int]$bat.EstimatedChargeRemaining } else { $null }; plug_status = [int]$bat.PowerOnline } }
} catch { }
$powerInfo = [ordered]@{ active_scheme_name = $powerName; active_scheme_guid = $powerGuid; battery = $battery }

# ---- Uptime / scan time ----
$scanTime = (Get-Date).ToString("yyyy-MM-ddTHH:mm:ssK")
$boot = if ($os.LastBootUpTime) { ([datetime]$os.LastBootUpTime).ToString("yyyy-MM-ddTHH:mm:ssK") } else { "UNKNOWN" }

# ---- Checks vs target ----
$checks = @()
function Add-Check([string]$item, [string]$targetv, [string]$actualv, [bool]$match) {
    $script:checks += [ordered]@{ item = $item; target = $targetv; actual = $actualv; status = if ($match) { "MATCH" } else { "DIFF" } }
}
$cpuModel = Safe-Str $cpu.Name
Add-Check "CPU model" $target.cpu $cpuModel ($cpuModel -match "i7-14700HX")
Add-Check "GPU model" $target.gpu (Safe-Str $gpus[0].name) ((Safe-Str $gpus[0].name) -match "RTX 4070")
$vramActual = "UNKNOWN"
if ($nvSnapshot) { $vramActual = $nvSnapshot.vram_total_mib + " MiB" }
Add-Check "GPU VRAM" "8192 MiB (8 GB)" $vramActual ($vramActual -match "^8(1|2)\d\d")
Add-Check "RAM capacity" "16 GB" ($memoryInfo.total_gb_reported.ToString() + " GB") ([math]::Abs([double]$memoryInfo.total_gb_reported - 16) -lt 1.0)
$ramType = "UNKNOWN"
if ($dimms.Count -gt 0) { $ramType = [string]$dimms[0].type }
Add-Check "RAM type" "DDR5" $ramType ($ramType -eq "DDR5")
$diskModel = "UNKNOWN"; $diskBus = "UNKNOWN"; $diskCap = "UNKNOWN"
if ($physicalDisks.Count -gt 0) {
    $d0 = $physicalDisks | Sort-Object size_gb -Descending | Select-Object -First 1
    $diskModel = $d0.friendly_name; $diskBus = $d0.bus_type; $diskCap = [string]$d0.size_gb + " GB"
}
Add-Check "Storage capacity" "1 TB (953.9 GiB class)" $diskCap ($diskCap -match "^9[0-9]\d")
Add-Check "Storage bus" "NVMe" $diskBus ($diskBus -match "NVMe")
Add-Check "System model" $target.device (Safe-Str $cs.Model) ((Safe-Str $cs.Model) -match "83DG" -or (Safe-Str $cs.Model) -match "Y7000P")
$powerOk = ($powerName -match "高性能|High performance|Ultimate|卓越")
Add-Check "Power plan (for benchmarking)" "High performance (expected for consistent runs)" $powerName $powerOk

$report = [ordered]@{
    schema = "dsf.hardware.v1"
    scan_time = $scanTime
    last_boot = $boot
    target = $target
    actual = [ordered]@{
        os = $osInfo
        cpu = $cpuInfo
        gpus = $gpus
        nvidia_smi_snapshot = $nvSnapshot
        memory = $memoryInfo
        storage = $storageInfo
        display = $displayInfo
        power = $powerInfo
    }
    comparison = $checks
    is_target_device = (($checks | Where-Object { $_.status -eq "DIFF" -and $_.item -notmatch "Power plan" }).Count -eq 0)
    limitations = $notes
}

$dir = Split-Path -Parent $OutFile
if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
$json = $report | ConvertTo-Json -Depth 8
if ($Pretty) { $json = $report | ConvertTo-Json -Depth 8 }
[System.IO.File]::WriteAllText($OutFile, $json, (New-Object System.Text.UTF8Encoding($false)))
Write-Output ("Hardware scan written: " + $OutFile)
