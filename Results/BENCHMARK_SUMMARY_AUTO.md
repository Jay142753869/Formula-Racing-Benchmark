# Formula-Racing-Benchmark — 自动统计汇总附录 (`BENCHMARK_SUMMARY_AUTO.md`)

> 生成时间：`2026-12-30 07:05:50 UTC`  
> 已实测完成矩阵单元：**0 / 58**（所有未执行或引擎未安装的条目均严格标注为 `NOT_TESTED`，严禁填入估算值）

## 1. 环境快照摘要（实测采集）

- **CPU**: `Intel(R) Core(TM) i7-14700HX` (20C / 28T)
- **GPU**: `NVIDIA GeForce RTX 4070 Laptop GPU` (Driver `621.14`, VRAM `8188 MiB`)
- **电源方案**: `平衡`
- **就绪度**: Unity URP=`False` | Unity HDRP=`False` | UE5+MSVC=`False` | PresentMon/NVML=`True`

## 2. 核心基准测试矩阵汇总（Core Matrix）

| Test ID | Weather / Cars / Quality / Res | Unity 6 URP (Avg / 1% Low / VRAM) | Unity 6 HDRP (Avg / 1% Low / VRAM) | Unreal Engine 5 (Avg / 1% Low / VRAM) |
| :--- | :--- | :--- | :--- | :--- |
| `EXP_A_BASE_1CAR` | sunny_noon / 1c / balanced / 1920x1200 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| `EXP_A_BASE_22CAR` | sunny_noon / 22c / balanced / 1920x1200 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| `EXP_B_PERF_1CAR` | sunny_noon / 1c / performance / 1920x1200 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| `EXP_B_QUAL_22CAR_WET` | overcast_wet / 22c / quality / 1920x1200 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| `EXP_B_QUAL_22CAR_NIGHT` | night_race / 22c / quality / 1920x1200 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| `EXP_B_BAL_SUNSET` | sunset_dusk / 10c / balanced / 1920x1200 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| `EXP_SCALE_5CAR` | sunny_noon / 5c / balanced / 1920x1200 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| `EXP_SCALE_10CAR` | sunny_noon / 10c / balanced / 1920x1200 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| `EXP_RES_2560_1CAR` | sunny_noon / 1c / balanced / 2560x1600 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| `EXP_RES_2560_22CAR` | sunny_noon / 22c / balanced / 2560x1600 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| `EXP_D_ULTRA_WET` | overcast_wet / 10c / ultra / 1920x1200 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| `EXP_CPU_SIM_22CAR` | sunny_noon / 22c / balanced / 1920x1200 | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |

## 3. 图形特性消融实验增量表（Ablation Study Deltas）

> **UE5 耦合约束说明**：Per UE 5.6+ official documentation, disabling Nanite at project level (r.Nanite.ProjectEnabled=0) automatically disables Virtual Shadow Maps (VSM). Therefore Nanite OFF + CSM fallback is explicitly tracked as a COUPLED experiment, while VSM OFF alone (keeping Nanite ON -> CSM fallback for non-Nanite/fallback meshes) is tested separately.

| Engine | Case ID | Flag | Coupled | Status | Avg FPS | ΔGPU ms | ΔFPS | Δ1% Low | ΔVRAM MB |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Unity 6 URP | `urp_baseline` | `none` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 URP | `urp_no_ssr` | `no_ssr` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 URP | `urp_no_ssao` | `no_ssao` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 URP | `urp_no_clearcoat` | `no_clearcoat` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 URP | `urp_no_probes` | `no_probes` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 URP | `urp_no_baked_gi` | `no_baked_gi` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 HDRP | `hdrp_baseline` | `none` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 HDRP | `hdrp_no_ssr` | `no_ssr` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 HDRP | `hdrp_no_ssgi` | `no_ssgi` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 HDRP | `hdrp_no_ssao` | `no_ssao` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 HDRP | `hdrp_no_vol_fog` | `no_vol_fog` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 HDRP | `hdrp_no_vol_clouds` | `no_vol_clouds` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 HDRP | `hdrp_no_probes` | `no_probes` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unity 6 HDRP | `hdrp_no_clearcoat` | `no_clearcoat` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unreal Engine 5 | `ue5_baseline` | `none` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unreal Engine 5 | `ue5_no_lumen_gi` | `no_lumen_gi` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unreal Engine 5 | `ue5_no_lumen_refl` | `no_lumen_refl` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unreal Engine 5 | `ue5_no_lumen_both` | `no_lumen_both` | YES | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unreal Engine 5 | `ue5_no_vsm` | `no_vsm` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unreal Engine 5 | `ue5_no_nanite_vsm` | `no_nanite_vsm` | YES | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unreal Engine 5 | `ue5_no_vol_clouds` | `no_vol_clouds` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |
| Unreal Engine 5 | `ue5_hwrt_on` | `hwrt_on` | NO | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |

## 4. 跨引擎指标口径差异脚注（Metric Semantics Footnotes）

- **帧率、帧时间与卡顿次数**：统一由外部 `PresentMon_x64.exe` 采集（`Avg FPS = 1000 / mean(ft)`、`1% Low = 1000 / P99(ft)`、`0.1% Low = 1000 / P99.9(ft)`、`Stutter: ft > 33.33ms 或 ft > 2.0 × median(ft)`），**三引擎完全同口径**。
- **VRAM / RAM / GPU 温度**：统一由外部 `nvidia-smi` (1Hz) 与 `psutil` 采集，**三引擎完全同口径**。
- **Unity URP / HDRP 渲染统计**：FPS/FrameTime/Stutter from external PresentMon (apples-to-apples). Draw Calls = Unity Batches/SetPass Calls; Triangles = Unity Triangles Count; CPU/GPU internal times from ProfilerRecorder.
- **Unreal Engine 5 渲染统计**：FPS/FrameTime/Stutter from external PresentMon (apples-to-apples). Draw Calls = GNumDrawCallsRHI; Triangles = GNumPrimitivesDrawnRHI (CAUTION: when Nanite is enabled in Quality/Ultra tiers, RHI Primitives are NOT equivalent to traditional triangle counts and must NOT be compared 1:1 with Unity). CPU/GPU internal times from FApp/GRenderThreadTime/GGPUFrameTime.

## 5. 自动生成图表清单

- 当前无已完成的独立 Release 实测采集数据，因此未生成性能图表（`NOT_TESTED`）。
