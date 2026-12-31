# Formula Racing Simulator — Phase 0
## 游戏引擎选型、写实渲染与轻量化技术验证工程

本仓库为原创 3D 方程式赛车游戏项目的 **Phase 0 引擎与渲染技术验证工程**，用于在同一套原创赛车/赛道资产、同一套相机/轨迹/光照契约与同一套外部帧时间采集体系下，系统评估：

- **方案 A**：Unity 6 LTS + **Universal Render Pipeline (URP)** (C#)
- **方案 B**：Unity 6 LTS + **High Definition Render Pipeline (HDRP)** (C#)
- **方案 C**：**Unreal Engine 5** (5.5 / 5.6 / 5.7+ 稳定版, C++ + Headless Python)

> **关键原则**：所有实测指标必须来自目标机独立 Release 打包运行与外部 `PresentMon` / `nvidia-smi` 采集；未安装引擎或未执行的实验一律明确标注 `NOT_TESTED`，严禁伪造任何性能数据或引擎截图。

---

## Phase 0 最终结论（已归档 · 2026-12-31）

已完成 **52 轮 / 20 组** 目标机实测（`Lenovo Legion Y7000P IRX9` / `i7-14700HX` / `RTX 4070 Laptop 8GB` / `16GB DDR5`），全部通过 DSF 12 项完整性检查（0 异常），并正式拍板引擎选型：

- **最终选型**：**Unreal Engine 5.6.1**（锁定实测通过的 **`UE5 Optimized`** 传统延迟管线：关闭 Nanite / VSM / Lumen，保留全分辨率 SSR 湿地倒影、预算步进体积云、RealTime SkyLight 与 2048px 4 级联 CSM）。
- **核心性能结果（22 车同屏，T-Cam）**：
  - `UE5 Optimized`：1920×1200 晴天 **174.7 FPS**（湿地 **167.3 FPS**）、2560×1600 晴天 **102.8 FPS**，进程专用显存仅 **0.88–1.12 GB**（整卡 **2.7–3.0 GB**）。
  - `URP Optimized`（对比基线）：1920×1200 晴天 **344.9 FPS**、2560×1600 晴天 **310.1 FPS**，但 6000.0 URP 缺少原生 SSR 与体积云，实机湿地/黄昏画面氛围明显弱于 `UE5 Optimized`。
- **选型理由**：产品定位为对标 **EA F1** 的高沉浸拟真向 Simcade 赛车游戏，强调真实赛道风景、黄昏/雨战氛围、F1 直播级 HUD/MFD 与轮胎衰减进站策略。`UE5 Optimized` 在本机已验证兼顾写实氛围与高帧率，因此正式采用 UE5 并清理本地 Unity 工程（Unity 源码仍完整保留于 Git 历史提交 `24792bb` 中）。

### 归档资料索引
- **DSF 性能与磁盘离线报告**：[Analysis/DSF/Report.html](Analysis/DSF/Report.html) ｜ [Analysis/DSF/CODEX_BRIEFING.md](Analysis/DSF/CODEX_BRIEFING.md) ｜ [Analysis/DSF/Results/Disk_Analysis.md](Analysis/DSF/Results/Disk_Analysis.md)
- **UE5 实测汇总与截图**：[BenchmarkResults/SUMMARY.md](BenchmarkResults/SUMMARY.md) ｜ [BenchmarkResults/Screenshots/UE5/](BenchmarkResults/Screenshots/UE5/)
- **技术调研与开源清单**：[Research/DSF/00_Executive_Summary.md](Research/DSF/00_Executive_Summary.md) ｜ [Analysis/DSF/Research/UE5.md](Analysis/DSF/Research/UE5.md) ｜ [Research/DSF_UE5_OpenSource_Prompt.md](Research/DSF_UE5_OpenSource_Prompt.md)
- **游戏核心策划案（GDD）**：[Docs/GDD/策划.txt](Docs/GDD/策划.txt) ｜ [Docs/GDD/code_artifact.md](Docs/GDD/code_artifact.md)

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
3. **安装所需引擎（如尚未安装，建议安装至 D 盘，安装前复核剩余空间）**：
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
- [08_Automation_Report.md](Docs/08_Automation_Report.md) — 采集、复算与当前验证边界

分引擎报告、实测消融、优化建议和最终选型待构建与实验完成后补充。
