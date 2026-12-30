# Formula Racing Simulator — Phase 0
## 游戏引擎选型、写实渲染与轻量化技术验证工程

本仓库为原创 3D 方程式赛车游戏项目的 **Phase 0 引擎与渲染技术验证工程**，用于在同一套原创赛车/赛道资产、同一套相机/轨迹/光照契约与同一套外部帧时间采集体系下，系统评估：

- **方案 A**：Unity 6 LTS + **Universal Render Pipeline (URP)** (C#)
- **方案 B**：Unity 6 LTS + **High Definition Render Pipeline (HDRP)** (C#)
- **方案 C**：**Unreal Engine 5** (5.5 / 5.6 / 5.7+ 稳定版, C++ + Headless Python)

> **关键原则**：所有实测指标必须来自目标机独立 Release 打包运行与外部 `PresentMon` / `nvidia-smi` 采集；未安装引擎或未执行的实验一律明确标注 `NOT_TESTED`，严禁伪造任何性能数据或引擎截图。

---

## 目录结构

```text
Formula-Racing-Benchmark/
├── README.md
├── AGENTS.md                         # 多 Agent 职责与目录边界契约
├── Check-Environment.ps1             # 一键环境检测（硬件/引擎/SDK/PresentMon）
├── Setup-Project.ps1                 # 自动检测并初始化已安装引擎工程
├── Generate-Assets.ps1               # 一键生成全部共享 3D 模型、赛道与 PBR 纹理
├── Build-All.ps1                     # 无人值守打包 Unity URP / HDRP / UE5 Release
├── Run-Benchmarks.ps1                # 串行自动化基准测试 + PresentMon/NVML 采集
├── Generate-Report.ps1               # 统计分析、出图与报告刷新
├── Configs/                          # 跨引擎只读统一契约（坐标系/相机/天气/档位/消融/评分）
├── SharedAssets/                     # 100% 原创程序化赛车(LOD0-2)、2.25km赛道、2K PBR纹理与HDR天空
├── Unity-URP/                        # Unity 6 URP 完整工程源码、自定义Shader与自动化构建脚本
├── Unity-HDRP/                       # Unity 6 HDRP 完整工程源码、Volume配置与自动化构建脚本
├── Unreal-Engine/                    # UE5 C++ 工程、Python Headless 资产/场景导入器与消融子系统
├── Tools/
│   ├── AssetGenerator/               # Python 程序化建模与 PBR 纹理/HDR 天空生成器 + Blender 可选脚本
│   ├── Benchmark/                    # PresentMon/nvidia-smi 采集包装器与串口调度工具
│   ├── Build/                        # 引擎发现器与构建辅助脚本
│   ├── Capture/                      # 截图并排合成与画面检查工具
│   └── Analysis/                     # 统计学分析、绘图引擎与完整单元测试
├── Results/                          # 真实原始采集日志、CSV、截图、图表（未测项不填充假数据）
├── Builds/                           # 独立 Release 打包产物输出目录
└── Docs/                             # Phase 0-10 中文技术文档与选型报告
```

---

## 快速开始（目标机 Windows 11 执行流程）

1. **检查当前环境**：
   ```powershell
   .\Check-Environment.ps1
   ```
2. **生成共享原创资源（无需 Blender，纯 Python 已验证可直接运行）**：
   ```powershell
   .\Generate-Assets.ps1
   ```
3. **安装所需引擎（如尚未安装，建议安装至 D 盘，当前 D 盘可用 178.6 GB）**：
   - Unity Hub + Unity 6 LTS（如 `6000.0.x` / `6000.3.x` / `6000.7.x`），勾选 Windows Build Support (IL2CPP / Mono)。
   - Unreal Engine 5（5.5 / 5.6 / 5.7，通过本机已安装的 Epic Games Launcher 安装）+ Visual Studio 2022（勾选 `使用 C++ 的桌面开发` 与 `使用 C++ 的游戏开发`）。
4. **自动初始化工程并构建独立 Release 包**：
   ```powershell
   .\Setup-Project.ps1
   .\Build-All.ps1
   ```
5. **串行执行完整基准测试、截图抓取与消融实验（请先切换高性能电源模式并关闭后台高显存应用）**：
   ```powershell
   .\Run-Benchmarks.ps1
   ```
6. **自动汇总数据、生成对比图表并刷新报告**：
   ```powershell
   .\Generate-Report.ps1
   ```

---

## 核心文档索引

- [00_Environment.md](Docs/00_Environment.md) — 实测执行环境审计、磁盘/显存基线与阻塞项说明
- [01_Technical_Research.md](Docs/01_Technical_Research.md) — Unity 6 URP/HDRP 与 UE5.5–5.7 官方图形管线与自动化深度调研
- [02_Benchmark_Protocol.md](Docs/02_Benchmark_Protocol.md) — 统一测试协议、公平性控制变量、实验 A/B/C/D 与 100 分评分细则
- [03_Asset_Design.md](Docs/03_Asset_Design.md) — 原创方程式赛车、Apex Sovereign Circuit 赛道与 PBR 纹理设计及几何验收
- [04_URP_Report.md](Docs/04_URP_Report.md) — Unity URP 工程实现、优化策略与测试状态报告
- [05_HDRP_Report.md](Docs/05_HDRP_Report.md) — Unity HDRP 工程实现、优化策略与测试状态报告
- [06_UE5_Report.md](Docs/06_UE5_Report.md) — Unreal Engine 5 工程实现、回退兼容性与测试状态报告
- [07_Ablation_Study.md](Docs/07_Ablation_Study.md) — 图形特性消融实验设计、耦合依赖与实测占位表
- [08_Automation_Report.md](Docs/08_Automation_Report.md) — AI Agent 全链路自动化开发友好度评估与实测闭环
- [09_Optimization_Guide.md](Docs/09_Optimization_Guide.md) — 面向 8GB VRAM / 16GB RAM 的赛车专用轻量化渲染优化指南
- [10_Final_Recommendation.md](Docs/10_Final_Recommendation.md) — 最终技术选型分析、未完成项清单与下一步验证路线
