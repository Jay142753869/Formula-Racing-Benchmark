# Formula-Racing-Benchmark — Unity 6 LTS (URP) Project

This directory contains the complete, headless-automatable **Unity 6 LTS (6000.x) Universal Render Pipeline (URP)** benchmark project for **Formula-Racing-Benchmark (Phase 0)**.

## Unity 6 Compatibility Notes

- **Unity Version**: Authored for **Unity 6 LTS (`6000.0.x` / `6000.3.x` / `6000.7.x`)**. `Packages/manifest.json` pins `com.unity.render-pipelines.universal` & `com.unity.render-pipelines.core` to `17.0.3` as a Unity 6.0 LTS baseline; when opened in batchmode or interactively by any installed Unity 6000.x Editor, Unity Package Manager automatically resolves the exact bundled URP/Core 17.x minor version matching that editor.
- **TextMeshPro in Unity 6**: In Unity 6, TextMeshPro is integrated into `com.unity.ugui` (`2.0.0`) rather than a conflicting standalone package. All runtime scripts are also completely free of hard TMP dependencies so batchmode compilation never blocks on TMP Essential Resources.
- **GPU Resident Drawer & Forward+**: `ProjectBootstrap.SetupProject` programmatically enforces Linear Color Space, `RenderingMode.ForwardPlus`, `GPUResidentDrawerMode.InstancedDrawing`, `BatchRendererGroup Variants = Keep All`, `Static Batching = OFF`, and `PlayerSettings.enableFrameTimingStats = true` (required so Release builds report real `FrameTimingManager.gpuFrameTime`).
- **Unity 6 URP SSR Compatibility**: Native URP `ScreenSpaceReflection` Renderer Feature (introduced in URP 17.1+/6.1+) is detected and wired via reflection so the project compiles cleanly on both Unity 6.0 LTS (`17.0.x`) and Unity 6.1–6.7+ (`17.1+`) without compile errors.

## Directory Layout

- `Assets/Shaders/`
  - `FormulaAsphaltURP.shader` — SRP Batcher + GPU Resident Drawer + Forward+ asphalt shader with dual-scale anti-tiling, 4-channel vertex-color blending (`R` rubber line, `G` wear/skid marks, `B` puddle depressions, `A` edge grime), dynamic wetness/puddle flattening, and Toksvig-style normal-variance Specular Anti-Aliasing.
  - `FormulaCarPaintURP.shader` — Automotive Clear Coat + metallic flake car paint shader supporting per-team livery colors, gloss/matte ratio, wetness water-film boost, and runtime `no_clearcoat` ablation toggle.
  - `FormulaCarbonURP.shader` — Procedural + textured 2x2 twill carbon fiber weave with anisotropic highlight shift and clear lacquer coat.
- `Assets/Scripts/Runtime/` (`FormulaBenchmark.URP.Runtime.asmdef`)
  - `MiniJson.cs` & `CircuitDataModels.cs` — Zero-dependency strict JSON deserializers matching all 8 locked contracts in `Configs/`.
  - `TrackSpline.cs` — O(log N) binary-search track distance interpolation along `SharedAssets/Tracks/circuit_data.json`.
  - `FormulaCarController.cs` — Deterministic autonomous driving (plus optional `M` manual mode), 4 independent wheel spin/steer pivots, visual suspension heave/pitch/roll, 3-level LOD, and livery/rain-light control.
  - `RaceGridManager.cs` — Spawns 1 / 5 / 10 / 22 cars from `grid_slots` and `teams_liveries.json` across all 6 scenarios.
  - `CameraRigController.cs` — All 5 contract cameras (`tcam`, `cockpit`, `chase`, `trackside`, `showcase`) with exact vertical FOV, `0.08m / 2500m` clip planes, and zero damping in benchmarks.
  - `EnvironmentController.cs` — All 4 weather presets (`sunny_noon`, `sunset_dusk`, `overcast_wet`, `night_race`), ACES Filmic tonemapping, fixed post-exposure, HDRI skybox swap, fog, Forward+ floodlights, and `_GlobalWetness` / `_GlobalPuddleLevel`.
  - `TrackSectorOptimizer.cs` — 6-sector racing visibility/shadow/LOD downgrading behind the lead car, ahead reflection probe pre-warming, and distance-tiered rival car optimization.
  - `AdaptiveMirrorController.cs` — Independent rear-view mirror `RenderTexture` with tier-configurable resolution (`256/384/512`) and throttled refresh rate (`20/30/60 Hz`).
  - `CpuSimulationLoad.cs` — Deterministic 22-car × 4-tire Pacejka/aero/AI CPU headroom simulator (`--cpu-sim-load 1`).
  - `UrpQualityAndAblationController.cs` — Manages `performance / balanced / quality / ultra` URP tiers and all 6 URP ablations (`none`, `no_ssr`, `no_ssao`, `no_clearcoat`, `no_probes`, `no_baked_gi`).
  - `BenchmarkRunner.cs` — Full CLI contract runner, `ProfilerRecorder` + `FrameTimingManager` telemetry logger (`engine_frames.csv` + `run_summary.json`), and 10-shot deterministic PNG capture (`--capture-shots 1`).
- `Assets/Scripts/Editor/` (`FormulaBenchmark.URP.Editor.asmdef`)
  - `UrpAssetPostprocessor.cs` — Deterministic `.obj`/`.glb` and PBR/HDR texture importer settings.
  - `ProjectBootstrap.cs` — Headless `-executeMethod` setup & Windows Release build automation.

## Headless Automation Commands (PowerShell 5.1)

### 1. Project Setup & Scene Generation
```powershell
& "$UnityExe" -batchmode -nographics -quit `
  -projectPath "d:\f1\Formula-Racing-Benchmark\Unity-URP" `
  -executeMethod FormulaBenchmark.URP.Editor.ProjectBootstrap.SetupProject `
  -logFile "d:\f1\Formula-Racing-Benchmark\Results\Logs\unity_urp_setup.log"
```

### 2. Standalone Windows x64 Release Build
```powershell
& "$UnityExe" -batchmode -nographics -quit `
  -projectPath "d:\f1\Formula-Racing-Benchmark\Unity-URP" `
  -executeMethod FormulaBenchmark.URP.Editor.ProjectBootstrap.BuildWindowsRelease `
  -logFile "d:\f1\Formula-Racing-Benchmark\Results\Logs\unity_urp_build.log"
```

### 3. Standalone Benchmark Execution Example
```powershell
& "d:\f1\Formula-Racing-Benchmark\Builds\Unity-URP\FormulaBenchmark_URP.exe" `
  --scenario grid_22 --weather overcast_wet --cars 22 --camera tcam `
  --quality quality --ablation none --width 1920 --height 1200 `
  --warmup 30 --duration 60 --seed 20260101 --cpu-sim-load 0 `
  --output-dir "d:\f1\Formula-Racing-Benchmark\Results\Raw\URP_EXP_B_QUAL_22CAR_WET"
```

### 4. Capture All 10 Deterministic Comparison Screenshots
```powershell
& "d:\f1\Formula-Racing-Benchmark\Builds\Unity-URP\FormulaBenchmark_URP.exe" `
  --quality quality --width 1920 --height 1200 --capture-shots 1 `
  --output-dir "d:\f1\Formula-Racing-Benchmark\Results\Screenshots\Unity-URP"
```
