# 采集与复算说明

本次接手基于本地提交 `8d9c211`。本机未完成 Unity、UE5 和 MSVC 工具链准备，三端构建、真实帧采集和画面对照均为 **NOT_TESTED**。下列规则是现在的代码行为和实验设计，尚无实测排名。

## 先验证一组

```powershell
.\Run-Benchmarks.ps1 -DryRun -SkipColdStart
python -B -m unittest discover -s Tools/Analysis/tests -v
```

预演展开 109 个计划槽位，包括 84 轮核心实验、22 轮消融、3 组截图。冷启动单列。当前关闭 URP SSR、未证实烘焙的 URP GI 和 UE5 软件光追基线下的独立 Lumen 反射三种消融。合成 CPU 负载仍可采集，但各端工作量不同，仅保留诊断数据。

完成引擎安装、项目初始化和 Release 构建后，先在目标机验证一次短采集。此处仅列后续命令，未执行。短采集的时长和重复次数不符合正式矩阵，复算时会排除。

```powershell
.\Run-Benchmarks.ps1 -Engine UnityURP -Suite Core -FilterId '^EXP_A_BASE_1CAR$' -SkipColdStart -WarmupSeconds 5 -DurationSeconds 10 -RepeatsOverride 1
```

核对原始日志、主进程、交换链、窗口、实际渲染分辨率、GPU 适配器和电源。确认三个引擎均能生成完整证据后再安排整批测试。单机仅允许一个调度器。每个核心场景在重复轮次间轮换引擎次序。冷启动的 `process_wall_s` 是进程全程时长，不能代替首帧、场景加载或着色器编译时长。

## 如何追溯一轮

- `Results/RawData/<batch_id>/` 保存计划、配置副本、源码版本和最终账本。每轮使用 `<engine>/<test_id>/run_N/` 下的新目录。截图另存 `Results/Screenshots/<batch_id>/<engine>/`。中断批次不会自动回退到旧批次。
- `plan.json` 记录硬件和预检信息。`source.json` 记录 Git 提交、工作区差异摘要、赛道和配置哈希。`run_meta.json` 记录唯一 ID、命令、进程退出码和采集文件哈希。正式复算逐轮核对账本、配置、二进制与证据。哈希用于发现文件变动，不提供签名或防篡改保证。
- 只启动目标构建的可执行文件。UE 直接运行 Shipping 二进制。引擎输出渲染 PID 和 Windows QPC 的就绪、采样开始与结束时间。PresentMon 使用独立会话，按 PID 采集并保存本机帮助。按[控制台参数说明](https://github.com/GameTechDev/PresentMon/blob/main/README-ConsoleApplication.md)请求 QPC 和兼容的 1.x 指标。当前校验器要求 `QPCTime` 原始计数与 `MsBetweenPresents` 毫秒列，厂商版本实际 CSV 仍需短采集确认。
- 原始采集保留预热时段。只取两个端点都落入测量窗的 Present 间隔，拒绝多交换链、错误 PID 和间隔不一致。系统采样同时裁剪。帧窗口边缘容差 250 ms，系统遥测间隔上限 1.6 s。过长停顿可能导致排除，须检查被排除轮次的原始记录，不能把排除后的结果宣传为无卡顿。
- 引擎 CSV 按每帧时间复算主车里程和速度，容差分别为 0.02 m 和 0.02 km/h。程序拒绝缺少赛道或主车、场景降级、主车轨迹超差及视口不符的已检测情形。其余车辆、LOD、相机投影、阴影和实际内部缓冲仍需实机核验。
- 出错时保留现场并停止后续运行。缺构建时账本标记 `NOT_TESTED` 并返回非零。截图要求十张完整 PNG 且尺寸与哈希匹配，不附带性能标签。正式汇总不使用引擎帧时间替代外部帧时间。设备显存占用和引擎内部估计分列。

## 复算与消融证据

```powershell
.\Generate-Report.ps1 -BatchId $batchId
```

使用预演以外的实际批次 ID，省略时默认选择最新批次。历史配置有变化时，可对两支 Python 报告脚本分别传入 `--batch-id` 和该批次的 `--configs-dir`。还需匹配原始赛道。仅使用同批次、同配置且重复齐全的采集。单次结果不报告标准差。

消融必须有渲染通道或帧捕获佐证。引擎设置请求和 CVar 读回仅供诊断。当前引擎未自动提供经过验证的通道证据，默认排除相应成绩。复核人员可以在该轮目录另存体现通道状态的 `feature_capture.png` 与 `ablation_review.json`，保留已封存的原始文件。每轮基线也要独立复核。

| 复核字段 | 要求 |
| --- | --- |
| run_id、reviewer | 对应该轮的唯一 ID、实际复核人 |
| summary_sha256、capture_sha256 | 原始 run_summary.json 与通道证据 PNG 的 SHA-256 |
| ablation_evidence.flag | 本轮开关，基线为 none |
| ablation_evidence.verified | 仅实证确认后设为 true |
| ablation_evidence.effective_features | 实际功能状态字典，基线和变体的键必须相同，值为布尔值 |
| ablation_evidence.changed_features | 变体相对基线改变的全部功能键，必须与实证差分相符 |

通常功能键取开关去掉 `no_` 后的名称。硬件光追使用 `hwrt`，组合开关分别核验 `nanite` 与 `vsm`、`lumen_gi` 与 `lumen_refl`。HDRP 禁用探针同时检查 `probes` 和 `planar_reflection`。组合实验仅解释整体代价。人工复核只验证链接和结构，不能自动判读截图内容。

## 本次验证范围

Windows PowerShell 5.1 和 PowerShell 7 的矩阵预演通过。空构建目录的隔离集成检查得到 106 个缺构建项和 3 个不支持项，109 个独立路径与 ID 均唯一。轻量测试使用临时夹具，另含约两秒的系统遥测自检，不生成引擎性能数据。首次实机运行前仍需重点核对 HDRP 自定义路面的光照通道、URP 着色器变体、UE 导入与打包、每端窗口及 PresentMon 时间戳。
