# 03 · 性能测试与实验设计（Direction 3）

> 本文件分两层：**A. 工具与指标的事实依据**（可逐条追溯）；**B. 对当前项目采集/分析链的核对结论与验收清单**（只读核对，未修改任何项目文件）。
> 关键证据：PresentMon 官方 CLI/CSV 文档 [R20]、本机安装版 `--help` 实测 [R22]、项目分析器 `Tools/Analysis/analyze_benchmarks.py`（[P05]）、`Configs/benchmark_matrix.json`（[P06]）、审计 [P07]。

---

## A. 工具、指标与定义

### A1. PresentMon（本机：FrameView SDK 随附 `PresentMon_x64.exe`，环境报告版本 1.9.12728.38614306）

- **它是什么**：基于 ETW 的 Present 事件采集器，逐帧记录 Present 调用与显示信息，输出 CSV；不依赖被测程序埋点，因此是三引擎唯一同口径的外部帧时间来源 [R20]。
- **本机 CLI 实测能力**（[R22]，`--help` 输出）：`--process_name / --process_id / --output_file / --delay / --timed / --terminate_after_timed / --terminate_on_proc_exit / --stop_existing_session / --session_name / --no_console_stats / --restart_as_admin / --no_track_gpu / --no_track_display / --exclude_dropped / --v1_metrics`。**帮助中没有 `--v2_metrics`**，参数集合与官方 main 分支（2.3.x，[R20]）略旧（main 另有 `--multi_csv --qpc_time --qpc_time_ms --date_time --exclude --output_stdout --track_frame_type` 等）。
- **CSV 列语义**（[R20] 原文表）：
  - `MsBetweenPresents`：本次 Present 与上一次 Present 的间隔（应用提交节奏，最接近“帧时间”）。
  - `MsBetweenDisplayChange` / `MsUntilDisplayed`：显示侧间隔/延迟；窗口化或合成路径下受 DWM 影响。
  - `MsInPresentAPI`：停在 Present() 里的时间（含 vsync 等待/队列满阻塞）。
  - `CPUStartTime`（默认）：距录制开始的相对时间；`--qpc_time` 改为性能计数器；`--date_time` 改为绝对时间。
  - `SyncInterval`：应用传入的同步间隔，“可能被驱动后续修改”；`PresentMode`：合成/翻转模式（`Hardware: Independent Flip`、`Composed: Flip` 等）；`Dropped`、`AllowsTearing`、`ProcessID`、`SwapChainAddress`、`PresentRuntime`。
  - **v1/v2 差异**：[R20] 明确 `--v1_metrics` 才输出 1.x 指标集；2.x 默认表列出 `MsCPUBusy / MsGPUBusy / MsGPUTime / DisplayLatency / MsBetweenPresents …`，**本次抓取的表格里没有 `FrameTime` 列**。使用前必须以实际 CSV 表头为准。
- **实测要点**：需要管理员权限（`--restart_as_admin`）；`--session_name` 同名会话冲突；`--delay` 从开始记录前等待，窗口起点与游戏启动解耦（[P07] 问题 02 已指出本项目窗口未与游戏 READY 对齐）。

### A2. 指标定义与口径差异（**这是跨引擎可比性的核心**）

| 指标 | 常见口径 | 本项目分析器当前口径（[P05] L217–235） | 风险/备注 |
| :--- | :--- | :--- | :--- |
| Average FPS | ① `1000 / mean(帧时间)`；② `帧数 / 经过时间` | `1000 / mean(ft)` | ①与②在帧间隔均匀时几乎相同；有长卡顿时 ② 更接近真实吞吐。报告需写明口径 |
| 1% Low FPS | ① **最慢 1% 帧的算术平均**的倒数；② `1000 / P99(帧时间)`；③ FPS 分布的 P1 | `1000 / np.percentile(ft, 99)`（线性插值） | ① 恒 ≤ ②（最慢 1% 的均值 ≥ P99）；两者**不可混比**。本项目用 ②，同一分析器内横向比较是自洽的 |
| 0.1% Low FPS | 同上 | `1000 / P99.9(ft)` | 60 s × 120 FPS ≈ 7200 帧 → 0.1% 仅约 **7 帧**；60 FPS 时约 **3.6 帧**，P99.9 由插值决定，方差极大，必须标注“低样本量” |
| P95 / P99 帧时间 | 分位数 | `np.percentile(ft, 95/99/99.9)` | 分析器输出 P99.9 但指标表列 P95/P99；注意 `np.percentile` 默认线性插值 |
| Stutter Count | > 阈值（绝对）或 > k×中位数（相对） | `(ft > 33.33ms) \| (ft > 2×median)` 的帧数 | 混合定义：120 FPS（中位 8.33 ms）时 `>2×median`（16.67 ms）先触发，即**掉 1 帧就算 stutter**；建议绝对/相对分开报并除以分钟数 |
| GPU Frame Time | 引擎内部 GPU 耗时 | Unity `ProfilerRecorder`（`GPU Frame Time`）；UE `GGPUFrameTime` | 不含 Present/合成等待，与 `MsBetweenPresents` 不等价；只用于归因，不用于跨引擎排名 |
| CPU Frame Time | 主线程/游戏线程耗时 | Unity `Main Thread`；UE `FApp::GetDeltaTime`/`GRenderThreadTime` | 同上 |
| VRAM | 进程专用 / 系统合计 / 采样峰值 | 外部 `nvidia-smi` 1 Hz + 进程树 | 1 Hz 会漏掉瞬时峰值（见 A4） |
| Draw Calls / 三角数 | 渲染 API 与引擎统计 | Unity SetPass/Batches/Triangles；UE `GNumDrawCallsRHI`/`GNumPrimitivesDrawnRHI` | 口径不同，[P06] 已注明不可 1:1 混比 |

### A3. Shader Compilation Stutter（着色器编译卡顿）

- **成因**：首次使用某材质/Pass 组合时运行时创建 GPU PSO / 编译管线 → 该帧 CPU/GPU 时间突增；Unity（DX12）与 UE 均有此问题，与“游戏逻辑卡顿”在 PresentMon 上不可区分。
- **工具链现状**：[R04] 指出 6.1 起提供实验性 `GraphicsStateCollection` PSO 追踪预热来减少此类卡顿；UE 侧有 PSO 预缓存（`r.ShaderPipelineCache` 系列）与打包期预编译（细节文档本轮未抓取 → **UNVERIFIED**，以引擎内 `r.ShaderPipelineCache.*` 帮助文本为准）。Unity 6.0 的背景预热需靠 ShaderVariantCollection/材质预热。
- **对本项目的含义**：协议要求每项测试前 30 s 预热 [P06]，但**首次启动**的冷启动与 PSO 编译会落在热身前段；若同一构建第二次运行（驱动/引擎缓存已热）数据明显更好，说明 30 s 预热后的“稳态”仍可能混合了缓存差异。必须把“冷启动”单列，且同一对局在不同引擎间保持“同为新进程首次/均为二次运行”的可比状态。
- **验证**：同一 Release 构建连续跑 2 次同一场景，比较前 30 s 与后 60 s 的帧时间分布；清空驱动着色器缓存后再跑；对照 PresentMon 中异常帧与引擎日志的 PSO/编译行。

### A4. 显存统计

- **nvidia-smi**：1 Hz `memory.used` 为**整卡**专用显存，含桌面/浏览器/壁纸（[P07] 环境报告：空闲已占 3.4 GB / 8 GB），无法看到进程独占，也**看不到 WDDM 向共享系统内存的溢出**。
- **更准确的做法**：Windows 性能计数器 “GPU Process Memory”（Dedicated/Shared/Total Usage）或 DXGI `QueryVideoMemoryInfo`（LocalBudget / CurrentUsage / NonLocalBudget），可按进程取 2–4 Hz；也可用 NVIDIA Nsight Systems/FrameView 类工具的进程级显存。Unity `ProfilerRecorder`（`Total Used Memory`/`Gfx Used Memory`）可做补充但跨引擎口径不一。
- **结论**：对外报告 VRAM 时应写三项——进程峰值（采样法，注明频率）、整卡峰值（nvidia-smi）、是否发生 Near-Budget（LocalBudget 使用率 > ~90% 即预警）。nvidia-smi 结果应视为**下限**。

### A5. 跨引擎性能测试公平性

| 变量 | 要求 | 可机器核验的证据 |
| :--- | :--- | :--- |
| 同内容、同轨迹、同相机 | 相同可见对象集、相同相机位置/FOV/近远裁 | 每帧导出的相机位姿哈希/轨迹 CSV 与可见实例数；[P07] 问题 03/04/09 显示当前未对齐 |
| 同输出 | 相同窗口尺寸、相同内部分辨率与渲染比例、相同 AA 模式、关闭动态分辨率/帧生成 | 各端启动日志打印的实际渲染宽高、Render Scale、AA 类型、`--width/--height` 生效情况 |
| 同同步 | VSync 关、限帧关、目标为 Hardware Flip / Independent Flip | PresentMon `SyncInterval` 列全 0；`PresentMode` 分布；`AllowsTearing` |
| 同热状态 | 插电、高性能电源、风扇策略固定、GPU 冷却到同一温度再跑；笔记本 140 W TGP 会降频 | `nvidia-smi` 的 temp/clock/power 在采样窗口内的均值与标准差 |
| 同顺序公平 | 轮换引擎顺序（U/H/E → H/E/U → E/U/H），每轮间隔固定 | 运行账本的顺序字段与时间戳 |
| 同采集 | 仅用外部 PresentMon 帧时间做横向结论；引擎内部计数器只做归因 | 每个 run 目录必须含 PresentMon CSV 与校验记录；缺则标 `NOT_TESTED` |
| 来源可证 | 二进制/资产哈希与构建清单绑定；分析只吃本批白名单 | 构建清单、run_meta、失败运行被排除 |

---

## B. 对当前分析器的只读核对（事实陈述，供修复参考）

1. **PresentMon 解析不按进程/交换链/PresentMode 过滤**：`parse_presentmon_csv`（[P05] L91–140）只判断 `FrameTime/FrameTimeMs`（v2）或 `MsBetweenPresents`（v1），随后仅丢弃「非数值、≤0、非有限」的行；没有用 `ProcessID`、`SwapChainAddress`、`PresentRuntime` 区分，也没有检查 `SyncInterval`。如果采集窗口内混入第二个交换链（例如启动器/覆盖层），或驱动把 SyncInterval 改成 1，分析器不会发现。
2. **首行间隔未定义**：`CPUStartTime` 是“距录制开始的相对时间”[R20]，首个 `MsBetweenPresents` 可能包含 `--delay` 等待或录制前的空档；建议无条件丢弃首行并记录原因。
3. **v2 识别分支可能永不触发**：尽管理论存在 `--v2_metrics`，本机 `--help` 无该参数 [R22]，且 [R20] 的 v2 列名表未列出 `FrameTime`。因此对 1.9.x 安装版实际永远走 v1 分支（`MsBetweenPresents`）。这不算错，但注释与“支持 v1/v2”的宣称应改成“以实际表头为准”。
4. **`Dropped` 统计是死代码**：`dropped_col = _find_col(df_valid, ["Dropped", "AllowsTearing"])`，但后面仅当列名恰为 `dropped` 时计数；由于 1.x CSV 有 `Dropped` 列可命中，若表头被改写成别的名字则静默不统计。`Dropped=1` 的帧是否参与帧时间统计也没有显式策略（当前参与）。
5. **1% Low / 0.1% Low 用了 P99 / P99.9 口径**（[P05] L228–235）：与“最差 1% 平均”常见口径不同；报告或图表里若与其他来源数值并排，需显式标注定义，否则会被误读。
6. **Stutter 阈值为 `33.33 ms | 2×median`**：对 120 FPS 档，相对分支（>16.67 ms）会比绝对分支更早触发；且计数未按分钟/帧数归一化，60 s 与 120 s 窗口不可直接比。
7. **单次重复的 SD 输出 0**（审计 [P07] 问题 08 已记录，`analyze_benchmarks.py:395-415`）：n=1 时标准差无定义，应留空（null）而非 0。

---

## C. 验收清单（Codex 可直接照做，全部为只读/独立脚本可完成）

- **V1 采集合法性**：每个 `presentmon.csv` 断言：① 含 `ProcessID`、`SwapChainAddress`、`SyncInterval`、`PresentMode`、`MsBetweenPresents`；② 过滤后 `ProcessID` 唯一且等于游戏 PID；③ `SwapChainAddress` 唯一；④ 有效帧数 ≥ `duration × avg_fps × 0.97`；⑤ `SyncInterval` 全部为 0。任一失败→该 run 标无效，不得进入主表。
- **V2 窗口对齐**：引擎内部导出的窗口内帧数与 PresentMon 裁剪后帧数相差 ≤ 3%；以单调时钟的 READY/开始/结束事件裁剪，而非靠 `--delay` 猜。
- **V3 口径敏感性**：对同一份 `MsBetweenPresents` 同时计算「`1000/P99`」与「最差 1% 帧均值取倒」，若两者导致引擎排名变化，报告中并列给出。
- **V4 低样本量告警**：若 0.1% Low 对应帧数 < 30，标 `LOW_SAMPLE`；建议关键组合采样 ≥ 120 s。
- **V5 显存三源核对**：nvidia-smi、进程专用（性能计数器/DXGI）、引擎自报，三者中任一超过本地预算 90% 即标 `VRAM_PRESSURE`。
- **V6 冷/热分离**：同构建两次运行；若第二次的 P99 帧时间好于第一次 15% 以上，说明缓存/热状态差异显著，需固定运行次序或预热策略后再比较。
- **V7 对照有效性**：任何“消融开关”断言生效，必须满足：关/开两次运行在引擎日志或抓帧中可见对应 Pass/特性名，且 `PresentMode` 从翻转模式变为 `Composed: Copy…`（窗口化≠全屏）时记录并修正，否则标 `N/A`。

> **不建议**做的事：用引擎 FPS 计数器当主结论；用 PresentMon 的 `MsBetweenDisplayChange` 与 `MsBetweenPresents` 混算 1% Low；在 30 s 预热未覆盖的场景（夜间 22 车、首次出现的赛段）上直接采 60 s 就下结论；对 1 Hz 显存采样做“精确峰值”叙事。
