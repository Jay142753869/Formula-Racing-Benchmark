# Multi-Agent Engineering Charter & Ownership Boundaries (`AGENTS.md`)

本项目采用主 Agent 协调 + 6 个专业子 Agent 协作架构完成 **Formula Racing Simulator — Phase 0** 技术验证。

## 1. 统一技术规范（只读契约）

所有子 Agent 必须严格遵守主 Agent 预先锁定的以下契约文件，不得私自更改 Schema 或坐标系定义：

- `Configs/coordinate_and_asset_spec.json` — 坐标系转换、真实物理尺寸、材质槽名称、LOD 规格、纹理通道打包规范
- `Configs/cameras.json` — 5 套统一摄像机位姿、垂直/水平 FOV 换算基准、裁剪面、曝光基准
- `Configs/weather_presets.json` — 4 种天气光照参数（太阳高度角、方位角、色温、照度、雾效、湿地粗糙度/积水参数、夜间灯光）
- `Configs/quality_tiers.json` — Performance / Balanced / Quality / Ultra 四档跨引擎对齐画质配置
- `Configs/benchmark_matrix.json` — 统一 CLI 参数契约、测试矩阵（分辨率、车数、天气、视角、预热/采样时长、重复次数）与遥测 CSV/JSON Schema
- `Configs/ablation_matrix.json` — Unity URP / Unity HDRP / UE5 独立消融实验与组合实验定义（含 UE 5.6+ Nanite/VSM 依赖约束）
- `Configs/teams_liveries.json` — 11 支原创车队（22 辆车）的涂装主/副色、哑光/高光比例与车号定义
- `Configs/scoring_rubric.json` — 100 分制引擎选型评分细则（实测前锁定，防止事后修改权重）

## 2. 目录所有权边界（禁止越界修改）

| 角色 | 负责职责 | 独占可写目录 |
| :--- | :--- | :--- |
| **主 Agent (Technical Director)** | 架构设计、接口契约、进度协调、集成验证、冲突解决、Git 提交、最终报告 | `Configs/`, `Docs/`, `README.md`, `AGENTS.md`, `.gitignore` |
| **Agent 1 (Asset Pipeline)** | 原创方程式赛车 LOD0-2、2.25km 赛道与环境建模、PBR 纹理与天空 HDR 生成、资产校验与几何预览 | `Tools/AssetGenerator/`, `SharedAssets/` |
| **Agent 2 (Unity URP)** | Unity 6 URP 工程搭建、自定义沥青/车漆 Shader、场景自动构建、Racing 优化、自动化基准与消融脚本 | `Unity-URP/` |
| **Agent 3 (Unity HDRP)** | Unity 6 HDRP 工程搭建、物理天空/体积云雾/SSR/SSGI/平面反射配置、场景自动构建、自动化基准与消融脚本 | `Unity-HDRP/` |
| **Agent 4 (Unreal Engine 5)** | UE5 C++ 工程搭建、Python Headless 资产导入与材质构建、Lumen/Nanite/VSM/传统烘焙回退、自动化基准与消融子系统 | `Unreal-Engine/` |
| **Agent 5 (Benchmark & Automation)** | 环境检测、项目引导、自动化构建、串行基准调度（PresentMon + nvidia-smi）、数据分析与可视化图表 | `Tools/Benchmark/`, `Tools/Build/`, `Tools/Capture/`, `Tools/Analysis/`, 根目录 `*.ps1` |
| **Agent 6 (Independent Reviewer)** | 独立代码审查、跨引擎 API 合规审查、实验公平性审查、防伪造数据审计（只读权限，输出审计报告供主 Agent 整改） | 只读（通过回复向主 Agent 提交审计意见） |

## 3. 强约束规则

1. **禁止伪造数据**：任何未在本机实际构建运行的引擎或测试项，必须标注 `NOT_TESTED` 或 `N/A`，严禁填写估算或模拟数字冒充实测结果。
2. **串行基准测试**：性能基准脚本必须严格串行执行，严禁并行运行多个游戏引擎或高负载渲染进程。
3. **版权合规**：所有模型、贴图、涂装、广告牌均为 100% 程序化原创，不得包含任何真实商业车队商标或受保护游戏资源。
4. **Windows PowerShell 5.1 兼容**：所有 `.ps1` 脚本必须兼容 Windows PowerShell 5.1 语法（禁止使用 PS7+ 专属语法如 `??`、`&&`、`||`）。
5. **代码语言规范**：所有代码、类名、函数名、变量名、文件路径使用规范英文；技术报告与规划文档使用中文。
