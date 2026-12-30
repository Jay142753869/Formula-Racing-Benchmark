# Formula Racing Benchmark — Unity 6 LTS HDRP Project

This directory contains the complete, headless-automatable **Unity 6 LTS (6000.0.32f1) High Definition Render Pipeline (HDRP 17.0.3)** benchmark project for **Apex Sovereign Circuit**, implementing 100% of the cross-engine contracts defined in `../Configs/`.

## Key HDRP Capabilities Implemented

- **Physically-Based Environment**: `PhysicallyBasedSky` + `HDRISky` cubemap fallback, `VolumetricClouds`, `Fog` (with independent `enableVolumetricFog` ablation), `Exposure` in Fixed physical `EV100` mode (`14.5 / 12.2 / 11.8 / 6.8`), `Tonemapping` (`ACES`), and `Bloom`.
- **Physical Lighting Units**: Sun/Moon directional light in **Lux** (`LightUnit.Lux`), circuit night floodlights in **Lumen** (`LightUnit.Lumen`), and Pit Lane rectangular Area Lights (`LightType.Rectangle`).
- **Reflections & GI**: `ScreenSpaceReflection` (SSR), `GlobalIllumination` (SSGI + guarded DXR RTGI on Ultra), `ScreenSpaceAmbientOcclusion` (SSAO), `ContactShadows`, main-straight `PlanarReflectionProbe` for crisp wet-asphalt reflections, and spline-placed `ReflectionProbe`s.
- **Materials & Custom Asphalt**: Native `HDRP/Lit` (Clear Coat `_MATERIAL_FEATURE_CLEAR_COAT`, MaskMap `R=Metallic, G=AO, B=Detail, A=Smoothness`, Geometric Specular AA), `HDRP/LayeredLit` (vertex-color RGBA tarmac blending), `HDRP/Decal` (braking skidmarks & localized puddles), plus custom `Assets/Shaders/FormulaAsphaltHDRP.shader` with RGBA vertex-color racing-line/wear/puddle/grime blending, `_GlobalWetness`/`_GlobalPuddleLevel`, and screen-space derivative Specular AA.
- **Racing-Specific Optimization**: 6-sector mileage-based preloading/behind-sector downgrade (`TrackSectorOptimizer`), dynamic `PlanarReflectionProbe` mileage gating, independent low-cost `AdaptiveMirrorController` (256/384/512 @ 20/30/60 Hz with stripped HDRP `FrameSettings`), and 3-tier car `LODGroup`s.
- **All 4 Quality Tiers & 8 HDRP Ablations**: `performance`, `balanced`, `quality`, `ultra` (DXR guarded), and `none`, `no_ssr`, `no_ssgi`, `no_ssao`, `no_vol_fog`, `no_vol_clouds`, `no_probes`, `no_clearcoat`.

## Headless Editor Automation

### 1. Project Setup (Import SharedAssets, Build HDRP Assets/Materials/Prefabs/Scene)
```powershell
& "<UnityEditorPath>\Unity.exe" -batchmode -nographics -quit `
  -projectPath "d:\f1\Formula-Racing-Benchmark\Unity-HDRP" `
  -executeMethod FormulaBenchmark.HDRP.Editor.ProjectBootstrap.SetupProject `
  -logFile "d:\f1\Formula-Racing-Benchmark\Results\Logs\unity_hdrp_setup.log"
```
*(Remove `-nographics` if your GPU/driver is needed to initialize HDRP compute shaders during asset import.)*

### 2. Standalone Windows 64-bit Release Build
```powershell
& "<UnityEditorPath>\Unity.exe" -batchmode -quit `
  -projectPath "d:\f1\Formula-Racing-Benchmark\Unity-HDRP" `
  -executeMethod FormulaBenchmark.HDRP.Editor.ProjectBootstrap.BuildWindowsRelease `
  -logFile "d:\f1\Formula-Racing-Benchmark\Results\Logs\unity_hdrp_build.log"
```
Outputs:
- Executable: `..\Builds\Unity-HDRP\FormulaBenchmark_HDRP.exe`
- Build Metrics: `..\Results\Logs\unity_hdrp_build_metrics.json`

## Runtime Benchmark CLI Contract

```powershell
..\Builds\Unity-HDRP\FormulaBenchmark_HDRP.exe `
  --scenario grid_22 --weather overcast_wet --cars 22 --camera tcam `
  --quality quality --ablation none --width 1920 --height 1200 `
  --warmup 30 --duration 60 --seed 20260101 --cpu-sim-load 0 `
  --capture-shots 0 --output-dir "d:\f1\Formula-Racing-Benchmark\Results\RawData\hdrp_run"
```
