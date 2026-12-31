# 00 · Executive Summary

> 日期：2026-12-30 ｜ 范围：仅技术调研，不修改任何工程/配置/脚本/结果，不做引擎选型结论。
> 详细知识与全部链接见同目录 `01`–`07`。

## 一句话结论

这次调研纠正了三个会直接改变实验解释的“事实前提”，并为后续实现准备了可直接复用的指标口径、公式与开源参考；**在控制变量（场景/相机/镜面/开关生效/采集窗口）对齐之前，当前任何跨引擎帧率或画质排名都不具备结论效力**。

## 最重要的六个发现

1. **URP 17.0（Unity 6000.0）没有内置 SSR/SSGI/体积云/体积雾**（官方功能表 [R01]）。项目 `Docs/01` 与 `quality_tiers.json` 仍按“有 SSR”配置，URP 代码用反射找不到类型时只打日志（[P03][P04]）。结果：URP 侧所有以 SSR 为变量的消融/对照都是空对照，必须在报告里标 `N/A`，或升级到实际带 SSR 的版本并在运行时证明 Pass 存在。
   **同时**：URP 的强项是 Forward+ 多灯、GPU Resident Drawer（需 Forward+ 且 Shader Stripping = Keep All，[R02]）、APV/烘焙、STP/TAA；它的写实上限靠探针与材质，不靠屏幕空间 GI/反射。

2. **UE 5.6 里“项目级关闭 Nanite”会让 VSM 失效**（退回 CSM）。Epic 员工在论坛确认该行为源自 CL#41759390、非有意、无计划正式恢复（[R14]，B 级）。消融矩阵里的 `Nanite=false + VSM` 在 5.6 上测到的不是 VSM；且项目 `.uproject` 的 `EngineAssociation` 为空，UE 实际版本未绑定。

3. **Lumen 与高速赛车存在结构性张力**：软件光追下 Lumen Scene 默认 200 m（可调 800 m），官方文档明确“快速移动相机会让 Lumen Scene 更新滞后、间接光 pop in”（[R11]）；单独使用 Lumen Reflections 必须开硬件光追（[R10]）。所以 GI 在 320 km/h 段与展示位的状态不同，30 s 预热不能保证 GI 稳态。

4. **测量链本身会改变结论**：分析器以 `1000/P99` 定义 1% Low（不是“最慢 1% 帧均值”），0.1% Low 在 60 s 窗口下仅由个位数帧决定；解析 PresentMon 时**不按进程/交换链/呈现模式/同步间隔过滤**、首行未剔除；本机 PresentMon 是 1.9.x 代 CLI，无 `--v2_metrics`，官方 2.x 列名表里也没有其 `FrameTime` 分支所找的列（[R20][R22][P05]）。这些都不是“算错”，而是“口径与防护缺失”，需要写进报告或在分析前拦住。

5. **零成本的高价值核验列**：PresentMon 的 `SyncInterval`（全 0 才证明 VSync 真关）与 `PresentMode`（`Composed:*` vs 独立翻转），可直接验证三端“全屏/窗口化”差异与 VSync 设置是否真的生效。

6. **开源侧有可直接读的高质量参考**：Chrono（BSD-3）的 `ChPac89Tire/ChPac02Tire/ChFialaTire/ChTMeasyTire` 等轮胎实现与 Open-Car-Dynamics（Apache-2.0）的双轨/LSD/气动 C++ 模块，覆盖了从魔术公式到车辆模型的完整链路；GPL 系赛车游戏（VDrift、TORCS、Speed Dreams）只能读思路（`05`）。

## 对三条研发主线的直接输入

- **渲染**：URP 的“写实”靠 APV/烘焙 + Probe + Clear Coat + 接触 AO + STP；HDRP 的湿地优势在 Planar + SSR 组合，但 SSR 需 Asset/Frame/Volume 三层开启且透明不参与（[R03]）；UE 的写实上限在 Lumen/VSM/Nanite，但三者各有明确限制（Nanite 仅 Opaque/Masked、masked 植被可能更慢、VSM 怕动态失效）。
- **优化**：高速预载按 `速度 × 提前时间` 计算（320 km/h ≈ 88.9 m/s）；后视镜是“缩小版重渲”，三端当前镜面数量/尺寸不一致（审计 04）；多车开销主要来自独立材质/贴图与阴影/镜中重复，而非网格本身。
- **物理**：本阶段只给公式、量纲、失败模式与可对照的开源实现；核心风险集中在低速滑移率奇异、联合滑移缺失、载荷转移未回写 Fz、固定步长与数值刚度（`04`）。

## 可信度与边界

- 所有“官方文档结论”都在 2026-12-30 直接抓取并核对（A 级）；Epic 论坛回复为 B 级；Pacejka/Milliken 等教材与 SAE 编号为 C 级（未逐页核对原文，引用时注明）。
- 未做：引擎安装/编译/跑分、任何性能数字测量、任何游戏工程或脚本修改、任何引擎选型建议。
- 所有数据类陈述均可复现：`07_References.md` 给出每个链接、版本锚点与秩级；`03_Benchmark_Methodology.md` §C 给出可直接执行的验收清单。
