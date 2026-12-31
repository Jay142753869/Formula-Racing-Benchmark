# CODEX 交接简报（DSF 2026-12-31 19:57）

## 1. 实际测试环境
联想 Y7000P IRX9，i7-14700HX 20C/28T，RTX 4070 Laptop 8188 MiB，15.78 GiB RAM（单条 16GB DDR5-5600），YMTC 953.87 GiB NVMe，2560×1600@165Hz，Win11 Build 26300。硬件扫描时电源计划“平衡”；Neon run_meta 自述跑测用“卓越性能”。

## 2. 关键性能结果（52 轮/20 组，Neon 全量完成）
均为 T-Cam；数值为平均 FPS（Baseline → Optimized）：
- UE5：1920 1车晴 85.3→160.5（+88%）；22车晴 88.1→174.7（+98%）；22车湿 81.3→167.3（+106%）；2560 1车晴 61.9→105.5（+70%）；2560 22车晴 57.1→102.8（+80%）。
- URP：1920 1车晴 379.1→416.1（+10%）；22车晴 211.3→344.9（+63%）；22车湿 226.5→335.8（+48%）；2560 1车晴 261.5→392.7（+50%）；2560 22车晴 195.7→310.1（+58%）。
- URP Baseline 为 UE5 的 2.4–4.5 倍；1% Low 为 2.4–7.2 倍。UE5 Optimized 显存 4.6–5.4→2.6–3.0 GB；URP 2.7–3.0 GB。UE5 内存 1.0–1.5 GB，URP 1.0–1.1 GB。
- 注意：URP CPU 帧时间 2.4–5.1 ms 高于 UE5 1.0–1.5 ms 但帧率更高（口径/瓶颈不同，不可横比）；2560 1车两组仅 1 轮无标准差。

## 3. 磁盘统计结论
开发相关 84.58 GiB（不含 pagefile 28.59 GiB）。UE5 全栈 34.44 GiB（引擎 25.76、Launcher 2.43、工程 5.74、打包 0.50），远低于 100 GB；仅保留 UE5 为 55.37 GiB。URP 全栈 10.97 GiB，比 UE5 少 23.47 GiB（68.1%）；仅保留 URP 为 31.91 GiB。最大冗余：未使用的 Unity 6000.7.1f1 占 15.71 GiB；安装器缓存 4.11、MinGW 0.72、PlaybackEngines 1.50 可选。可重建缓存 17.90 GiB。

## 4. 数据异常
52 轮检查全 PASS、0 条异常：无空文件、缺列、时间戳回退、重复记录/帧序列、单位混用、进程不符、帧生成或模拟数据。已修复两处校验器误报（天气未入指纹、双引擎配对分辨率）并加回归测试，16 项测试全过。

## 5. 重要技术风险
- UE5 Optimized 关闭/替换了 Nanite、VSM、Lumen 等渲染路径，性能涨幅大但视觉与消融公平性需 Codex 依据 run_meta/截图复核；不可仅凭 FPS 选型。
- 2560 1车仅 1 轮；1% Low 在短测试下单帧敏感，需看分布与长测。
- 电源计划/后台负载未逐轮锁定；单通道内存；构建峰值磁盘未采样（UNKNOWN）。
- TUM 三仓库为 LGPL-3.0，与 Epic Content License 组合受限；上海赛道数据只可离线参考后自建。

## 6. 值得优先复核的文件
`Results/Performance.csv`、`Performance_Runs.csv`、`Data_Quality.json`、`Analysis_Index.json`、`Disk_Analysis.md`、`Report.html`、`Research/Shared_Resources.md`。

## 7. 原始证据位置
`D:/f1/BenchmarkResults/Manifest.json` 与 `UE5|URP\<Baseline|Optimized>\<case_runN>\`（engine_frames.csv、system_telemetry_window.csv、run_summary.json、run_meta.json、COMPLETE）；`D:/f1/Analysis/DSF/Results/`、`Charts\`、`Tests\Fixtures\`、`Scripts\`。

## 8. 尚未验证
HDRP 未测；跨引擎视觉等价性、消融有效性、截图与轮次对应未审查；构建峰值、重建耗时、每轮电源/后台状态、长时稳定性未验证；成本为定性判断。
