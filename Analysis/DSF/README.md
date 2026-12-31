# Project Slipstream · DSF 性能分析与技术支持

> 独立分析目录，**只读现有工程/配置/性能数据/日志**，所有写入均限制在 `Analysis/DSF/` 内。
> 未修改游戏工程、引擎配置、原始数据；未启动 Unity/UE5；未执行性能测试；未删除、卸载或清理任何文件。
> 数据快照：2026-12-31 18:1x（+08:00）。Neon 仍在跑测，性能结果以最新一次 `analyze.py → validate.py → report.py` 为准。

## 1. 交付物

```text
Analysis/DSF/
├── README.md                 本文件
├── Report.html               离线单文件中文报告（深色赛车风格，无 CDN/外部请求，支持筛选）
├── CODEX_BRIEFING.md         给 Codex 的 ≤2000 中文字符交接简报
├── Scripts/
│   ├── hardware_scan.ps1     硬件/系统/电源计划检测 → Results/Hardware.json
│   ├── disk_scan.ps1         磁盘扫描启动器（调用 disk_scan_core.py）
│   ├── disk_scan_core.py     只读磁盘扫描核心（stdlib；硬链接去重/簇对齐/符号链接跳过）
│   ├── dsf_bench.py          测试目录自动发现、Manifest 适配、指标计算、分组统计
│   ├── analyze.py            正式测试统计 → Performance.csv / Performance_Runs.csv / Analysis_Index.json
│   ├── validate.py           完整性检查 → Data_Quality.json
│   ├── report.py             图表 + 离线 HTML 报告 → Charts/*.svg、Report.html、Results/Report_Data.json
│   └── report_template.html  报告模板（内联 CSS/JS，无外部资源）
├── Tests/
│   ├── test_analysis.py      16 个单元/集成测试（unittest）
│   ├── TEST_RESULTS.md       实际运行记录
│   └── Fixtures/             独立模拟夹具（禁止混入正式结果；被工具排除）
├── Results/
│   ├── Hardware.json
│   ├── Disk_Usage.csv        107 行：逻辑/分配/唯一字节、硬链接/符号链接、错误、备注
│   ├── Disk_Scan_Raw.json
│   ├── Disk_Analysis.md      磁盘专项分析（分类、四问四答、口径与限制）
│   ├── Performance.csv       分组聚合（重复轮次独立统计后的均值/标准差/CV）
│   ├── Performance_Runs.csv  逐轮指标
│   ├── Analysis_Index.json   发现/解析索引（单位、来源列、声明值与异常）
│   ├── Data_Quality.json     检查矩阵与可验证异常（附路径/记录位置）
│   └── Report_Data.json      报告内嵌数据副本
├── Research/
│   ├── UE5.md                Vehicle Template(Timetrial) / Chaos Vehicles / KinetiForge
│   ├── Unity_URP.md          WheelCollider / TLabVehiclePhysics / Randomation
│   ├── Shared_Resources.md   fastest-lap / TUM×3 / f1-circuits / tevy.dev / Poly Haven
│   └── _sources/             GitHub API 元数据、README、文件树快照（调研取证）
└── Charts/                   仅真实数据存在的 SVG 图表（13 磁盘必出；1–12/14 按数据条件生成）
```

## 2. 快速复算

```powershell
cd D:\f1\Analysis\DSF
# 1) 环境与磁盘（只读；耗时约 100 s；Neon 跑测期间请勿重复执行磁盘扫描）
powershell -NoProfile -ExecutionPolicy Bypass -File Scripts\hardware_scan.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File Scripts\disk_scan.ps1

# 2) 统计 + 校验 + 报告（轻量；只读取 BenchmarkResults 中已完成目录）
python -B Scripts\analyze.py
python -B Scripts\validate.py
python -B Scripts\report.py

# 3) 自检
python -B -m unittest discover -s Tests -v
```

默认测试根目录：`D:\f1\BenchmarkResults`，以及 `D:\f1\Formula-Racing-Benchmark\BenchmarkResults`（不存在时忽略）。`Tests/Fixtures` 被明确排除，不会进入正式统计。

## 3. Neon 数据接入方式（已按实际格式适配）

实际目录：`BenchmarkResults/<Engine>/<Profile>/<case_runN>/`，顶层 `Manifest.json` 为容器清单（`runs` 列表可动态更新）；每轮目录含 `engine_frames.csv`、`system_telemetry.csv`、`system_telemetry_window.csv`、`run_summary.json`、`run_meta.json`、日志与 `COMPLETE`。

- **正式条件**：同时具备 `COMPLETE` 标记与 Manifest 依据（顶层容器 `Manifest.json` 或轮内 `Manifest.json`）；缺任一不进入正式统计，仅记录为 incomplete/invalid。
- **元数据合并优先级**：`run_summary.json` / `run_meta.json`（轮内）> 轮内 Manifest > 顶层 Manifest。兼容自包含目录（单目录 `Manifest.json` + `COMPLETE`，帧文件 `frames.csv`/`engine_frames.csv`）。
- **帧时间列自动识别**：`frame_time_ms`、`MsBetweenPresents`、`FrameTime` 等；单位按列名（`_ms/_s/_us/_ns`）> manifest 声明 > 数值量级推断（推断会记 `unit_inferred` 警告）。
- **时间/遥测窗口**：优先 `system_telemetry_window.csv`；若缺失则用 `start_qpc`/`end_qpc` 过滤 `system_telemetry.csv` 的 `qpc` 行。GPU 使用率/温度/功耗/显存来自窗口遥测；RAM 取进程 RSS；CPU/GPU 帧时间取帧文件 `cpu_time_ms`/`gpu_time_ms`。
- **容错**：若 Neon 改变字段名，只需在 `dsf_bench.py` 的别名表/`parse_run_fields` 增加映射，无需 Neon 重测。

## 4. 指标口径（与报告一致）

- `avg_fps = 1000 × N_valid / Σ frame_time_ms`（有效帧 ÷ 有效采集时间；非瞬时 FPS 均值）
- `1% Low = 1000 × k / Σ(最慢 k 帧)`, `k = max(1, floor(0.01N))`；`0.1% Low` 同理 `k = max(1, floor(0.001N))`
- `P95/P99`：升序线性插值分位数；`stddev`：样本标准差 (N−1)
- 重复轮次：逐轮独立计算 → 组内均值/标准差/CV；单轮不报标准差
- 缺失源数据一律 `N/A`，不做插补；`run_summary.json` 的 `p1_low_fps` 使用 `1000/p99` 口径，与本工具不同，报告统一采用本工具口径并保留原始声明值对照

## 5. 当前快照摘要（实测）

- **硬件**：Lenovo 83DG（目标机一致）/ i7-14700HX 20C28T / RTX 4070 Laptop 8188 MiB（驱动 621.14）/ 15.78 GiB 可用 RAM，单条 16GB DDR5-5600 / YMTC 953.87 GiB NVMe / 2560×1600@165Hz / Windows 11 Build 26300。硬件扫描时电源计划为“平衡”（DIFF）。
- **磁盘**：开发相关合计 **84.58 GiB**（不含 pagefile 28.59 GiB）。UE5 全栈 **34.44 GiB**（引擎 25.76、Launcher/用户 2.43、工程 5.74、打包 0.50）；Unity 活动编辑器 7.98 + 第二个编辑器 15.71 + Hub/用户 1.09；URP 1.90；HDRP 2.53；工具链 13.67；系统缓存 7.12。UE5 远低于 100 GB；URP 全栈 10.97 GiB，比 UE5 少 23.47 GiB（68.1%）。最大冗余：未使用的 Unity 6000.7.1f1 编辑器 15.71 GiB。完整结论见 `Results/Disk_Analysis.md`。
- **性能（Neon 全量完成：52 轮 / 20 组，快照 2026-12-31 19:56）**：UE5 与 Unity URP 各含 Baseline/Optimized，覆盖 1920×1200 与 2560×1600、1 车/22 车、晴天/湿地：
  - **平均 FPS（Baseline → Optimized）**：UE5 1920 1 车晴 85.3→160.5（+88%）；22 车晴 88.1→174.7（+98%）；22 车湿 81.3→167.3（+106%）；2560 22 车晴 57.1→102.8（+80%）。URP 1920 1 车晴 379.1→416.1（+10%）；22 车晴 211.3→344.9（+63%）；22 车湿 226.5→335.8（+48%）；2560 22 车晴 195.7→310.1（+58%）。
  - **URP vs UE5 Baseline**：URP 平均 FPS 为 UE5 的 2.4–4.5 倍；1% Low 为 2.4–7.2 倍。UE5 Optimized 显存由 4.6–5.4 GB 降至 2.6–3.0 GB；URP 稳定在 2.7–3.0 GB。URP 进程内存约 1.0–1.1 GB，UE5 约 1.0–1.5 GB。
  - **注意**：2560×1600 1 车两组仅有 1 轮（无标准差）；UE5 的 Optimized 配置改变了 Nanite/VSM/Lumen/阴影等渲染路径（见 Neon run_meta.renderer_state），性能提升与画质/视觉差异需由 Codex 复核；URP 的 CPU 帧时间（2.4–5.1 ms）高于 UE5（1.0–1.5 ms）但帧率更高，说明两者瓶颈与内部计时口径不同，不能直接横比。
- **数据质量**：当前 52 轮检查全部 PASS，0 条可验证异常（默认备选根目录不存在不计为异常；已修复天气条件重复指纹与配对分辨率误报，并新增回归测试）。完整性检查覆盖空文件、缺失列、时间戳回退/重复、重复记录与相同帧序列、时长/帧数/FPS 一致性、单位一致性、进程匹配、跨引擎分辨率、帧生成、模拟数据。

## 6. 边界与限制

- 未在构建期间采样，**构建峰值磁盘 = UNKNOWN**；静态占用不代表峰值。
- 未验证每轮跑测瞬间的电源计划/后台负载；只引用 run_meta 自述与硬件扫描快照。
- 开源调研基于 GitHub API/README/许可证/文件树，未整仓下载或编译；集成难度为定性判断。
- 不替代 Codex 的最终技术审查；不给出开发天数/额度；不修改任何工程或 Neon 产物。
- 测试夹具位于 `Tests/Fixtures`，仅用于 unittest；正式报告不引用。
