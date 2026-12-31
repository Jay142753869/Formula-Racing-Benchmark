# 交给 DSF 的 UE5 类 EA F1 开源项目专项调研提示词

> 适用背景：项目已正式拍板 **Unreal Engine 5.6.1**（锁定实测通过的 `UE5 Optimized` 管线：关闭 Nanite / VSM / Lumen，采用传统 LOD + 2048 4 级联 CSM + 全分辨率 SSR + RealTime SkyLight + 预算步进体积云；目标硬件 Lenovo Legion Y7000P，i7-14700HX / RTX 4070 Laptop 8GB / 16GB RAM，后续可能扩至 32GB）。
> 游戏目标：对标 **EA F1** 体验的拟真向 Simcade F1 单机游戏——核心强调**真实赛道风景与天气氛围、高沉浸座舱/T-Cam 驾驶（键鼠/手柄友好 + Flashback 实时回溯）、EA F1 风格直播 HUD 与 MFD 面板、真实轮胎温度/衰减与进站策略博弈、22 车同屏竞速**。

---

## 可直接复制发给 DSF 的完整提示词

```markdown
# 任务：UE 5.6.1 类 EA F1 赛车游戏可利用开源项目与免费资产深度调研

## 1. 既定决策与约束（请严格遵守，不要重新讨论引擎选型）
- **已锁定引擎**：Unreal Engine **5.6.1**（Win64 C++ 工程，基于现有 `D:\f1\Formula-Racing-Benchmark\Unreal-Engine` 演进；Unity 已全部移除）。
- **已锁定渲染管线**：`UE5 Optimized` 路线——**不使用 Nanite、不使用 VSM、不使用 Lumen**；使用传统多级 LOD + 4 级联 CSM（2048px）+ 全分辨率 SSR + Reflection Captures + RealTimeCapture SkyLight + 预算步进 Volumetric Clouds。所有推荐的插件/材质/特效必须兼容该传统延迟管线，且适配 **RTX 4070 Laptop 8GB VRAM**（目标 22 车同屏 1080p ≥120 FPS / 2.5K ≥90 FPS）。
- **产品定位**：对标 **EA F1** 的单机拟真向 Simcade F1 游戏，先做「1–3 条高颜值风景赛道 + 完整 15–25 圈大奖赛闭环」：
  1. 真实风景与天气氛围（晴天远山/黄昏晚霞/湿地水雾反光/夜赛泛光灯）
  2. 键鼠/手柄友好的 Simcade 驾驶手感（8 挡、DRS、ERS、冷胎/脏空气/胎衰反馈 + **Flashback 实时倒带回溯**）
  3. **EA F1 风格转播 HUD + 右下角 MFD 面板**（20 车实时榜单、胎标、遥测、进站换胎预约、工程师无线电）
  4. **7 参数轮胎衰减 + 动态天气 + 22 车 AI 竞速与进站策略博弈**
- **避免重复已有调研**：以下项目你此前已调研完毕，**无需重复介绍**（仅在需要补充 UE 5.6.1 实测/深度细节时提及）：`TP_VehicleAdv (Timetrial)`、`Chaos Vehicles`、`KinetiForge Vehicle System`、`fastest-lap`、`TUM x3 (LGPL)`、`bacinger/f1-circuits`、`tevy.dev Formula Car`、`Poly Haven`、`Project Chrono`、`Open-Car-Dynamics`、`f1-telemetry-client`。

## 2. 本次重点挖掘的 6 大方向（请全部聚焦 UE5 生态 + 跨引擎合规开源）

### 方向 A：UE5 车辆物理扩展 & Flashback 实时回溯（高优先）
1. 除 Chaos Vehicles 和 KinetiForge 外，搜寻 **MIT / BSD / Apache-2.0 / zlib** 许可的 UE5 开源 C++ 车辆物理插件或赛车完整项目样例（支持 UE 5.3–5.6，关注固定物理步长 `AsyncPhysicsTick`、自定义轮胎/下压力注入、手柄/键鼠转向辅助滤镜）。
2. 专门搜寻 UE5 开源 **Time Rewind / Flashback / Replay 环形状态快照插件或参考实现**（需要支持对玩家车辆和 21 辆 AI 车辆位置/速度/物理状态倒带 5–15 秒并无缝接管）。

### 方向 B：风景赛道构建、Spline/PCG 工具与写实赛道细节（高优先）
1. UE5 开源 **Spline 赛道/道路生成插件**（支持宽度变化、坡度/倾斜角 banking、自动生成红白路肩、缓冲区、护栏、维修区岔路与碰撞体）。
2. UE5 **PCG（Procedural Content Generation）** 免费/开源赛道周边风景生成模板或项目（山体、护栏、铁丝网、树林、观众看台、灯光龙门架自动沿样条布设）。
3. 免费且商用许可干净（CC0 / MIT / Fab Standard Free）的**写实赛车细节资源**：柏油路面橡胶赛车线（Rubbering-in）与刹车印 Decal、湿滑水洼材质/Shader、雨天车尾水雾（Rain Spray）与车底钛合金火星（Skid Block Sparks）的 **Niagara 开源特效或官方样例**。

### 方向 C：EA F1 风格转播 UI / HUD / MFD 与镜头系统（高优先）
1. UE5 开源 **UMG / CommonUI 赛车仪表盘、遥测 HUD、实时排名榜单（Leaderboard）** 样板或插件。
2. UE5 开源 **实时图表 / 折线图 UMG 插件**（用于胎温曲线、圈速对比、策略窗口展示；核查 `KantanCharts` 或更现代且支持 UE 5.5/5.6 的开源替代）。
3. UE5 开源 **TV Broadcast 赛车转播多机位系统**（赛道沿线长焦自动切镜、T-Cam 震动与 G 力偏移、自由回放相机）。

### 方向 D：22 车同屏 AI 赛道竞速与防碰撞（中高优先）
1. UE5 开源 **Racing AI / Spline Following / Overtaking** C++ 或蓝图项目（支持 20+ 车同屏低 CPU 开销、动态避让、弯道刹车点估算、双车并排轮对轮、进出维修区路径切换）。
2. 开源轻量级 **赛车策略 / 进站决策求解器**（C++ 或可无头移植的 MIT/BSD/Apache 项目，排除 LGPL/GPL 的 TUM `race-simulation`）。

### 方向 E：F1 声音沉浸感（MetaSounds 引擎声浪与无线电）
1. CC0 / MIT / 免版税开源的 **高转速方程式引擎音频样本**、轮胎抱死尖啸、路肩震动、换挡音，以及 **UE5 MetaSounds 车辆引擎 RPM 动态合成开源模板/官方样例**（如 Epic 官方音频样例或社区 MIT 项目）。
2. UE5 MetaSounds 实现 **F1 车队无线电通信滤波音效**（带通滤波 + 轻微失真 + 提示哔声）的开源参考。

### 方向 F：Fab / Epic 官方免费高质量样例核查（重点核对 5.6 兼容性与许可）
- 系统盘点 Epic 官方免费项目中可直接拆解复用的模块（如 `City Sample` 车辆/道路/天气、`Vehicle Variety`、Epic 官方 Niagara / MetaSounds / CommonUI 样例、Fab 免费写实自然环境包），明确标注哪些模块在**无 Nanite / 无 Lumen** 模式下可直接复用。

## 3. 许可合规红线（必须逐项核验）
- **严禁直接引入**：GPL / LGPL / AGPL / CC BY-SA 仓库（与 Epic Content License 第 5(b) 条冲突）。若某项目极有参考价值但为 GPL/LGPL，必须显式标红“**仅限读思路，禁止拷贝代码/资产**”。
- **未标明 LICENSE（NOASSERTION）或非商用许可（CC-BY-NC）**：必须显式标注风险，不得归入“可直接集成”。
- **商标风险提示**：涉及真实 F1 商标、真实车队涂装或真实赛道版权的资源，需注明“仅原型参考，发布需原创化”。

## 4. 交付格式要求
请只读调研（不修改任何现有游戏工程、不下载超大仓库二进制文件），在 `D:\f1\Analysis\DSF\Research\UE5_EA_F1_OpenSource.md` 输出结构化报告，并把关键仓库元数据存入 `_sources/`：
1. **顶部总览速查表**：按方向 A–F 分组，列明 `项目名 | 链接 | 许可证 | 最近更新时间 | UE 5.6 兼容性 | 集成难度(低/中/高) | 推荐级别(P0直接用 / P1改造用 / P2仅参考 / 避坑)`。
2. **逐项技术卡**：包含可直接复用的具体类/模块路径、依赖项、在 `UE5 Optimized`（无 Lumen/Nanite/VSM）与 8GB 显存上的性能/内存风险、以及对接现有 `FormulaBenchmark`（`FormulaCarActor` / `FormulaTrackManager` / `FormulaRaceManager` / `FormulaEnvironmentManager`）的改造建议。
3. **Top 8 立刻可落地的“最小组合包”清单**：从调研结果中挑出最干净、最省工作量的 8 个组件，组成「第 1 步（驾驶+风景）→ 第 2 步（EA F1 UI/MFD）→ 第 3 步（胎衰+AI 进站策略）」的直接落地清单。
```
