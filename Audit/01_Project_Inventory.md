# 工程清单、需求矩阵与变更边界

## 证据版本

审查依据为用户的独立审计任务书与最新两阶段约束、`AGENTS.md`、根和两个 Unity README、`Docs/00–03`、`Configs/` 九份 JSON、当前源码和资源。未发现另存的开发原始提示词。以用户最新阶段约束为准，README 中计划生成的文件不计作已完成证据。

|本机时间 UTC+8，2026-12-30|完整清单|文件|较上次新增 / 变更 / 移除|
|---|---|---:|---|
|14:53:32–33|[baseline](Evidence/baseline/inventory.json)|140|首次读取|
|14:55:49–51|[review](Evidence/review/inventory.json)|276|136 / 7 / 0|
|15:00:06–08|[cutoff](Evidence/cutoff/inventory.json)|346|70 / 14 / 0|

三次 HEAD 均为 `main` 上的 `23f71ad4b186bf68c358a476e5165d045cfcf43b`。可见历史一条，提交时间 14:37:54。末次清单含 55 个目录（含根），18 个索引文件、319 个未跟踪文件、9 个忽略的 pyc。未见已跟踪文件的暂存或工作区差异。三次读取均无扫描报错，末次 346 个文件均有 SHA-256，无零字节文件。仅恢复 HEAD 无法复现审查现场。

`inventory.json` 包含起止时间、起止 HEAD、最近历史、Git porcelain v2、索引对象、目录、文件字节数、mtime_ns、散列及相邻差分。排除 .git 和 Audit。`sources.zip` 保存符合扩展名、低于 2 MiB 的文本，末次 131 个。二进制资源保留散列，不复制整套工程。并发开发中逐文件读取，非原子快照。未跟踪文件两次读取间的短暂版本可能无法恢复。

## 范围和状态

|对象|快照证据|状态与边界|
|---|---|---|
|共用协议|Configs 9 份，Docs 4 份，权重合计 100|VERIFIED 文件、结构与合计，非实测评分|
|共享几何|SharedAssets 共 215 文件，49 对 OBJ/GLB，6 段赛道，22 格位|VERIFIED 源网格计数及路径，未核导入后几何|
|材质、天空、预览|Textures 55 个文件，含 4 份 HDR，预览 3 张|PARTIAL 存在且看过预览，采样通道及运行时绑定待核|
|Unity URP|28 文件，manifest、7 个项目设置、Editor、Runtime、Shader|IMPLEMENTED_UNVERIFIED 具备生成、运行及采集源码|
|Unity HDRP|27 文件，具备同类结构、Volume 和自定义沥青 Shader|IMPLEMENTED_UNVERIFIED 需核实际材质和功能开关|
|UE|31 文件，uproject、4 份 ini、Game/Editor Target、Build.cs、C++ 与 Python|IMPLEMENTED_UNVERIFIED 地图、模块和打包待复验|
|自动化|Tools 21 文件及根 6 个 ps1|PARTIAL 语法与调用链已查，错误传播和来源隔离待改|
|统计与消融|12 个核心场景 × 3 引擎，6+8+8 个消融单元|PARTIAL 计划 84 次核心、22 次消融，未含冷启动、截图或覆盖参数|
|构建、实机、画面、正式报告|Builds 仅 .gitkeep，Results 仅环境 JSON，未见 Docs/04–10|NOT_TESTED 开发中，未判缺交或验收失败|

两个 Unity 工程的 `ProjectSettings/ProjectVersion.txt:1–2` 均写 6000.0.32f1，修订号为全零占位。Packages/manifest.json 锁定 Core 和各自 SRP 17.0.3。未见 packages-lock、.meta、.unity、.mat。GraphicsSettings.asset:7 与 QualitySettings.asset:47,96,145,194 均为 fileID 0。两个 ProjectBootstrap 在初始化时生成、关联管线与场景，见 URP:353–397,557–575 和 HDRP:49–63,281–345。现有空引用不足以证明最终管线失效，需在生成后重查 GUID、脚本丢失、Shader 和 Player 实际管线。

UE 的 EngineAssociation 为空。DefaultEngine.ini:1–12 配置 FormulaCircuit、FormulaBenchmarkGameMode、DX12 和 SM6。DefaultGame.ini:8–20 配置 Cook 地图和 NonUFS 数据。`Content/Python/setup_ue5_project.py:1433–1456` 负责数据、材质、网格和地图生成，`FormulaBenchmarkGameMode.cpp:14–25` 调用子系统，后者启动场景、车群和采集。未见 .umap、.uasset、已打包 EXE，不能从配置推断地图可加载。5.6 是本次核对版本，未将其行为外推为全部 5.5–5.7 构建结果。

## 资源复核

[独立计算](Evidence/cutoff/contracts.json)对 49 对散列匹配的网格读取 OBJ 面记录和 GLB 索引访问器计数，逐对相同，合计 194,154 三角面，与 asset_manifest 的汇总一致。总和包含互斥 LOD 和未实例化资源，不能作为单帧可见三角数。车身 LOD0/1/2 分别为 25,718 / 9,238 / 3,898，前后轮各为 3,304 / 1,284 / 496，九项均在机器契约预算内。校验不覆盖索引越界、法线、缝、完整拓扑和引擎导入结果。

赛道 JSON 有 1,125 个递增样点，闭合三维折线长 2,250.43 m，标称 2,250 m，宽 13 m，主直道字段为 678 m，目标速度范围 80–320 km/h。道路、道具与车体显式引用均可找到。配置含维修建筑 3、看台 7、龙门 4、泛光灯 34、树 242、刹车牌 9、广告牌 24、反射探针 18。远景由导入器硬编码，另见问题 06。

查看了 `SharedAssets/Previews/` 三张图，水印和 `Tools/AssetGenerator/generate_previews.py:213,304,454` 一致。可见独立车轮、翼片、Halo、俯视赛道及四套天空和纹理样张。图中速度来自目标曲线，无法验证接地、运动反射、抗锯齿或实机画质。开发方在快照后重新生成了两张预览，下列为查看前读取的文件散列，和 cutoff 分开记账，未锁定查看瞬间的字节。

|文件|SHA-256|
|---|---|
|car_multiview_preview.png|26485d46e313e79731a01d6a44cf3d04dbb9bec903cedd4ee404c5a966f889d8|
|circuit_layout_and_telemetry_preview.png|c06c3c1caf6e022e8d64ca13d603a4d022e8fe672c573dff6b37e6e06dceba37|
|textures_and_skies_contact_sheet.png|b8d074bd902ae6062f98cf0987f3440507355b56cf6fed583c2f49767274c7b3|

原创建模代码和授权声明可追踪，素材来源权属未进行外部鉴定。当前证据适合继承几何生成、配置和命令行接口。车辆运动和合成负载暂限原型用途。
