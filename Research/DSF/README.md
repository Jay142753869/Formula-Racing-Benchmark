# Research/DSF — 独立技术研究资料库

> 项目：Project Slipstream（原创写实 PC 方程式赛车游戏，视觉参考 EA SPORTS F1 系列）
> 产出日期：2026-12-30 ｜ 性质：只读调研，**未修改** `Formula-Racing-Benchmark/` 下任何工程、配置、脚本、审计或结果文件；未启动引擎、未安装软件、未跑性能测试、未做 Git 操作。
> 工作目录：仅 `D:/f1/Research/DSF/`。

## 怎么用（按角色）

| 读者 | 先读 | 再按需 |
| :--- | :--- | :--- |
| **Codex（独立技术审计）** | `08_Codex_Briefing.md`（≤2000 中文字，含最关键的发现、会翻车的点、最小核验顺序） | 需要证据时查 `07_References.md` 的编号；方法论细查 `03` §C；渲染细节查 `01`/`02` |
| 开发（URP/HDRP/UE5 实现） | `00_Executive_Summary.md` → `01`/`02` 对应主题 | `04` 做物理前的公式与验证清单；`05` 选开源参考；`06` 自查常见错误 |
| 主控/规划 | `00_Executive_Summary.md` + `08` §二 | 不读全文也能知道“哪些实验前提需要先修” |

## 目录

```
Research/DSF/
├── README.md                 本文件：范围、约定、核验状态
├── 00_Executive_Summary.md   六个最重要发现与三条主线的输入
├── 01_Engine_Rendering.md    16 项渲染技术（统一 11 字段，按主题分组）
├── 02_Racing_Optimization.md 16 项赛车专项优化
├── 03_Benchmark_Methodology.md 工具/指标事实 + 对分析器的只读核对 + 验收清单 V1–V7
├── 04_Vehicle_Dynamics.md    18 项车辆动力学基础（公式、量纲、失败模式）
├── 05_Open_Source_Projects.md 16 个开源项目（2026-12-30 元数据）+ 许可证/复用建议
├── 06_Common_Pitfalls.md     按 渲染/优化/测量/公平性/物理/流程 分类的速查表
├── 07_References.md          全部 [R##]/[P##] 引用、版本锚点、秩级、访问日期
└── 08_Codex_Briefing.md      ← 最重要，供 Codex 直接阅读
```

## 证据分级（全文统一）

- **A**：本次会话直接抓取的官方文档 / 官方仓库 API 元数据 / 本机命令输出。
- **B**：官方人员论坛回复、官方博客（经搜索摘要）、由官方文档直接推导的做法。
- **C**：常见引用但本次未打开核验（URL 形态、论文编号、教材 ISBN、经验系数等），使用前请点开确认，文档内已逐处标注。
- 未确认内容一律写 `UNVERIFIED`，不编造论文/参数/实验数字；**本库不含任何实测性能数字**。

## 版本锚点（影响所有结论的时效性）

| 引擎/工具 | 锚点 | 来源 |
| :--- | :--- | :--- |
| Unity Editor | 6000.0.32f1 | 两端 `ProjectSettings/ProjectVersion.txt`（[P02]） |
| URP / HDRP | 17.0.3 | `Packages/manifest.json`（[P02]） |
| Unreal Engine | **未绑定**（`.uproject` `EngineAssociation=""`）；知识库以 5.6 官方文档为准 | [P08] |
| PresentMon | 本机 FrameView SDK 1.9.12728 所带 `PresentMon_x64.exe`（CLI 实测，[R22]）；官方 main 为 2.3.x（[R20]） | 本机 `--help` |

> 版本敏感性提示：Unity 6.1 起 URP 新增 Deferred+、PSO 追踪等（[R04]），URP 的 SSR 出现在更晚的官方文档中——**项目锁定版本没有这些能力**；“升级后有哪些变化”属于后续评估，不在本库结论内。UE 5.7 及以后未核实。

## 本库中“会改变实验解释”的 4 条（详见 08）

1. URP 17.0 无原生 SSR/SSGI/体积云/体积雾 → 现有 URP SSR 消融为无效对照（[R01] vs [P04]）。
2. UE 5.6 项目级关 Nanite 会使 VSM 失效（[R14]）→ `Nanite=false + VSM` 不是单变量。
3. Lumen 在高速相机下 GI 更新滞后、软件光追 Lumen Scene 默认 200 m（[R11]）→ 预热与采样窗需重新讨论。
4. 分析器的 1% Low 口径与 PresentMon 过滤缺失（[P05]）→ 需按 `03` §C 的 V1–V7 验收后再进主表。

## 维护约定

- 更新本库时：先在 `07_References.md` 增删引用并标访问日期与秩级，再改正文；每条结论保持“版本 + 秩级”可追溯。
- 所有元数据（star、最近 push、许可证）以标注日期为准；GitHub 数据变动后应重采并在 `05` 注明新日期。
- 若后续拿到 UE 实际安装版本、真实 `presentmon.csv` 表头或 URP 实际特性清单，优先回来修正 `08` 与 `03`，而不是扩写篇幅。

## 明确没做的事

不决定最终引擎选型 · 不生成未经验证的性能数据 · 不编写或修改物理实现 · 不复制任何 GPL/NOASSERTION 代码或资产 · 不安装软件、不编译、不跑基准。
