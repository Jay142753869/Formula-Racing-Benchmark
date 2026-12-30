#Requires -Version 5.1
<#
.SYNOPSIS
    Shared Engine, Toolchain, and Hardware Discovery Helper for Formula-Racing-Benchmark.
.DESCRIPTION
    Windows PowerShell 5.1 compatible discovery library used by Check-Environment.ps1,
    Setup-Project.ps1, Build-All.ps1, and Run-Benchmarks.ps1.
    Detects Unity Hub / Unity 6 Editors, Unreal Engine 5 installations, Visual Studio 2022 + MSVC,
    NVIDIA PresentMon, nvidia-smi, Python, Git, Blender, RenderDoc, and full hardware/power/VRAM telemetry.
.NOTES
    Strict Windows PowerShell 5.1 syntax: no ??, no ternary ?:, no && or ||, no 3-arg Join-Path.
#>

[CmdletBinding()]
param(
    [switch]$AsJson,
    [string]$ToolchainRepoRoot = ''
)

Set-StrictMode -Version Latest

function Resolve-BenchmarkRepoRoot {
    param([string]$ExplicitRoot = '')
    if (-not [string]::IsNullOrWhiteSpace($ExplicitRoot) -and (Test-Path -LiteralPath $ExplicitRoot)) {
        return (Resolve-Path -LiteralPath $ExplicitRoot).Path
    }
    if (-not [string]::IsNullOrWhiteSpace($PSScriptRoot)) {
        $toolsDir = Split-Path -Parent $PSScriptRoot
        $candidate = Split-Path -Parent $toolsDir
        if (Test-Path -LiteralPath (Join-Path $candidate 'Configs\benchmark_matrix.json')) {
            return (Resolve-Path -LiteralPath $candidate).Path
        }
    }
    $cwd = (Get-Location).Path
    if (Test-Path -LiteralPath (Join-Path $cwd 'Configs\benchmark_matrix.json')) {
        return $cwd
    }
    return $cwd
}

function Write-Utf8NoBomFile {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Content
    )
    $parent = Split-Path -Parent $Path
    if (-not [string]::IsNullOrWhiteSpace($parent) -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, $Content, $utf8NoBom)
}

function Test-PathSafe {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path)) { return $false }
    try {
        return (Test-Path -LiteralPath $Path -ErrorAction SilentlyContinue)
    }
    catch {
        return $false
    }
}

function ConvertTo-SafeDouble {
    param([object]$Value)
    if ($null -eq $Value) { return $null }
    $str = ([string]$Value).Trim()
    if ([string]::IsNullOrWhiteSpace($str)) { return $null }
    if ($str -match 'N/A|Not Supported|Unknown') { return $null }
    $parsed = 0.0
    if ([double]::TryParse($str, [System.Globalization.NumberStyles]::Float, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$parsed)) {
        return $parsed
    }
    return $null
}

function Get-DirectorySizeMB {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -LiteralPath $Path)) {
        return 0.0
    }
    try {
        $sum = (Get-ChildItem -LiteralPath $Path -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum
        if ($null -eq $sum) { return 0.0 }
        return [math]::Round(($sum / 1MB), 2)
    }
    catch {
        return 0.0
    }
}

function Find-UnityHubAndEditors {
    $hubPaths = @(
        'C:\Program Files\Unity Hub\Unity Hub.exe',
        'D:\Program Files\Unity Hub\Unity Hub.exe',
        'D:\Unity Hub\Unity Hub.exe',
        (Join-Path $env:LOCALAPPDATA 'Programs\Unity Hub\Unity Hub.exe')
    )

    $hubExe = $null
    foreach ($candidate in $hubPaths) {
        if (Test-PathSafe $candidate) {
            $hubExe = $candidate
            break
        }
    }

    if ($null -eq $hubExe) {
        $regPaths = @(
            'HKLM:\SOFTWARE\Unity Technologies\Hub',
            'HKLM:\SOFTWARE\WOW6432Node\Unity Technologies\Hub',
            'HKCU:\SOFTWARE\Unity Technologies\Hub'
        )
        foreach ($rp in $regPaths) {
            if (Test-PathSafe $rp) {
                try {
                    $props = Get-ItemProperty -LiteralPath $rp -ErrorAction SilentlyContinue
                    if ($null -ne $props -and $null -ne $props.InstallLocation) {
                        $cand = Join-Path $props.InstallLocation 'Unity Hub.exe'
                        if (Test-PathSafe $cand) {
                            $hubExe = $cand
                            break
                        }
                    }
                }
                catch { }
            }
        }
    }

    $foundExeSet = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
    $editors = New-Object System.Collections.ArrayList

    $addEditor = {
        param([string]$ExePath, [string]$SourceTag)
        if (-not (Test-PathSafe $ExePath)) { return }
        $resolved = (Resolve-Path -LiteralPath $ExePath).Path
        if ($foundExeSet.Contains($resolved)) { return }
        [void]$foundExeSet.Add($resolved)

        $editorDir = Split-Path -Parent $resolved
        $versionDir = Split-Path -Parent $editorDir
        $versionFolderName = Split-Path -Leaf $versionDir
        $fileVer = $null
        try {
            $vi = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($resolved)
            $fileVer = $vi.ProductVersion
        }
        catch { }

        $versionStr = $versionFolderName
        if ($versionStr -notmatch '^\d+\.\d+') {
            if (-not [string]::IsNullOrWhiteSpace($fileVer)) {
                $versionStr = $fileVer
            }
        }

        $isUnity6 = ($versionStr -match '^6000\.') -or ($fileVer -match '^6000\.')
        $winSupportPath = Join-Path $editorDir 'Data\PlaybackEngines\WindowsStandaloneSupport'
        $hasWinSupport = Test-PathSafe $winSupportPath
        $il2cppPath = Join-Path $winSupportPath 'Variations\win64_player_nondevelopment_il2cpp'
        $monoPath = Join-Path $winSupportPath 'Variations\win64_player_nondevelopment_mono'

        $obj = [PSCustomObject]@{
            version                   = $versionStr
            file_version              = $fileVer
            exe_path                  = $resolved
            is_unity_6                = $isUnity6
            has_windows_build_support = $hasWinSupport
            has_il2cpp_support        = (Test-PathSafe $il2cppPath)
            has_mono_support          = (Test-PathSafe $monoPath)
            source                    = $SourceTag
        }
        [void]$editors.Add($obj)
    }

    # 1. Unity Hub editors.json / editors-v2.json in %APPDATA%\UnityHub
    if (-not [string]::IsNullOrWhiteSpace($env:APPDATA)) {
        $hubConfigDir = Join-Path $env:APPDATA 'UnityHub'
        $jsonFiles = @(
            (Join-Path $hubConfigDir 'editors.json'),
            (Join-Path $hubConfigDir 'editors-v2.json')
        )
        foreach ($jf in $jsonFiles) {
            if (Test-PathSafe $jf) {
                try {
                    $raw = Get-Content -LiteralPath $jf -Raw -Encoding UTF8
                    if (-not [string]::IsNullOrWhiteSpace($raw)) {
                        $parsed = $raw | ConvertFrom-Json
                        if ($null -ne $parsed) {
                            # Handle v2 { schema_version, data: [...] }
                            if ($null -ne $parsed.PSObject.Properties['data']) {
                                foreach ($entry in $parsed.data) {
                                    if ($null -ne $entry.location) {
                                        foreach ($loc in @($entry.location)) {
                                            if ($loc -like '*Unity.exe') {
                                                & $addEditor $loc "UnityHub:$((Split-Path -Leaf $jf))"
                                            }
                                            else {
                                                & $addEditor (Join-Path $loc 'Editor\Unity.exe') "UnityHub:$((Split-Path -Leaf $jf))"
                                                & $addEditor (Join-Path $loc 'Unity.exe') "UnityHub:$((Split-Path -Leaf $jf))"
                                            }
                                        }
                                    }
                                }
                            }
                            else {
                                # Handle v1 dictionary keyed by version string
                                foreach ($prop in $parsed.PSObject.Properties) {
                                    $val = $prop.Value
                                    if ($null -ne $val -and $null -ne $val.PSObject.Properties['location']) {
                                        foreach ($loc in @($val.location)) {
                                            if ($loc -like '*Unity.exe') {
                                                & $addEditor $loc "UnityHub:$((Split-Path -Leaf $jf))"
                                            }
                                            else {
                                                & $addEditor (Join-Path $loc 'Editor\Unity.exe') "UnityHub:$((Split-Path -Leaf $jf))"
                                                & $addEditor (Join-Path $loc 'Unity.exe') "UnityHub:$((Split-Path -Leaf $jf))"
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                catch { }
            }
        }
    }

    # 2. Directory scans on C: and D:
    $scanRoots = @(
        'C:\Program Files\Unity\Hub\Editor',
        'D:\Program Files\Unity\Hub\Editor',
        'D:\Unity\Hub\Editor',
        'C:\Unity\Hub\Editor'
    )
    foreach ($root in $scanRoots) {
        if (Test-PathSafe $root) {
            Get-ChildItem -LiteralPath $root -Directory -ErrorAction SilentlyContinue | ForEach-Object {
                & $addEditor (Join-Path $_.FullName 'Editor\Unity.exe') "DirScan:$root"
            }
        }
    }

    $wildcardRoots = @('C:\Unity*', 'D:\Unity*')
    foreach ($pattern in $wildcardRoots) {
        Get-Item -Path $pattern -ErrorAction SilentlyContinue | Where-Object { $_.PSIsContainer } | ForEach-Object {
            $base = $_.FullName
            & $addEditor (Join-Path $base 'Editor\Unity.exe') "WildcardScan:$pattern"
            Get-ChildItem -LiteralPath $base -Directory -ErrorAction SilentlyContinue | ForEach-Object {
                & $addEditor (Join-Path $_.FullName 'Editor\Unity.exe') "WildcardScan:$pattern"
                $subEditorRoot = Join-Path $_.FullName 'Editor'
                if (Test-PathSafe $subEditorRoot) {
                    Get-ChildItem -LiteralPath $subEditorRoot -Directory -ErrorAction SilentlyContinue | ForEach-Object {
                        & $addEditor (Join-Path $_.FullName 'Editor\Unity.exe') "WildcardScan:$pattern"
                    }
                }
            }
        }
    }

    $editorArray = @($editors.ToArray())
    $unity6Editors = @($editorArray | Where-Object { $_.is_unity_6 })
    $preferredUnity6 = $null
    if ($unity6Editors.Count -gt 0) {
        $preferredUnity6 = ($unity6Editors | Sort-Object -Property version -Descending | Select-Object -First 1)
    }

    return [PSCustomObject]@{
        unity_hub_installed   = ($null -ne $hubExe)
        unity_hub_path        = $hubExe
        editors_total         = $editorArray.Count
        unity6_count          = $unity6Editors.Count
        preferred_unity6_exe  = $(if ($null -ne $preferredUnity6) { $preferredUnity6.exe_path } else { $null })
        preferred_unity6_ver  = $(if ($null -ne $preferredUnity6) { $preferredUnity6.version } else { $null })
        editors               = $editorArray
    }
}

function Find-UE5Installations {
    $foundRootSet = New-Object 'System.Collections.Generic.HashSet[string]' ([System.StringComparer]::OrdinalIgnoreCase)
    $installs = New-Object System.Collections.ArrayList

    $addUE5 = {
        param([string]$RootPath, [string]$VersionHint, [string]$SourceTag)
        if (-not (Test-PathSafe $RootPath)) { return }
        $resolved = (Resolve-Path -LiteralPath $RootPath).Path
        if ($foundRootSet.Contains($resolved)) { return }

        $editorCmd = Join-Path $resolved 'Engine\Binaries\Win64\UnrealEditor-Cmd.exe'
        $editorGui = Join-Path $resolved 'Engine\Binaries\Win64\UnrealEditor.exe'
        $runUat = Join-Path $resolved 'Engine\Build\BatchFiles\RunUAT.bat'
        if (-not (Test-PathSafe $editorCmd) -and -not (Test-PathSafe $runUat)) {
            return
        }
        [void]$foundRootSet.Add($resolved)

        $ver = $VersionHint
        $buildVerFile = Join-Path $resolved 'Engine\Build\Build.version'
        if (Test-PathSafe $buildVerFile) {
            try {
                $bv = Get-Content -LiteralPath $buildVerFile -Raw -Encoding UTF8 | ConvertFrom-Json
                if ($null -ne $bv -and $null -ne $bv.MajorVersion) {
                    $ver = "$($bv.MajorVersion).$($bv.MinorVersion).$($bv.PatchVersion)"
                }
            }
            catch { }
        }
        if ([string]::IsNullOrWhiteSpace($ver)) {
            $ver = Split-Path -Leaf $resolved
        }

        $isUE5 = ($ver -match '^5\.') -or ($resolved -match 'UE_5\.')
        $obj = [PSCustomObject]@{
            version          = $ver
            is_ue5           = $isUE5
            root_path        = $resolved
            editor_cmd_path  = $(if (Test-PathSafe $editorCmd) { $editorCmd } else { $null })
            editor_gui_path  = $(if (Test-PathSafe $editorGui) { $editorGui } else { $null })
            run_uat_path     = $(if (Test-PathSafe $runUat) { $runUat } else { $null })
            source           = $SourceTag
        }
        [void]$installs.Add($obj)
    }

    # Check Epic Games Launcher presence
    $launcherExe = $null
    $launcherCandidates = @(
        'C:\Program Files (x86)\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe',
        'C:\Program Files (x86)\Epic Games\Launcher\Portal\Binaries\Win32\EpicGamesLauncher.exe',
        'D:\Program Files (x86)\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe'
    )
    foreach ($lc in $launcherCandidates) {
        if (Test-PathSafe $lc) {
            $launcherExe = $lc
            break
        }
    }
    if ($null -eq $launcherExe) {
        if (Test-PathSafe 'C:\Program Files (x86)\Epic Games\Launcher') {
            $launcherExe = 'C:\Program Files (x86)\Epic Games\Launcher'
        }
        elseif (Test-PathSafe 'HKLM:\SOFTWARE\WOW6432Node\Epic Games\EpicGamesLauncher') {
            $launcherExe = 'EpicGamesLauncher (Registry)'
        }
    }

    # 1. LauncherInstalled.dat
    $launcherDat = 'C:\ProgramData\Epic\UnrealEngineLauncher\LauncherInstalled.dat'
    if (Test-PathSafe $launcherDat) {
        try {
            $datJson = Get-Content -LiteralPath $launcherDat -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($null -ne $datJson -and $null -ne $datJson.InstallationList) {
                foreach ($item in $datJson.InstallationList) {
                    $appName = [string]$item.AppName
                    $loc = [string]$item.InstallLocation
                    if ($appName -match '^UE_5' -or $loc -match 'UE_5') {
                        & $addUE5 $loc ([string]$item.AppVersion) 'LauncherInstalled.dat'
                    }
                }
            }
        }
        catch { }
    }

    # 2. Registry HKLM:\SOFTWARE\EpicGames\Unreal Engine\*
    $ueRegRoot = 'HKLM:\SOFTWARE\EpicGames\Unreal Engine'
    if (Test-PathSafe $ueRegRoot) {
        Get-ChildItem -LiteralPath $ueRegRoot -ErrorAction SilentlyContinue | ForEach-Object {
            try {
                $props = Get-ItemProperty -LiteralPath $_.PSPath -ErrorAction SilentlyContinue
                if ($null -ne $props -and $null -ne $props.PSObject.Properties['InstalledDirectory']) {
                    & $addUE5 ([string]$props.InstalledDirectory) $_.PSChildName 'Registry:HKLM'
                }
            }
            catch { }
        }
    }

    $ueCuBuilds = 'HKCU:\SOFTWARE\Epic Games\Unreal Engine\Builds'
    if (Test-PathSafe $ueCuBuilds) {
        try {
            $props = Get-ItemProperty -LiteralPath $ueCuBuilds -ErrorAction SilentlyContinue
            foreach ($p in $props.PSObject.Properties) {
                if ($p.Name -notlike 'PS*') {
                    & $addUE5 ([string]$p.Value) '' 'Registry:HKCU'
                }
            }
        }
        catch { }
    }

    # 3. Direct folder scans
    $dirPatterns = @(
        'C:\Program Files\Epic Games\UE_5.*',
        'D:\Epic Games\UE_5.*',
        'D:\Program Files\Epic Games\UE_5.*',
        'D:\UE_5.*',
        'C:\UE_5.*'
    )
    foreach ($pat in $dirPatterns) {
        Get-Item -Path $pat -ErrorAction SilentlyContinue | Where-Object { $_.PSIsContainer } | ForEach-Object {
            & $addUE5 $_.FullName $_.Name "DirScan:$pat"
        }
    }

    $installArray = @($installs.ToArray())
    $ue5List = @($installArray | Where-Object { $_.is_ue5 })
    $preferred = $null
    if ($ue5List.Count -gt 0) {
        $preferred = ($ue5List | Sort-Object -Property version -Descending | Select-Object -First 1)
    }

    return [PSCustomObject]@{
        epic_launcher_installed = ($null -ne $launcherExe)
        epic_launcher_path      = $launcherExe
        launcher_dat_exists     = (Test-PathSafe $launcherDat)
        ue5_count               = $ue5List.Count
        preferred_ue5_root      = $(if ($null -ne $preferred) { $preferred.root_path } else { $null })
        preferred_ue5_version   = $(if ($null -ne $preferred) { $preferred.version } else { $null })
        preferred_editor_cmd    = $(if ($null -ne $preferred) { $preferred.editor_cmd_path } else { $null })
        preferred_run_uat       = $(if ($null -ne $preferred) { $preferred.run_uat_path } else { $null })
        installations           = $installArray
    }
}

function Find-VisualStudio2022 {
    $vswhereCandidates = @(
        'C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe',
        'C:\Program Files\Microsoft Visual Studio\Installer\vswhere.exe'
    )
    $vswherePath = $null
    foreach ($cand in $vswhereCandidates) {
        if (Test-PathSafe $cand) {
            $vswherePath = $cand
            break
        }
    }

    $instances = New-Object System.Collections.ArrayList
    $clExePath = $null
    $msbuildPath = $null

    if ($null -ne $vswherePath) {
        try {
            $jsonOut = & $vswherePath -products * -version '[17.0,18.0)' -format json 2>$null
            if (-not [string]::IsNullOrWhiteSpace(($jsonOut -join "`n"))) {
                $parsed = ($jsonOut -join "`n") | ConvertFrom-Json
                foreach ($inst in @($parsed)) {
                    $instPath = [string]$inst.installationPath
                    $clCand = $null
                    if (-not [string]::IsNullOrWhiteSpace($instPath)) {
                        $msvcDir = Join-Path $instPath 'VC\Tools\MSVC'
                        if (Test-PathSafe $msvcDir) {
                            $latestVer = Get-ChildItem -LiteralPath $msvcDir -Directory -ErrorAction SilentlyContinue | Sort-Object Name -Descending | Select-Object -First 1
                            if ($null -ne $latestVer) {
                                $testCl = Join-Path $latestVer.FullName 'bin\Hostx64\x64\cl.exe'
                                if (Test-PathSafe $testCl) {
                                    $clCand = $testCl
                                    if ($null -eq $clExePath) { $clExePath = $testCl }
                                }
                            }
                        }
                        $msCand = Join-Path $instPath 'MSBuild\Current\Bin\MSBuild.exe'
                        if ((Test-PathSafe $msCand) -and ($null -eq $msbuildPath)) {
                            $msbuildPath = $msCand
                        }
                    }
                    [void]$instances.Add([PSCustomObject]@{
                        display_name      = [string]$inst.displayName
                        version           = [string]$inst.installationVersion
                        installation_path = $instPath
                        has_msvc_cl       = ($null -ne $clCand)
                        cl_exe_path       = $clCand
                    })
                }
            }
        }
        catch { }
    }

    # Fallback scan if vswhere returned nothing
    if ($null -eq $clExePath) {
        $fallbackRoots = @(
            'C:\Program Files\Microsoft Visual Studio\2022',
            'C:\Program Files (x86)\Microsoft Visual Studio\2022',
            'D:\Program Files\Microsoft Visual Studio\2022',
            'D:\Visual Studio\2022'
        )
        foreach ($fr in $fallbackRoots) {
            if (Test-PathSafe $fr) {
                $clHits = Get-ChildItem -LiteralPath $fr -Filter 'cl.exe' -Recurse -ErrorAction SilentlyContinue | Where-Object { $_.FullName -like '*Hostx64\x64\cl.exe' }
                $firstHit = $clHits | Select-Object -First 1
                if ($null -ne $firstHit) {
                    $clExePath = $firstHit.FullName
                    break
                }
            }
        }
    }

    if ($null -eq $clExePath) {
        $cmdCl = Get-Command 'cl.exe' -ErrorAction SilentlyContinue
        if ($null -ne $cmdCl) {
            $clExePath = $cmdCl.Source
        }
    }

    $instArray = @($instances.ToArray())
    return [PSCustomObject]@{
        vswhere_path    = $vswherePath
        vs2022_found    = ($instArray.Count -gt 0)
        msvc_cl_found   = ($null -ne $clExePath)
        msvc_cl_path    = $clExePath
        msbuild_path    = $msbuildPath
        instances       = $instArray
    }
}

function Find-PresentMon {
    $candidates = @(
        'C:\Program Files\NVIDIA Corporation\FrameViewSDK\bin\PresentMon_x64.exe',
        'C:\Program Files\NVIDIA Corporation\FrameView\PresentMon_x64.exe',
        'C:\Program Files\Intel\PresentMon\PresentMon.exe',
        'C:\Program Files\Intel\PresentMon\PresentMon_x64.exe'
    )

    $exePath = $null
    foreach ($c in $candidates) {
        if (Test-PathSafe $c) {
            $exePath = $c
            break
        }
    }

    if ($null -eq $exePath) {
        $cmd = Get-Command 'PresentMon_x64.exe', 'PresentMon.exe', 'PresentMon*.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -ne $cmd) {
            $exePath = $cmd.Source
        }
    }

    $ver = $null
    if ($null -ne $exePath) {
        try {
            $vi = [System.Diagnostics.FileVersionInfo]::GetVersionInfo($exePath)
            $ver = $vi.FileVersion
            if ([string]::IsNullOrWhiteSpace($ver)) { $ver = $vi.ProductVersion }
        }
        catch { }
    }

    return [PSCustomObject]@{
        installed = ($null -ne $exePath)
        exe_path  = $exePath
        version   = $ver
    }
}

function Find-CliTool {
    param(
        [Parameter(Mandatory = $true)][string]$CommandName,
        [string[]]$ExtraPaths = @(),
        [string[]]$VersionArgs = @('--version')
    )
    $path = $null
    $cmd = Get-Command $CommandName -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $cmd) {
        $path = $cmd.Source
    }
    if ($null -eq $path) {
        foreach ($p in $ExtraPaths) {
            if ($p -like '*`**') {
                $hit = Get-Item -Path $p -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
                if ($null -ne $hit) {
                    $path = $hit.FullName
                    break
                }
            }
            elseif (Test-PathSafe $p) {
                $path = $p
                break
            }
        }
    }

    $verLine = $null
    if ($null -ne $path -and $VersionArgs.Count -gt 0) {
        try {
            $out = & $path @VersionArgs 2>&1 | Select-Object -First 1
            if ($null -ne $out) {
                $verLine = ([string]$out).Trim()
            }
        }
        catch { }
    }

    return [PSCustomObject]@{
        installed = ($null -ne $path)
        exe_path  = $path
        version   = $verLine
    }
}

function Get-PowerPlanInfo {
    $guid = $null
    $name = 'Unknown'
    $raw = ''
    try {
        $raw = (& powercfg /getactivescheme 2>&1 | Out-String).Trim()
        if ($raw -match '([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})') {
            $guid = $Matches[1].ToLowerInvariant()
        }
        if ($raw -match '\(([^)]+)\)') {
            $name = $Matches[1].Trim()
        }
    }
    catch { }

    $isBalancedOrSaver = ($guid -eq '381b4222-f694-41f0-9685-ff5bb260df2e') -or ($guid -eq 'a1841308-3541-4fab-bc81-f71556f20b4a') -or ($name -match '平衡|Balanced|节能|Power saver')
    $isHighPerf = ($guid -eq '8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c') -or ($guid -eq 'e9a42b02-d5df-448d-aa00-03f14749eb61') -or ($name -match '高性能|High performance|卓越|Ultimate|野兽|Performance')

    return [PSCustomObject]@{
        guid                 = $guid
        name                 = $name
        raw_output           = $raw
        is_high_performance  = $isHighPerf
        power_plan_warning   = $isBalancedOrSaver
    }
}

function Get-CimSafe {
    param(
        [Parameter(Mandatory = $true)][string]$ClassName,
        [string]$Filter = ''
    )
    try {
        if ([string]::IsNullOrWhiteSpace($Filter)) {
            return @(Get-CimInstance -ClassName $ClassName -ErrorAction Stop)
        }
        return @(Get-CimInstance -ClassName $ClassName -Filter $Filter -ErrorAction Stop)
    }
    catch {
        return @()
    }
}

function Get-HardwareSnapshot {
    $os = (Get-CimSafe -ClassName 'Win32_OperatingSystem') | Select-Object -First 1
    $cs = (Get-CimSafe -ClassName 'Win32_ComputerSystem') | Select-Object -First 1
    $cpu = (Get-CimSafe -ClassName 'Win32_Processor') | Select-Object -First 1
    $gpus = @(Get-CimSafe -ClassName 'Win32_VideoController')

    $devMfg = $(if ($null -ne $cs) { $cs.Manufacturer } else { $null })
    $devModel = $(if ($null -ne $cs) { $cs.Model } else { $null })
    if ([string]::IsNullOrWhiteSpace($devMfg) -or [string]::IsNullOrWhiteSpace($devModel)) {
        try {
            $bios = Get-ItemProperty -LiteralPath 'HKLM:\HARDWARE\DESCRIPTION\System\BIOS' -ErrorAction SilentlyContinue
            if ($null -ne $bios) {
                if ([string]::IsNullOrWhiteSpace($devMfg) -and $null -ne $bios.PSObject.Properties['SystemManufacturer']) { $devMfg = [string]$bios.SystemManufacturer }
                if ([string]::IsNullOrWhiteSpace($devModel) -and $null -ne $bios.PSObject.Properties['SystemProductName']) { $devModel = [string]$bios.SystemProductName }
            }
        }
        catch { }
    }

    $osCaption = $(if ($null -ne $os) { $os.Caption } else { $null })
    $osVersion = $(if ($null -ne $os) { $os.Version } else { [System.Environment]::OSVersion.Version.ToString() })
    $osBuild = $(if ($null -ne $os) { $os.BuildNumber } else { [string][System.Environment]::OSVersion.Version.Build })
    $osArch = $(if ($null -ne $os) { $os.OSArchitecture } else { $(if ([System.Environment]::Is64BitOperatingSystem) { '64-bit' } else { '32-bit' }) })
    if ([string]::IsNullOrWhiteSpace($osCaption)) {
        try {
            $cv = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -ErrorAction SilentlyContinue
            if ($null -ne $cv) {
                $prodName = $(if ($null -ne $cv.PSObject.Properties['ProductName']) { [string]$cv.ProductName } else { 'Windows' })
                $buildNum = $(if ($null -ne $cv.PSObject.Properties['CurrentBuildNumber']) { [string]$cv.CurrentBuildNumber } else { $osBuild })
                $osBuild = $buildNum
                if ([int]$buildNum -ge 22000 -and $prodName -match 'Windows 10') {
                    $prodName = $prodName -replace 'Windows 10', 'Windows 11'
                }
                $osCaption = $prodName
            }
        }
        catch { }
    }

    $cpuName = $(if ($null -ne $cpu) { $cpu.Name.Trim() } else { $null })
    $cpuCores = $(if ($null -ne $cpu) { $cpu.NumberOfCores } else { $null })
    $cpuLogical = $(if ($null -ne $cpu) { $cpu.NumberOfLogicalProcessors } else { [System.Environment]::ProcessorCount })
    if ([string]::IsNullOrWhiteSpace($cpuName)) {
        try {
            $cp0 = Get-ItemProperty -LiteralPath 'HKLM:\HARDWARE\DESCRIPTION\System\CentralProcessor\0' -ErrorAction SilentlyContinue
            if ($null -ne $cp0 -and $null -ne $cp0.PSObject.Properties['ProcessorNameString']) {
                $cpuName = ([string]$cp0.ProcessorNameString).Trim()
            }
        }
        catch { }
    }

    if ($null -eq $cpuCores) {
        try {
            $pyCmdTmp = Get-Command 'python' -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($null -ne $pyCmdTmp) {
                $physOut = & $pyCmdTmp.Source -c "import psutil; print(psutil.cpu_count(logical=False) or '')" 2>$null
                if ($physOut -match '^\d+$') {
                    $cpuCores = [int]$physOut
                }
            }
        }
        catch { }
    }

    $ramTotalGB = $null
    $ramFreeGB = $null
    if ($null -ne $os) {
        $ramTotalGB = [math]::Round(($os.TotalVisibleMemorySize / 1MB), 2)
        $ramFreeGB = [math]::Round(($os.FreePhysicalMemory / 1MB), 2)
    }
    else {
        try {
            Add-Type -AssemblyName Microsoft.VisualBasic -ErrorAction SilentlyContinue
            $ci = New-Object Microsoft.VisualBasic.Devices.ComputerInfo
            $ramTotalGB = [math]::Round(($ci.TotalPhysicalMemory / 1GB), 2)
            $ramFreeGB = [math]::Round(($ci.AvailablePhysicalMemory / 1GB), 2)
        }
        catch { }
    }

    # Disk space C: and D: (prefer native .NET DriveInfo - zero WMI/CIM privileges needed)
    $disks = [ordered]@{}
    foreach ($driveId in @('C:', 'D:')) {
        try {
            $di = New-Object System.IO.DriveInfo($driveId)
            if ($di.IsReady) {
                $disks[$driveId] = [PSCustomObject]@{
                    total_gb = [math]::Round(($di.TotalSize / 1GB), 2)
                    free_gb  = [math]::Round(($di.AvailableFreeSpace / 1GB), 2)
                    used_gb  = [math]::Round((($di.TotalSize - $di.AvailableFreeSpace) / 1GB), 2)
                }
            }
        }
        catch {
            $ld = (Get-CimSafe -ClassName 'Win32_LogicalDisk' -Filter "DeviceID='$driveId'") | Select-Object -First 1
            if ($null -ne $ld) {
                $disks[$driveId] = [PSCustomObject]@{
                    total_gb = [math]::Round(($ld.Size / 1GB), 2)
                    free_gb  = [math]::Round(($ld.FreeSpace / 1GB), 2)
                    used_gb  = [math]::Round((($ld.Size - $ld.FreeSpace) / 1GB), 2)
                }
            }
        }
    }

    # NVIDIA GPU telemetry via nvidia-smi
    $nvSmiCmd = Get-Command 'nvidia-smi' -ErrorAction SilentlyContinue | Select-Object -First 1
    $gpuName = $null
    $gpuDriver = $null
    $vramTotalMiB = $null
    $vramUsedMiB = $null
    $vramFreeMiB = $null
    $gpuUtilPct = $null
    $gpuTempC = $null
    $gpuPowerW = $null

    if ($null -ne $nvSmiCmd) {
        try {
            $smiLine = & $nvSmiCmd.Source --query-gpu=name,driver_version,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu,power.draw --format=csv,noheader,nounits 2>$null | Select-Object -First 1
            if (-not [string]::IsNullOrWhiteSpace($smiLine)) {
                $parts = $smiLine -split ','
                if ($parts.Count -ge 8) {
                    $gpuName = $parts[0].Trim()
                    $gpuDriver = $parts[1].Trim()
                    $vramTotalMiB = ConvertTo-SafeDouble $parts[2]
                    $vramUsedMiB = ConvertTo-SafeDouble $parts[3]
                    $vramFreeMiB = ConvertTo-SafeDouble $parts[4]
                    $gpuUtilPct = ConvertTo-SafeDouble $parts[5]
                    $gpuTempC = ConvertTo-SafeDouble $parts[6]
                    $gpuPowerW = ConvertTo-SafeDouble $parts[7]
                }
            }
        }
        catch { }
    }

    if ([string]::IsNullOrWhiteSpace($gpuName) -and $gpus.Count -gt 0) {
        $discreteGpu = $gpus | Where-Object { $_.Name -match 'NVIDIA|AMD|Radeon|GeForce|RTX' } | Select-Object -First 1
        if ($null -eq $discreteGpu) { $discreteGpu = $gpus[0] }
        $gpuName = $discreteGpu.Name
        $gpuDriver = $discreteGpu.DriverVersion
    }

    $displayRes = $null
    $displayHz = $null
    $activeDisplay = $gpus | Where-Object { $null -ne $_.CurrentHorizontalResolution -and $_.CurrentHorizontalResolution -gt 0 } | Select-Object -First 1
    if ($null -ne $activeDisplay) {
        $displayRes = "$($activeDisplay.CurrentHorizontalResolution)x$($activeDisplay.CurrentVerticalResolution)"
        $displayHz = $activeDisplay.CurrentRefreshRate
    }
    if ([string]::IsNullOrWhiteSpace($displayRes) -or $null -eq $displayHz) {
        try {
            if (-not ('FormulaBenchmark.Win32Display' -as [type])) {
                $win32Code = @'
using System;
using System.Runtime.InteropServices;

namespace FormulaBenchmark {
    public static class Win32Display {
        private const int ENUM_CURRENT_SETTINGS = -1;

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        public struct DEVMODEW {
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)]
            public string dmDeviceName;
            public ushort dmSpecVersion;
            public ushort dmDriverVersion;
            public ushort dmSize;
            public ushort dmDriverExtra;
            public uint dmFields;
            public int dmPositionX;
            public int dmPositionY;
            public uint dmDisplayOrientation;
            public uint dmDisplayFixedOutput;
            public short dmColor;
            public short dmDuplex;
            public short dmYResolution;
            public short dmTTOption;
            public short dmCollate;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)]
            public string dmFormName;
            public ushort dmLogPixels;
            public uint dmBitsPerPel;
            public uint dmPelsWidth;
            public uint dmPelsHeight;
            public uint dmDisplayFlags;
            public uint dmDisplayFrequency;
            public uint dmICMMethod;
            public uint dmICMIntent;
            public uint dmMediaType;
            public uint dmDitherType;
            public uint dmReserved1;
            public uint dmReserved2;
            public uint dmPanningWidth;
            public uint dmPanningHeight;
        }

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern bool EnumDisplaySettingsW(string lpszDeviceName, int iModeNum, ref DEVMODEW lpDevMode);

        public static uint[] GetPrimaryPhysicalMode() {
            DEVMODEW dm = new DEVMODEW();
            dm.dmSize = (ushort)Marshal.SizeOf(typeof(DEVMODEW));
            if (EnumDisplaySettingsW(null, ENUM_CURRENT_SETTINGS, ref dm) && dm.dmPelsWidth > 0 && dm.dmPelsHeight > 0) {
                return new uint[] { dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency };
            }
            return null;
        }
    }
}
'@
                Add-Type -TypeDefinition $win32Code -Language CSharp -ErrorAction Stop | Out-Null
            }
            $mode = [FormulaBenchmark.Win32Display]::GetPrimaryPhysicalMode()
            if ($null -ne $mode -and $mode.Length -ge 3) {
                $displayRes = "$($mode[0])x$($mode[1])"
                if ($mode[2] -gt 0) {
                    $displayHz = [int]$mode[2]
                }
            }
        }
        catch { }
    }

    $vramUsedPct = $null
    $highIdleVramWarning = $false
    if ($null -ne $vramUsedMiB -and $null -ne $vramTotalMiB -and $vramTotalMiB -gt 0) {
        $vramUsedPct = [math]::Round((100.0 * $vramUsedMiB / $vramTotalMiB), 1)
        if ($vramUsedMiB -gt 2560.0) {
            $highIdleVramWarning = $true
        }
    }

    $powerPlan = Get-PowerPlanInfo

    return [PSCustomObject]@{
        device_manufacturer    = $devMfg
        device_model           = $devModel
        os_caption             = $osCaption
        os_version             = $osVersion
        os_build               = $osBuild
        os_arch                = $osArch
        cpu_name               = $cpuName
        cpu_cores              = $cpuCores
        cpu_logical_processors = $cpuLogical
        ram_total_gb           = $ramTotalGB
        ram_free_gb            = $ramFreeGB
        gpu_name               = $gpuName
        gpu_driver             = $gpuDriver
        vram_total_mib         = $vramTotalMiB
        vram_used_mib          = $vramUsedMiB
        vram_free_mib          = $vramFreeMiB
        vram_used_pct          = $vramUsedPct
        high_idle_vram_warning = $highIdleVramWarning
        gpu_util_pct           = $gpuUtilPct
        gpu_temp_c             = $gpuTempC
        gpu_power_w            = $gpuPowerW
        display_resolution     = $displayRes
        display_refresh_hz     = $displayHz
        disks                  = $disks
        power_plan             = $powerPlan
    }
}

function Test-PythonPackages {
    param([string]$PythonExe)
    $result = [ordered]@{
        numpy      = $false
        PIL        = $false
        matplotlib = $false
        pandas     = $false
        psutil     = $false
        scipy      = $false
    }
    if ([string]::IsNullOrWhiteSpace($PythonExe) -or -not (Test-Path -LiteralPath $PythonExe)) {
        return [PSCustomObject]$result
    }
    $code = "import importlib, json; mods=['numpy','PIL','matplotlib','pandas','psutil','scipy']; print(json.dumps({m: (importlib.util.find_spec(m) is not None) for m in mods}))"
    try {
        $out = & $PythonExe -c $code 2>$null
        if (-not [string]::IsNullOrWhiteSpace($out)) {
            $parsed = $out | ConvertFrom-Json
            foreach ($k in @($result.Keys)) {
                $result[$k] = [bool]$parsed.$k
            }
        }
    }
    catch { }
    return [PSCustomObject]$result
}

function Resolve-UnityExecuteMethod {
    param(
        [Parameter(Mandatory = $true)][string]$ProjectDir,
        [Parameter(Mandatory = $true)][string]$MethodName,
        [Parameter(Mandatory = $true)][string]$FallbackFullMethod
    )
    $assetsDir = Join-Path $ProjectDir 'Assets'
    if (Test-PathSafe $assetsDir) {
        # Discover ALL Editor directories recursively under Assets\ (including Assets\Editor and Assets\Scripts\Editor)
        $editorDirs = New-Object System.Collections.ArrayList
        $directEditor = Join-Path $assetsDir 'Editor'
        if (Test-PathSafe $directEditor) {
            [void]$editorDirs.Add($directEditor)
        }
        Get-ChildItem -LiteralPath $assetsDir -Directory -Recurse -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -ieq 'Editor' } |
            ForEach-Object {
                if (-not $editorDirs.Contains($_.FullName)) {
                    [void]$editorDirs.Add($_.FullName)
                }
            }

        foreach ($edDir in $editorDirs) {
            $csFiles = Get-ChildItem -LiteralPath $edDir -Filter '*.cs' -Recurse -File -ErrorAction SilentlyContinue | Sort-Object Name
            foreach ($f in $csFiles) {
                try {
                    $content = Get-Content -LiteralPath $f.FullName -Raw -Encoding UTF8
                    if ($content -match ("public\s+static\s+(?:void|int)\s+" + [regex]::Escape($MethodName) + "\s*\(")) {
                        $ns = ''
                        if ($content -match 'namespace\s+([A-Za-z0-9_.]+)') {
                            $ns = $Matches[1]
                        }
                        $cls = ''
                        if ($content -match 'public\s+(?:static\s+|partial\s+)?class\s+([A-Za-z0-9_]+)') {
                            $cls = $Matches[1]
                        }
                        if (-not [string]::IsNullOrWhiteSpace($cls)) {
                            if (-not [string]::IsNullOrWhiteSpace($ns)) {
                                return "$ns.$cls.$MethodName"
                            }
                            return "$cls.$MethodName"
                        }
                    }
                }
                catch { }
            }
        }
    }
    return $FallbackFullMethod
}

function Resolve-UE5ProjectPaths {
    param([Parameter(Mandatory = $true)][string]$RepoRoot)
    $ueDir = Join-Path $RepoRoot 'Unreal-Engine'
    $uproject = $null
    $setupScript = $null

    if (Test-Path -LiteralPath $ueDir) {
        $upHit = Get-ChildItem -LiteralPath $ueDir -Filter '*.uproject' -File -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -ne $upHit) {
            $uproject = $upHit.FullName
        }

        $preferredScripts = @(
            (Join-Path $ueDir 'Scripts\setup_ue5_project.py'),
            (Join-Path $ueDir 'Content\Python\setup_ue5_project.py'),
            (Join-Path $ueDir 'Python\setup_ue5_project.py')
        )
        foreach ($cand in $preferredScripts) {
            if (Test-Path -LiteralPath $cand) {
                $setupScript = $cand
                break
            }
        }
        if ($null -eq $setupScript) {
            $pyHit = Get-ChildItem -LiteralPath $ueDir -Filter 'setup_ue5_project.py' -Recurse -File -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($null -ne $pyHit) {
                $setupScript = $pyHit.FullName
            }
        }
    }

    return [PSCustomObject]@{
        project_dir  = $ueDir
        uproject     = $uproject
        setup_script = $setupScript
    }
}

function Resolve-PackagedExecutable {
    param(
        [Parameter(Mandatory = $true)][string]$RepoRoot,
        [Parameter(Mandatory = $true)][ValidateSet('unity_urp', 'unity_hdrp', 'ue5')][string]$EngineKey
    )
    $buildsRoot = Join-Path $RepoRoot 'Builds'
    if ($EngineKey -eq 'unity_urp') {
        $searchDirs = @(
            (Join-Path $buildsRoot 'Unity-URP'),
            (Join-Path $buildsRoot 'UnityURP')
        )
        foreach ($d in $searchDirs) {
            if (Test-Path -LiteralPath $d) {
                $exe = Get-ChildItem -LiteralPath $d -Filter '*.exe' -Recurse -File -ErrorAction SilentlyContinue |
                    Where-Object { $_.Name -notmatch 'UnityCrashHandler|CrashReport' } |
                    Select-Object -First 1
                if ($null -ne $exe) { return $exe.FullName }
            }
        }
        return $null
    }
    elseif ($EngineKey -eq 'unity_hdrp') {
        $searchDirs = @(
            (Join-Path $buildsRoot 'Unity-HDRP'),
            (Join-Path $buildsRoot 'UnityHDRP')
        )
        foreach ($d in $searchDirs) {
            if (Test-Path -LiteralPath $d) {
                $exe = Get-ChildItem -LiteralPath $d -Filter '*.exe' -Recurse -File -ErrorAction SilentlyContinue |
                    Where-Object { $_.Name -notmatch 'UnityCrashHandler|CrashReport' } |
                    Select-Object -First 1
                if ($null -ne $exe) { return $exe.FullName }
            }
        }
        return $null
    }
    else {
        $searchDirs = @(
            (Join-Path $buildsRoot 'UE5'),
            (Join-Path $buildsRoot 'Unreal-Engine')
        )
        foreach ($d in $searchDirs) {
            if (Test-Path -LiteralPath $d) {
                $allExes = @(Get-ChildItem -LiteralPath $d -Filter '*.exe' -Recurse -File -ErrorAction SilentlyContinue |
                    Where-Object { $_.Name -notmatch 'CrashReportClient|UnrealCEFSubProcess|UEPrereqSetup|EpicWebHelper' })
                # Prefer Binaries\Win64\*-Win64-Shipping.exe or Development.exe directly for PresentMon exact process name
                $shipping = $allExes | Where-Object { $_.FullName -match 'Binaries\\Win64\\.*Win64-(Shipping|Development)\.exe$' } | Select-Object -First 1
                if ($null -ne $shipping) { return $shipping.FullName }
                $fallback = $allExes | Select-Object -First 1
                if ($null -ne $fallback) { return $fallback.FullName }
            }
        }
        return $null
    }
}

function Get-ToolchainInventory {
    param([string]$RepoRoot = '')
    $root = Resolve-BenchmarkRepoRoot -ExplicitRoot $RepoRoot

    $unity = Find-UnityHubAndEditors
    $ue5 = Find-UE5Installations
    $vs2022 = Find-VisualStudio2022
    $presentMon = Find-PresentMon
    $nvidiaSmi = Find-CliTool -CommandName 'nvidia-smi' -VersionArgs @('--query-gpu=driver_version', '--format=csv,noheader')
    $pythonTool = Find-CliTool -CommandName 'python' -VersionArgs @('--version')
    $gitTool = Find-CliTool -CommandName 'git' -VersionArgs @('--version')
    $blenderTool = Find-CliTool -CommandName 'blender' -ExtraPaths @(
        'C:\Program Files\Blender Foundation\Blender*\blender.exe',
        'D:\Program Files\Blender Foundation\Blender*\blender.exe',
        'D:\Blender*\blender.exe'
    ) -VersionArgs @('--version')
    $renderDocTool = Find-CliTool -CommandName 'renderdoccmd' -ExtraPaths @(
        'C:\Program Files\RenderDoc\renderdoccmd.exe',
        'D:\Program Files\RenderDoc\renderdoccmd.exe'
    ) -VersionArgs @('--version')

    $pyPkgs = Test-PythonPackages -PythonExe $pythonTool.exe_path
    $hardware = Get-HardwareSnapshot

    $unity6Ready = ($unity.unity6_count -gt 0)
    $ue5Ready = ($ue5.ue5_count -gt 0) -and ($vs2022.msvc_cl_found)
    $assetGenReady = ($pythonTool.installed) -and ($pyPkgs.numpy) -and ($pyPkgs.PIL) -and ($pyPkgs.scipy)
    $captureReady = ($presentMon.installed) -and ($nvidiaSmi.installed) -and ($pythonTool.installed) -and ($pyPkgs.psutil)
    $analysisReady = ($pythonTool.installed) -and ($pyPkgs.numpy) -and ($pyPkgs.pandas) -and ($pyPkgs.matplotlib) -and ($pyPkgs.PIL)

    $warnings = New-Object System.Collections.ArrayList
    if ($hardware.high_idle_vram_warning) {
        [void]$warnings.Add("HIGH_IDLE_VRAM: Current idle GPU VRAM usage is $($hardware.vram_used_mib) MiB / $($hardware.vram_total_mib) MiB ($($hardware.vram_used_pct)%), exceeding the 2560 MiB (2.5 GB) pre-benchmark threshold. Close Wallpaper Engine / browsers before benchmarking.")
    }
    if ($hardware.power_plan.power_plan_warning) {
        [void]$warnings.Add("BALANCED_POWER_PLAN: Active Windows power plan is '$($hardware.power_plan.name)' ($($hardware.power_plan.guid)). Switch to High Performance / Ultimate Performance and keep AC plugged in before running benchmarks.")
    }
    if (-not $unity6Ready) {
        [void]$warnings.Add("UNITY6_NOT_INSTALLED: No Unity 6 (6000.x) Editor detected. Unity-URP and Unity-HDRP headless setup/build/benchmark are blocked until installed.")
    }
    if ($ue5.ue5_count -eq 0) {
        [void]$warnings.Add("UE5_NOT_INSTALLED: No Unreal Engine 5.x installation detected (Epic Launcher installed=$($ue5.epic_launcher_installed)). UE5 setup/build/benchmark are blocked until installed.")
    }
    if (-not $vs2022.msvc_cl_found) {
        [void]$warnings.Add("VS2022_MSVC_NOT_INSTALLED: Visual Studio 2022 MSVC C++ compiler (cl.exe) not found. Required for UE5 C++ compilation and Unity IL2CPP builds.")
    }

    $urpExe = Resolve-PackagedExecutable -RepoRoot $root -EngineKey 'unity_urp'
    $hdrpExe = Resolve-PackagedExecutable -RepoRoot $root -EngineKey 'unity_hdrp'
    $ue5Exe = Resolve-PackagedExecutable -RepoRoot $root -EngineKey 'ue5'

    return [PSCustomObject]@{
        schema_version = '1.0.0'
        timestamp_utc  = (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')
        repo_root      = $root
        hardware       = $hardware
        toolchains     = [PSCustomObject]@{
            unity        = $unity
            ue5          = $ue5
            vs2022_msvc  = $vs2022
            presentmon   = $presentMon
            nvidia_smi   = $nvidiaSmi
            python       = $pythonTool
            python_pkgs  = $pyPkgs
            git          = $gitTool
            blender      = $blenderTool
            renderdoccmd = $renderDocTool
        }
        packaged_builds = [PSCustomObject]@{
            unity_urp  = [PSCustomObject]@{ built = ($null -ne $urpExe); exe_path = $urpExe }
            unity_hdrp = [PSCustomObject]@{ built = ($null -ne $hdrpExe); exe_path = $hdrpExe }
            ue5        = [PSCustomObject]@{ built = ($null -ne $ue5Exe); exe_path = $ue5Exe }
        }
        readiness = [PSCustomObject]@{
            asset_generation    = $assetGenReady
            unity_urp_editor    = $unity6Ready
            unity_hdrp_editor   = $unity6Ready
            ue5_editor_and_cpp  = $ue5Ready
            presentmon_nvml     = $captureReady
            analysis_and_charts = $analysisReady
        }
        warnings = @($warnings.ToArray())
    }
}

# Only execute direct output if invoked directly (not dot-sourced)
if ($MyInvocation.InvocationName -ne '.') {
    $inv = Get-ToolchainInventory -RepoRoot $ToolchainRepoRoot
    if ($AsJson) {
        $inv | ConvertTo-Json -Depth 10
    }
    else {
        $inv | Format-List
    }
}
