# 性能证据、统计核查和使用说明

## 有什么证据

`Results/Logs/environment_snapshot.json` 在 cutoff 中时间为 2026-12-30 06:59:47 UTC，记录 LENOVO 83DG、Windows 11 build 26300、i7-14700HX、28 逻辑处理器、15.78 GiB、RTX 4070 Laptop、8188 MiB、驱动 621.14。该次读数为显存已用 2790 MiB、功耗 10.29 W、52.53°C、平衡电源方案。与 Docs/00 的显存、磁盘可用量不完全相同，采集时间及采集环境需另核。物理核数、显示模式为空，未见虚拟化、云环境判据。工具快照中两种 Unity 编辑器就绪和 UE+编译器就绪均为 false，PresentMon/NVML 就绪为 true。这是项目生成的环境记录，不能证明正式游戏在此卡或此电源状态运行。本次没有重新查询硬件、安装或启动工具链。

`Generate-Report.ps1:30–64` → `Tools/Analysis/analyze_benchmarks.py:1039–1167` → Results/CSV/benchmark_master_table.csv、ablation_deltas.csv、图表及 Markdown。逆查每行应经过同一批次 run_meta、引擎摘要、外部原始 CSV、进程和构建记录。末次清单只有环境 JSON，无法对任何实际 FPS、资源占用、选择性报告或移除不利样本作出判断。

### 口径和缺口

|指标|来源及代码位置|独立复核要求|
|---|---|---|
|Average FPS、帧时间、P95/P99、两种 Low|分析器:85–140,209–254,281–295，优先 PresentMon|保持同一时钟和帧定义，记录间隔剔除、丢弃帧、交换链。提交间隔不直接等于显示节奏，外部数据缺失须单列|
|卡顿|分析器:237，H Runner:408–418，UE Sub:1141–1149|全窗 >33.33 ms 或 >2×中位数，重叠只计一次。U Runner:490–525 单列固定门限和前 30 帧均值突刺，不能直接相加|
|CPU/GPU/渲染线程|U Runner:341–356,374–407，H:247–294，Sub:892–905，分析器:121–126,305–320|P1 主线程、整帧、CPUBusy、GPU Busy、到渲染完成的延迟不可互代。无效 GPU 值可能被置 0 再取均值。按能力、有效样本数和来源分列，不把 CPU 与 GPU 时间相加。按 [Unity 6000.0 时序](https://docs.unity3d.com/6000.0/Documentation/Manual/frame-timing-manager.html)处理四帧延迟，逐帧分析需对齐|
|Draw Calls、三角数|U:394–397,458,595–597，H:272–274，Sub:900–901,1094–1097|P1 U 可用 Batches 替代且逐帧表不含 SetPass 和 Batches 分列，H 缺计数可写 0，UE RHI primitives 与 Nanite 真实几何分开，禁止直接排名|
|RAM/VRAM|`telemetry_sidecar.py:58–103,146–204,288–310`，分析器:182–205,323–337，Sub:54–90|P1 GPU 0 的设备总占用、进程树 RSS、私有内存、整机已用内存、Unity 图形预留/纹理、UE 纹理分配甚至 TotalGraphicsMemory 可被归入相同列。容量不可当使用量。以 MiB 分栏，按渲染适配器匹配，注明 1 Hz 采样峰值，另取进程独享与共享显存。6.5 GB 与 8 GB 阈值先锁定单位和口径|
|CPU/GPU 利用率、温度、功率|sidecar:202–204,288–310，分析器:339–358,362–384,818–859|CPU 进程树按逻辑核归一化，GPU 为设备级。采集了部分字段但主表未完整保留 CPU 利用率、功率和有效样本数。补齐并记录降频和后台负载|
|构建时间、体积、磁盘|Build-All.ps1:127–151,253–278|秒表和输出目录大小可用，需独立新目录、构建 ID、二进制哈希及完整输出清单，避免混入旧包|
|首次启动、加载、Shader|Run-Benchmarks.ps1:355–378，H:143,169,462–463，Sub:149,339,1057，U/Editor/ProjectBootstrap.cs:1614–1625|P1 冷启动秒表包含 5+5 秒测试与退出，不能作首帧时间。H 毫秒嵌套，UE 秒顶层，分析器:354–355 仅读顶层秒值。名称含 shader 的构建步骤时长是代理量，单列日志和缓存状态。编辑器内存与运行时分开|

**复核方法与重测范围。** 对同一份原始记录人工核对列来源和单位，模拟缺计数、无 NVIDIA 数据和温启动。未采到的指标记 N/A，原始数据足够则重算，无有效来源才补测。三个源码分支都有真实计时 API 调用。`Tools/Analysis/tests/test_analysis_pipeline.py:221–278,306–342` 的合成序列和图片放在临时目录，另有短时硬件测试，本次未运行这些项目测试。合成 CPU 工作量改变运行负载，不直接生成 FPS。占位图、预览和环境记录各有用途。未发现足以证明伪造实测的证据。

## 独立实现

- 只读脚本位于 [Scripts](Scripts)。不导入项目代码。Python 3.10 标准库，命令从工程根执行。`snapshot.py` 的标签必须全新，不能覆盖基线。
- [末次静态输出](Evidence/cutoff/contracts.json)记录散列校验、Python AST、关键词所在文件和行号、几何、FOV 和矩阵。12 份 Python 通过语法解析。[7 份脚本](Evidence/cutoff/ps_parse.json)经 Windows PowerShell 5.1.26100.10248 Parser 解析无语法错误，不代表运行成功。关键词命中用于定位，例如 compose_comparisons 中的 placeholder 为缺图提示。
- [9 项独立测试](Evidence/tests.txt)通过，包括混 PID、混交换链、时钟、错时长、非法值、分位数、单次 SD、完全重复序列、失败和缺外采。临时夹具仅供测试，不在项目 Results 生成数据。[当前筛查](Evidence/cutoff/run_check.json)为 NOT_TESTED、58 个计划单元、0 个可复核单元。
- 每次运行独立计算。外部帧间隔必须完整、有限、为正，FPS = N / (Σ毫秒 / 1000)。线性插值位置为 (N−1)q。项目 Low 定义为 1000/P99 与 1000/P99.9。同时报告最慢 ceil(N×p) 个间隔的均值倒数，二者分列。组间以独立运行统计均值、中位数、样本标准差和极差。基准相对差异为 100% × (复验值 / 原值 − 1)，只在同指标同硬件且原值非零时计算。
- [verify_runs.py](Scripts/verify_runs.py)按原布局读取 `Results/RawData/<engine>/<test_id>/run_N`。要求 run_meta.renderer_pid 来自独立启动记录。现有版本缺此字段会拒绝相关记录。支持 TimeInSeconds、CPUStartQPCTime，拒绝单位未定时间戳。总时长初筛容差取 0.1 秒与 1% 中较大者，sidecar 允许约两秒的边界误差。这些是本次审查的排查规则，不是验收门槛。每轮只报首个异常，相同序列仅提示调查。
- 该工具用于初筛。不会自动认证游戏进程、真实设备、同一采样窗、完整批次、渲染功能或显著性。只对齐备组核主表八项均值。结果为 DIAGNOSTIC_ONLY 仍需人工核验。初筛归档后脚本新增 absent_cells 缺组列表和计划外文件检查，原始 JSON 保留初筛时字段。当前按默认 3/1 次与默认时长读取，批次目录、新列、CLI 覆盖和额外实验应在第二阶段先按最终契约适配。未做真实 CSV 端到端验证。

```powershell
python -B Audit/Scripts/test_verify_runs.py
python -B Audit/Scripts/verify_runs.py
python -B Audit/Scripts/check_contracts.py cutoff
powershell.exe -NoProfile -NonInteractive -File Audit/Scripts/parse_ps.ps1 -Label cutoff
```

第二阶段另执行 `python -B Audit/Scripts/snapshot.py formal cutoff`，再次检查 Git 和以 SHA-256 对比文件。超过 32 MiB 仅记录元数据，必须另补完整散列。对新旧快照无法散列者单独查清。几何脚本读取当时归档的 JSON 和现有散列匹配的网格，源文件已变时会列入 mismatches，不会拿新版替换旧证据。
