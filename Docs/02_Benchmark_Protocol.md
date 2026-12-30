# Phase 2：统一测试标准与公平性实验协议

> 对应机器可读配置：`Configs/benchmark_matrix.json`、`Configs/ablation_matrix.json`、`Configs/cameras.json`、`Configs/weather_presets.json`、`Configs/quality_tiers.json`、`Configs/scoring_rubric.json`

---

## 1. 跨引擎控制变量规范

为了杜绝“拿 A 引擎低画质比 B 引擎高画质”或“相机视野/车辆轨迹不一致导致视锥剔除失真”等常见评测失公平问题，三个引擎必须严格统一以下控制变量：

1. **共享几何与贴图源**：三引擎均导入 `SharedAssets/` 下完全相同的原创赛车（LOD0/1/2）、2.25 km 赛道（分 6 赛段 `S0–S5`）、环境道具与 2K PBR 纹理及 4 张天空 `.hdr`（仅做材质通道重排：Unity MaskMap vs UE5 ORM，不改变源像素信息）。
2. **坐标系与真实物理尺度**：
   - 统一 `1 m = 真实 1 米`；赛车全长 `5.40 m`、轴距 `3.40 m`、轮径 `0.72 m`。
   - 共享 JSON 轨道使用左手 Y-Up 米制 `(X_right, Y_up, Z_forward)`：Unity 直接 1:1 使用；UE5 通过保定向循环置换 `(X_ue = Z*100, Y_ue = X*100, Z_ue = Y*100, det = +1)` 转换，无手性镜像误差。
3. **垂直 FOV 基准换算**：
   - 以 `Configs/cameras.json` 中的 **Vertical FOV (`vfov_deg`)** 为唯一真值源。
   - UE5 默认按 Horizontal FOV 约束，C++ 相机代码强制按当前视口宽高比实时换算 `hfov = 2 * atan(tan(vfov/2) * aspect)`（例如 T-Cam `vfov=48°` 在 16:10 下精确为 `hfov=70.66°`）。
   - 近/远裁剪面统一为 `0.08 m / 2500.0 m`。
4. **确定性自动驾驶轨迹与速度曲线**：
   - 全部基准测试禁止人工操作，由 `SharedAssets/Tracks/circuit_data.json` 驱动确定性时间步进（固定随机种子 `20260101`），覆盖 `0`（静止展示）、`80`（发卡弯）、`150`（中速弯）、`250`（高速 S 弯）、`320 km/h`（680m 主直道极速）。
5. **独立 Release 构建与外部统一采集**：
   - 严禁使用编辑器视口 FPS 作为结论，全部采集独立打包 Release `.exe`。
   - 关闭 VSync、关闭帧率上限、关闭动态分辨率、基础测试关闭帧生成与超分辨率（内部渲染比例 100%）。
   - 主测试分辨率 `1920 × 1200`（16:10），扩展分辨率 `2560 × 1600`（原生 16:10），辅测 `1920 × 1080`。
   - 串行运行 + 每次测试前 **30 秒预热**（确保 Shader 与流送稳定）+ **60～120 秒正式采样** + 核心组合重复 **3 次**，报告均值与标准差（Mean ± SD），同时将首次冷启动/Shader 编译耗时与稳态运行分开记录。

---

## 2. 四类对照实验设计

| 实验类别 | 目标 | 配置策略 |
| :--- | :--- | :--- |
| **实验 A：统一基础渲染** | 评估各引擎纯栅格基础管线开销 | 相同模型/贴图/天气（正午）/T-Cam/`1920×1200`/关闭光追与体积云，对比 1 车与 22 车 Balanced 基线 |
| **实验 B：相同画质目标** | 对比“达到相近商业观感”时的真实硬件代价 | 允许各引擎用各自最优路径（URP: Forward++SSR+APV; HDRP: SSR+Planar+VolFog; UE5: Lumen SWRT/传统优化）对齐正午/黄昏/阴湿/夜间观感并对比帧率与显存 |
| **实验 C：相同性能预算** | 在 60 FPS (`16.67ms`)、90 FPS (`11.11ms`)、120 FPS (`8.33ms`) 预算内可开启的最高画质 | 通过档位与消融结果反推各预算下能稳定达标（含 1% Low）的最高配置 |
| **实验 D：引擎能力上限** | 观察单机 8GB 显存下的视觉上限 | Ultra 档位：HDRP RTGI/RTR vs UE5 Lumen HWRT vs URP 栅格上限（评估是否触及 VRAM 溢出红线） |

---

## 3. 车辆数量扩展与 CPU 预留测试

分别测试 **1 辆、5 辆、10 辆、22 辆** 赛车（含单车计时、5/10 车跟车、22 车发车密集车群与维修区复杂建筑段）。

> **重要方法论声明**：本阶段多车场景采用确定性预设轨迹模拟 AI 车辆，**主要反映渲染、骨骼/部件变换与场景剔除开销，尚未包含完整 22 车独立四轮轮胎力学、空气动力学与战术 AI 决策计算**。为预估未来逻辑开销，基准脚本额外提供 `--cpu-sim-load 1` 统一合成 CPU 负载选项（每帧固定迭代 22 车物理/气动/射线等价算力），检验 CPU 线程瓶颈余量。

---

## 4. 24 项必采性能指标与跨引擎统计口径说明

| 指标组 | 具体指标 | 采集来源 | 跨引擎口径差异标注 |
| :--- | :--- | :--- | :--- |
| **帧率与帧时间** | Average FPS, 1% Low FPS, 0.1% Low FPS, Avg/P95/P99 Frame Time, Stutter Count (`>33.33ms` 或 `>2×中位数`) | **统一外部 `PresentMon_x64.exe`** (`MsBetweenPresents` / `FrameTime`) | **完全同口径，可直接横向对比** |
| **CPU / GPU 内部耗时** | CPU Frame Time, GPU Frame Time | Unity `ProfilerRecorder` (`Main Thread` / `GPU Frame Time`)；UE5 `FApp::GetDeltaTime` / `GRenderThreadTime` / `GGPUFrameTime` | 内部线程同步点略有差异，需结合 PresentMon 交叉核验 |
| **系统硬件资源** | CPU Usage, GPU Usage, VRAM Usage, RAM Usage, GPU Temperature | 统一外部 `nvidia-smi` (1Hz) + Windows `psutil` 进程树监控 | **完全同口径**（同时区分进程独享与系统总 VRAM） |
| **渲染统计** | Draw Calls, Triangles | Unity `SetPass Calls` / `Batches` / `Triangles Count`；UE5 `GNumDrawCallsRHI` / `GNumPrimitivesDrawnRHI` | **口径不同，不可直接混比**：Unity 需同时列 Batches 与 SetPass Calls；UE5 启用 Nanite 时 RHI Primitives 不等同于传统三角面数，必须单独标注 |
| **工程与冷启动** | Shader Compilation Time, First Launch Time, Scene Loading Time, Build Time, Build Size, Project Disk Usage, Editor RAM/VRAM | 构建脚本计时 + 启动日志时间戳 + 文件系统统计 | 独立记录，不混入稳态帧率 |

---

## 5. 视觉质量 20 项主观/客观评价标准与 100 分最终选型权重

视觉评价覆盖 20 项（0–10 分制），每项必须附带同视角实机截图与缺陷核查（TAA/TSR 重影、铁丝网/标线闪烁、路面摩尔纹、轮胎模糊异常、阴影跳变、反射消失、LOD 突兀、曝光异常），并严格区分客观渲染事实与主观观感。

最终综合选型权重在实验前锁定于 `Configs/scoring_rubric.json`：
- **画面与视觉质量**：25 分
- **实际运行性能**：25 分
- **资源占用与轻量化**：15 分
- **AI Agent 自动化开发能力**：15 分
- **个人开发效率**：10 分
- **长期架构扩展性**：5 分
- **生态与维护成本**：5 分
- **总计**：100 分（未实测项标 `NOT_TESTED`，不计入虚构排名）
