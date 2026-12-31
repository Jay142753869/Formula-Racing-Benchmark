# Project Slipstream — 核心性能测试与工程优化摘要

> 本文件仅记录引擎工程操作、实测性能瓶颈、已实施优化、未完成项与原始证据索引。  
> 统计分析、图表绘制、HTML 综合报告与硬件/磁盘整理交由 **DSF-1214**；最终独立审计交由 **Codex**。  
> **数据诚信声明**：所有数据均为本机独立 Shipping / Release 构建实机运行采集，零模拟数据；缺失项显式标注 `N/A`。

---

## 1. 测试环境与实际运行 GPU 确认

| 项目 | 实测确认值 |
| :--- | :--- |
| **实际运行 GPU** | NVIDIA GeForce RTX 4070 Laptop GPU（8188 MiB VRAM，驱动 `621.14`，D3D12 直连 `2560×1600 @ 165 Hz` 面板） |
| **CPU / 内存 / 系统** | Intel Core i7-14700HX（20C/28T）/ 15.78 GiB RAM / Windows 11 (`10.0.26300`) |
| **供电与电源方案** | AC 交流供电（`Online`），测试前已切换至 `卓越性能`（`dfdafc7e-1ad9-4a42-b4cc-775f62c1aa81`） |
| **测试前显存基线** | 外部 CUDA 任务释放后，空闲显存 `943–1,399 MiB / 8,188 MiB`；每轮前后均自动执行显存/功耗污染闸门校验 |
| **候选引擎版本** | UE `5.6.1-44394996+++UE5+Release-5.6`（Win64 Shipping）；Unity `6000.0.85f2` + URP `17.0.4`（Win64 Release） |
| **代码版本锚点** | `D:/f1/Formula-Racing-Benchmark`（Git `aa77373`，独立可执行文件 SHA-256 记录于每轮 `run_meta.json`） |
| **Unity HDRP** | 已按职责调整停止新增测试与开发 |

---

## 2. 实际完成的测试

- **统一测试协议**：
  - 独立 Shipping / Release 构建（非 Editor、非 Development），严格串行执行（Windows Mutex 互斥锁）。
  - 关闭 VSync（`vsync=0`）、关闭帧率上限（`fps_cap=0/-1`）、关闭超分辨率与动态分辨率（`ScreenPercentage=100` / `RenderScale=1.0`）、关闭帧生成。
  - 固定驾驶轨迹（跨引擎一致的闭环 `PackReplay`）、固定摄像机（`tcam`，`VFOV=48°`，`HFOV=70.93°`）、固定随机种子（`20260101`）、基础后视镜关闭。
  - 每轮预热 **30 秒** + 正式采集 **60 秒** + 轮间冷却 **5 秒**；所有关键配置重复 **3 次**（单车 `2560×1600` 1 次）。
  - 每轮自动核验 `actual_resolution == requested_resolution == internal_render_resolution`，文件 SHA-256 封存后再写入 `COMPLETE` 标记。

- **已完成矩阵总计：52 轮独立正式采集（全部含 `COMPLETE` 标记）+ 40 张实机 `1920×1200` 截图**：
  - `UE5/Baseline`：13 轮（5 场景，4 个关键场景 ×3 + `2560x1600_1car_sunny` ×1）
  - `UE5/Optimized`：13 轮（同上 5 场景）
  - `URP/Baseline`：13 轮（同上 5 场景）
  - `URP/Optimized`：13 轮（同上 5 场景）
  - `Screenshots/`：每套配置 10 张标准机位/天气/22 车实机 PNG（共 40 张 `1920×1200`）

### 实测原始汇总概览（多轮均值，完整逐帧数据见各目录 `engine_frames.csv` 与 `system_telemetry_window.csv`）

| 引擎 / 配置 | 场景 | 轮数 | Avg FPS | 1% Low (P99) | CPU (ms) | GPU (ms) | Draw Calls | URP SetPass | 进程 RAM 峰值 (MB) | 整卡 / 进程专用 VRAM 峰值 (MB) | GPU 温度峰值 (°C) | GPU 均功耗 (W) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **UE5 / Baseline** | `1920x1200_1car_sunny` | 3 | 85.2 | 52.3 | 1.38 | 11.01 | 129 | N/A | 1391 | 4998 / 3091 | 79.4 | 101.2 |
| **UE5 / Baseline** | `1920x1200_22car_sunny` | 3 | 88.1 | 59.6 | 1.50 | 10.71 | 145 | N/A | 1361 | 5123 / 3099 | 79.8 | 104.7 |
| **UE5 / Baseline** | `2560x1600_1car_sunny` | 1 | 61.9 | 58.6 | 0.69 | 15.90 | 129 | N/A | 1497 | 5192 / 3568 | 81.2 | 116.8 |
| **UE5 / Baseline** | `2560x1600_22car_sunny` | 3 | 57.1 | 44.0 | 1.14 | 17.21 | 145 | N/A | 1421 | 5453 / 3570 | 81.1 | 113.1 |
| **UE5 / Baseline** | `1920x1200_22car_wet` | 3 | 81.3 | 44.6 | 1.36 | 11.64 | 146 | N/A | 1426 | 4925 / 3098 | 81.3 | 108.3 |
| **UE5 / Optimized** | `1920x1200_1car_sunny` | 3 | **160.5** | 68.0 | 0.96 | 5.36 | 240 | N/A | 1053 | 3030 / **912** | 81.5 | 104.3 |
| **UE5 / Optimized** | `1920x1200_22car_sunny` | 3 | **174.7** | **130.6** | 1.25 | **5.46** | 665 | N/A | 1061 | 2708 / **879** | 82.1 | 112.6 |
| **UE5 / Optimized** | `2560x1600_1car_sunny` | 1 | **105.5** | 82.9 | 1.16 | 9.28 | 241 | N/A | 1117 | 3149 / **1117** | 81.5 | 115.3 |
| **UE5 / Optimized** | `2560x1600_22car_sunny` | 3 | **102.8** | **81.7** | 1.21 | **9.53** | 671 | N/A | 1127 | 2978 / **1119** | 81.7 | 113.7 |
| **UE5 / Optimized** | `1920x1200_22car_wet` | 3 | **167.3** | **106.4** | 1.16 | **5.55** | 675 | N/A | 1151 | 2904 / **891** | 82.2 | 111.9 |
| **URP / Baseline** | `1920x1200_1car_sunny` | 3 | 379.1 | 220.1 | 2.64 | 1.41 | 273 | 99.5 | 1053 | 2979 / 780 | 82.8 | 112.1 |
| **URP / Baseline** | `1920x1200_22car_sunny` | 3 | 211.3 | 117.2 | 4.73 | 1.33 | 663 | 364.8 | 1093 | 2982 / 780 | 75.3 | 74.6 |
| **URP / Baseline** | `2560x1600_1car_sunny` | 1 | 261.5 | 164.5 | 3.82 | 3.31 | 274 | 99.7 | 1088 | 3271 / 928 | 84.2 | 116.0 |
| **URP / Baseline** | `2560x1600_22car_sunny` | 3 | 195.7 | 116.2 | 5.12 | 2.48 | 663 | 365.0 | 1106 | 2789 / 927 | 81.4 | 103.7 |
| **URP / Baseline** | `1920x1200_22car_wet` | 3 | 226.5 | 134.9 | 4.41 | 1.27 | 709 | 366.4 | 1097 | 2750 / 781 | 75.8 | 78.1 |
| **URP / Optimized** | `1920x1200_1car_sunny` | 3 | **416.1** | 233.2 | 2.40 | **0.75** | 306 | 82.3 | 1041 | 2929 / 827 | 77.2 | 85.7 |
| **URP / Optimized** | `1920x1200_22car_sunny` | 3 | **344.9** | **207.8** | **2.91** | **0.79** | 760 | **86.0** | 1069 | 3005 / 826 | 75.1 | 76.7 |
| **URP / Optimized** | `2560x1600_1car_sunny` | 1 | **392.7** | 241.6 | 2.54 | **1.85** | 307 | 82.4 | 1041 | 3035 / 925 | 83.6 | 114.1 |
| **URP / Optimized** | `2560x1600_22car_sunny` | 3 | **310.1** | **187.3** | **3.22** | **1.23** | 761 | **86.0** | 1072 | 3200 / 924 | 79.8 | 101.6 |
| **URP / Optimized** | `1920x1200_22car_wet` | 3 | **335.8** | **205.3** | **2.98** | **0.82** | 815 | **86.4** | 1068 | 3111 / 827 | 74.9 | 76.2 |

> 注：UE5 `Draw Calls / Triangles` 口径为 RHI 计数（Nanite 开启时仅统计非 Nanite 图元），不可与 Unity Profiler `Batches / Triangles` 1:1 混比；`run_meta.json` 同时保存了 `1000/P99` 与“最慢 1% 帧均值倒数”两种 1% Low 口径。

---

## 3. 主要性能瓶颈

### Unreal Engine 5.6.1（Baseline）
1. **重度 GPU 瓶颈**：GPU 帧时间 `10.7–17.2 ms`（GPU 利用率 `95–100%`），而 Game Thread 仅 `0.7–1.5 ms`、Render Thread `2.3–5.1 ms`；`2560×1600 22 车` 跌破 60 FPS（均值 `57.1 FPS`）。
2. **显存与管线开销集中于 Lumen + Nanite/VSM + Volumetric Clouds**：
   - 诊断消融实测（1920×1200 22 车）：Lumen GI + 反射约占 `1.63 ms` GPU；Nanite + VSM 约占 `1.95 ms` GPU（22 辆移动赛车每帧导致 VSM 页失效）；默认步进体积云约占 `1.24 ms` GPU；进程专用显存占用高达 `3.09–3.57 GB`（在 8 GB 笔记本显存上余量紧张）。
   - **关键工程发现**：若在 UE 5.6 中保留 Nanite 开启而单独关闭 VSM（`no_vsm`），GPU 帧时间反而恶化至 `22.53 ms`（`43.7 FPS`），必须将 Nanite 与 VSM 联动切换为传统 LOD + CSM。
3. **测试前发现并修复的工程缺陷**：原 UE5 样品未启用 High-DPI 感知（`bAllowHighDPIInGameMode=False`）且强制 `WindowedFullscreen`，在 Windows 150% DPI 缩放的 `2560×1600` 屏幕上将 `1920×1200` 与 `2560×1600` 均静默截断为 `1707×1067`。本次已修复为真正的原生 `1920×1200`（`ExclusiveFullscreen`）与 `2560×1600`（`FullScreenWindow`）。

### Unity 6 URP 17.0.4（Baseline）
1. **22 车场景呈显著 CPU 瓶颈**：22 车下主线程 CPU 耗时从 `2.64 ms` 升至 `4.73–5.12 ms`（GPU 仅 `1.27–2.48 ms`，1920×1200 下 GPU 利用率掉至 `~52%`、功耗掉至 `74–78 W`）。
   - 根因 1：`RaceGridManager.useMaterialPropertyBlock = true` 以及 `FormulaCarController.UpdateRainLightVisual()` 每帧调用 `SetPropertyBlock`，直接导致全部 22 辆车退出 SRP Batcher 与 GPU Resident Drawer 合批路径（SetPass Calls 从 `99.5` 飙升至 `365`）。
   - 根因 2：`TrackSectorOptimizer` / `FormulaCarController.SetDistanceLodTier()` 每帧对 22 辆车 × 4 车轮执行 88 次 `GetComponentsInChildren<Renderer>()` 分配与状态写入。
2. **高分辨率（2560×1600）次级 GPU 开销**：`4096 px / 240 m` 4 级联阴影、全分辨率 SSAO、STP 后处理、以及场景着色器并未采样但每帧强制拷贝的 `RequireOpaqueTexture`（`2560×1600` 单车 GPU `3.31 ms`）。

---

## 4. 实际采用的优化

### UE5 / Optimized（`--quality optimized`，保持云层、湿地反射与原生 100% 分辨率）
- **Lumen → RealTime SkyLight + SSR + Reflection Captures**：关闭软件 Lumen GI/反射，改用 `r.ReflectionMethod=2`、`r.SSR.Quality=3`（全分辨率 `HalfResSceneColor=0`，`MaxRoughness=0.6`）+ 赛道 `SphereReflectionCapture` + 1.30× 校准 `RealTimeCapture SkyLight`（保留车体暗部层次与湿地倒影）。
- **Nanite + VSM → 传统 3 级 LOD + 4 级联 CSM**：关闭 `r.Nanite` 与 `r.Shadow.Virtual.Enable`，启用项目原有 `LOD0/LOD1/LOD2` + `2048 px` 4 级联 CSM，阴影距离从 `240 m` 收紧至 `160 m`。
- **Volumetric Clouds（画质保留优化）**：保持 `r.VolumetricCloud=1`（保留天空云层视觉），通过预算步进采样（`ViewRaySampleMaxCount=48`、`Shadow=12`、`ReflectionSampleCountScale=0.5`、`SkyAO=0`、`StepSizeOnZeroConservativeDensity=2`）大幅降本。
- **Volumetric Fog / Texture Streaming / LOD / Post Processing**：体积雾网格 `8×128 → 16×64`；纹理流送池 `2400 → 2000 MB` + `LimitPoolSizeToVRAM=1` + `MaxAnisotropy=8`；`StaticMeshLODDistanceScale=1.05`；TSR 原生 100% 启用 `R11G11B10=1` 防闪烁历史缓冲；`AO Levels 3→2`、`Bloom 5→4`、`DoF/LensFlare/MotionBlur=0`。
- **实测收益**：22 车晴天 `1920×1200` 提升 **+98.3%**（`88.1 → 174.7 FPS`），`2560×1600` 提升 **+80.0%**（`57.1 → 102.8 FPS`），`1920×1200` 湿地提升 **+105.8%**（`81.3 → 167.3 FPS`），**进程专用显存下降约 70%（`3.1–3.6 GB → 0.88–1.12 GB`）**。

### Unity URP / Optimized（`--quality optimized`，保持 Clear Coat / SSAO / Probes / ACES+Bloom 与原生 RenderScale=1.0）
- **SRP Batcher + GPU Instancing / GPU Resident Drawer 修复**：关闭 `MaterialPropertyBlock`，改为 11 套共享车队材质（`enableInstancing=true`）+ 2 套共享雨灯开关材质，仅在状态变化时切换；缓存车轮 `Renderer[]` 并增加阴影状态脏标记（零每帧分配）。（同时顺带修复了 Baseline 中 `MaterialPropertyBlock` 误将合金轮毂染红的视觉问题。）
- **GPU Resident Drawer 遮挡剔除 & 消除冗余拷贝**：开启 `m_GPUResidentDrawerEnableOcclusionCullingInCameras=1`，关闭未使用的 `m_RequireOpaqueTexture=0`。
- **Shadow Distance / LOD / SSAO / Reflection Probes / Post Processing**：阴影 `4096px/240m → 2048px/160m`（4 级联、Medium PCF）；`LOD Bias 1.35 → 1.0`；SSAO 启用半分辨率下采样（`Downsample=1`、`BlurQuality=Medium`）；AA 从 STP 调整为原生 `TAA Medium`（`RenderScale=1.0`）；Reflection Probes 保持预热常驻，避免过赛段反复启停引发探针重捕卡顿。
- **实测收益**：22 车晴天 `1920×1200` 提升 **+63.2%**（`211.3 → 344.9 FPS`，SetPass 降 **-76.4%**，`365 → 86`），`2560×1600` 提升 **+58.5%**（`195.7 → 310.1 FPS`，GPU 降 **-50.4%**），`1920×1200` 湿地提升 **+48.3%**（`226.5 → 335.8 FPS`）。

---

## 5. 尚未完成的项目（显式标注 N/A 及原因）

1. **PresentMon 外部帧时间 CSV（`presentmon.csv`）**：标注 `N/A`。原因：当前执行终端为非管理员权限且系统账户不在 `Performance Log Users` 组，PresentMon 启动 ETW 追踪返回 `access denied`。本批次全部逐帧数据来自两引擎独立 Shipping/Release 内置 Windows QPC 窗口化遥测（`engine_frames.csv`），辅以 `nvidia-smi` + `psutil` + Windows PDH `GPU Process Memory` 进程显存计数器，已完整覆盖任务书全部 11 项指标。
2. **UE5 DLSS Quality 附加测试**：标注 `N/A`。原因：本机 UE 5.6.1 引擎目录与工程中未安装 NVIDIA DLSS UE5 插件，未以 TSR 超分冒充 DLSS。
3. **Unity URP `render_thread_ms`**：标注 `N/A`。原因：Unity Release 构建下 `ProfilerRecorder("Render Thread")` 返回 0，已按缺失指标标注 `null / N/A`，保留主线程 `cpu_time_ms` 与 `FrameTimingManager.gpuFrameTime`（`gpu_time_ms`）。

---

## 6. 原始数据位置

根目录：`D:/f1/BenchmarkResults/`

- **总索引清单**：`D:/f1/BenchmarkResults/Manifest.json`（含全部 52 轮路径、`COMPLETE` 标记路径、文件 SHA-256、测试设备与指标预览）
- **UE5 原始数据**：
  - `D:/f1/BenchmarkResults/UE5/Baseline/<case_id>_run<N>/`（13 个已完成独立目录，各含 `COMPLETE`）
  - `D:/f1/BenchmarkResults/UE5/Optimized/<case_id>_run<N>/`（13 个已完成独立目录，各含 `COMPLETE`）
- **Unity URP 原始数据**：
  - `D:/f1/BenchmarkResults/URP/Baseline/<case_id>_run<N>/`（13 个已完成独立目录，各含 `COMPLETE`）
  - `D:/f1/BenchmarkResults/URP/Optimized/<case_id>_run<N>/`（13 个已完成独立目录，各含 `COMPLETE`）
- **单轮目录内固定文件**：`engine_frames.csv`、`system_telemetry.csv`、`system_telemetry_window.csv`、`run_summary.json`、`run_meta.json`、`ue5_runtime.log`（或 `unity.log`）、`COMPLETE`
- **实机对比截图（40 张 `1920×1200` PNG）**：`D:/f1/BenchmarkResults/Screenshots/{UE5,URP}/{Baseline,Optimized}/`
- **渲染配置快照（11 份）**：`D:/f1/BenchmarkResults/Configs/`
- **引擎运行日志归档（52 份）**：`D:/f1/BenchmarkResults/Logs/`
