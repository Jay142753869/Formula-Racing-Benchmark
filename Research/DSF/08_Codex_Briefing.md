# 08 · Codex Briefing（给后续独立审计的最短输入）

> 只需读这一页。资料日期 2026-12-30；项目版本锚点 Unity **6000.0.32f1 / URP 17.0.3**，UE 版本未绑定（`.uproject` 的 `EngineAssociation` 为空）。引用编号全部在 `07_References.md`。

## 一、五个必须先知道的发现

1. **Unity 6000.0 的 URP 没有原生 SSR/SSGI/体积云/体积雾**（官方功能表 URP 列全为 No，[R01]）。项目 `Docs/01_Technical_Research.md` 却写“URP 原生支持 SSR”，`quality_tiers.json` URP 各档仍设 `"ssr": true`，而 `ProjectBootstrap.cs:463-471` 用反射找不到类型时只打日志 → **URP 的 SSR 消融是无效对照**。要用 SSR 当变量，先升级 Editor 并证明 Pass 真出现，否则标 N/A。

2. **UE 5.6：项目级关闭 Nanite 会让 VSM 失效**（退回 CSM）。Epic 员工在论坛确认源自 CL#41759390、非有意，官方不打算正式恢复；官方文档正文没写这条（[R14]）。→ 消融矩阵里 `Nanite=false + VSM` 在 5.6 上测的是 CSM，不是“VSM 关闭”对比；且 UE 安装版本未定，所有 UE 结论先标“版本待确认”。

3. **Lumen 是高速场景的不确定项**：软件光追下 Lumen Scene 默认只覆盖 200 m（可调 800 m），文档明说快速移动相机会让间接光“pop in”（[R11]）；只开 Lumen 反射、关 Lumen GI 时必须启用硬件光追（[R10]）。→ 320 km/h 段的 GI 成本/画质与静止展示不是同一状态，30 s 预热不等于 GI 收敛。

4. **PresentMon 口径**：`analyze_benchmarks.py:217-235` 定义 1% Low = `1000/P99(帧时间)`、0.1% Low = `1000/P99.9`（60 s @120 FPS 仅约 7 帧决定），与“最慢 1% 帧均值取倒”是两种数，**不可与其他工具的 1% Low 并排**。解析只用 `MsBetweenPresents`，**不按 `ProcessID`/`SwapChainAddress`/`PresentMode`/`SyncInterval` 过滤，首行未剔除**；本机 PresentMon `--help` 没有 `--v2_metrics`，当前官方 2.x 列表里也没有 `FrameTime` 列（[R20][R22]）。混源或重复运行成本必须先在分析前拦住。

5. **两个现成、零成本的核验列**：CSV 的 `SyncInterval`（全 0 才证明 VSync 真关）与 `PresentMode`（`Composed:*` 不等于独立翻转，能直接暴露“Unity 无边框全屏 vs UE 窗口化”的呈现路径差异）。见 [R20] 列定义。

## 二、最容易让结论翻车的点（按验证成本排序）

- **先证明开关生效再比较**：URP SSR、HDRP 探针/DXR、UE 单关 GI、UE 阴影/网格（Audit 05 已列“请求值≠生效值”路径）；未证明的一律 N/A。
- **窗口对齐**：PresentMon 靠 `--delay` 猜起点，与游戏 READY 无共同事件；用单调时钟裁剪，帧数差 ≤3% 才收（Audit 02）。
- **场景不等价**：车群位置、主车位置、FOV、镜面数量/像素、白天光向三端未对齐（Audit 03/04/09）。修好前不下跨引擎帧率与画质排名。
- **显存**：`nvidia-smi` 1 Hz 看不到 WDDM 共享内存溢出，空闲已占约 3.4/8 GB；只能写“采样峰值/下限”，另读进程级或 DXGI 预算。
- **来源可证**：Audit 01/06 指出旧包/Development 可能混入、账本可被覆盖、分析器不校验 run_meta 成功；来源证明不了的 run 不进主表。

## 三、建议的最小核验顺序

1. 打开任一真实 `presentmon.csv` 表头，核对 `ProcessID / SwapChainAddress / SyncInterval / PresentMode`，按 `03_Benchmark_Methodology.md` §C 的 V1/V2 写断言。
2. 每个“消融开/关”补一份生效证据（引擎日志实值或抓帧 Pass），填 N/A 表。
3. 对一个 run 同时算两种 1% Low，排名若翻转就双列。
4. 动代码前先看 `Formula-Racing-Benchmark/Audit/12_Issue_Tracker.md`（本调研未改项目文件）。

按需检索：`01` 渲染 ｜ `02` 赛车优化 ｜ `03` 测量与验收 ｜ `04` 车辆动力学 ｜ `05` 开源项目 ｜ `06` 常见错误 ｜ `07` 参考资料
