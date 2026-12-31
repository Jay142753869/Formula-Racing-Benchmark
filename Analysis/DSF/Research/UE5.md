# UE5 开源/官方资源专项调研

> 调研日期：2026-12-31。方法：读取官方文档页面、本机已安装 UE 5.6.1（CL 44394996）模板与插件目录、GitHub API 元数据、仓库 README/许可证与文件树（未下载完整仓库正文，见 `Research/_sources/`）。
> 目标：2022–2025 地效时代规则的**原创**方程式赛车游戏，优先参考 2024 赛季技术体系。
> 本调研只给集成建议，未向现有工程接入任何插件。

## 0. 结论速览

| 资源 | 类型 | 许可证 | 维护/版本 | 集成难度 | 对项目价值 |
| --- | --- | --- | --- | --- | --- |
| Vehicle Template（Timetrial 变体） | UE 官方模板 | UE EULA + Epic Content License | 随 UE 5.6.1 内置 | 低 | **高（圈速/检查点/UI/输入样板）**，车辆物理不适合 F1 |
| Chaos Vehicles | UE 官方插件 | UE EULA | 随 UE 5.6.1 内置（Experimental 目录） | 中 | **高（可直接跑起来的车辆物理底座）**，空气动力学/ERS/DRS 需自研 |
| KinetiForge Vehicle System | 第三方 C++ 插件 | MIT | 活跃（2026-12-27 推送；5.3 基线，自述 5.5/5.6 曾通过测试） | 中–高 | **中高（现成悬挂/轮胎/传动/大气动组件）**，需核对 5.6 编译与许可合规 |

---

## 1. UE 官方 Vehicle Template — Timetrial 变体

- **项目名称**：Unreal Engine Vehicle Template（Timetrial variant）
- **官方地址**：https://dev.epicgames.com/documentation/en-us/unreal-engine/vehicle-template-in-unreal-engine
- **许可证**：Unreal Engine EULA；模板内容受 Epic Content License Agreement 约束（可随项目以目标代码形式商用分发；不得作为独立素材再分发；**不得与 GPL/LGPL（动态链接共享库除外）/CC BY-SA 内容组合**）。
- **依赖**：`ChaosVehiclesPlugin`、`UMG`、`RawInput`（本机 `TP_VehicleAdv.uproject`）；C++ 工程模板。
- **支持版本**：本机 UE 5.6.1 自带 `Templates/TP_VehicleAdv`（含 `Source/TP_VehicleAdv/Variant_TimeTrial` 与 `Content/Variant_TimeTrial`）与 `TP_VehicleAdvBP`。官方文档列出的变体为 None / Timetrial / Offroad。
- **最近维护**：随引擎版本由 Epic 维护；本机版本 5.6.1。
- **可直接利用模块**：
  - 计时赛玩法：`TimeTrialGameMode`、`TimeTrialPlayerController`、`TimeTrialTrackGate`（检查点/门）、`TimeTrialUI`、`TimeTrialStartUI`；
  - 车辆与输入样板：`Content/VehicleTemplate`（载具蓝图、输入、地图、基础网格/材质）、`Content/Variant_TimeTrial`（检查点地图与 UI 蓝图）。
- **对应源代码位置**：
  - `D:\DevTools\Epic Games\UE_5.6\Templates\TP_VehicleAdv\Source\TP_VehicleAdv\Variant_TimeTrial\TimeTrialGameMode.cpp/.h`
  - `...\Variant_TimeTrial\TimeTrialPlayerController.cpp/.h`
  - `...\Variant_TimeTrial\TimeTrialTrackGate.cpp/.h`
  - `...\Variant_TimeTrial\UI\TimeTrialUI.cpp/.h`、`UI\TimeTrialStartUI.cpp/.h`
  - 内容：`Templates\TP_VehicleAdv\Content\Variant_TimeTrial\{Blueprints,Maps}`、`Content\VehicleTemplate\{Blueprints,Input,Maps,Meshes}`
- **集成难度**：**低（UI/检查点/圈速逻辑）**；**中（把模板车辆替换为我们的 2024 赛车与空气动力学）**。
- **潜在兼容性问题**：
  - 模板车辆是通用街车/越野向参数，不是方程式；直接使用会与 2024 地效赛车手感差异大；
  - 模板蓝图/输入依赖旧模板路径与 Enhanced Input 资产，迁移到已有 `FormulaBenchmark` 工程需重建引用；
  - 模板地图与检查点按模板场景尺度制作，换到 2.25 km 原创赛道需要重新摆放门与触发体；
  - Epic Content License 的 LGPL 组合限制意味着 **不能把 TUMFTM LGPL 数据/代码直接并入含 Epic 模板内容的 UE 工程**（见 `Shared_Resources.md`）。
- **独立素材授权限制**：模板资源不可作为独立素材包再分发；随游戏分发无额外费用（适用 UE EULA 版税规则）。
- **实际价值**：**高**。可把 `TimeTrialTrackGate` + 圈速 UI + 起跑/计时流程作为原型起点，节省赛段计时、检查点判定、UI 绑定的样板工作；但只能作为玩法骨架，车辆动力学需替换/扩展。

## 2. UE 官方 Chaos Vehicles

- **项目名称**：Chaos Vehicles（`ChaosVehiclesPlugin`，另有 `ChaosModularVehicle` 模块化实验版本）
- **官方地址**：https://dev.epicgames.com/documentation/en-us/unreal-engine/chaos-vehicles-in-unreal-engine （文档站；本机插件路径如下）
- **许可证**：Unreal Engine EULA（随引擎商用，受 UE 版税条款约束）。
- **依赖**：Chaos Physics；车辆需要 Skeletal Mesh + Physics Asset + Animation Blueprint + Vehicle Blueprint + Wheel Blueprint；`ChaosVehiclesPlugin` 已在 `Templates/TP_VehicleAdv.uproject` 中启用。本机另有 `Engine\Plugins\Experimental\ChaosModularVehicle`。
- **支持版本**：UE 5.6.1 内置（本机 `Engine\Plugins\Experimental\ChaosVehiclesPlugin\ChaosVehiclesPlugin.uplugin`）。UE5 各版本接口有演进，官方文档部分页面仍停留 4.27 示例。
- **最近维护**：Epic 随引擎维护；插件位于 `Experimental`，API 可能随版本变动。
- **可直接利用模块**：
  - `ChaosWheeledVehicleMovementComponent` / `WheeledVehiclePawn`：发动机扭矩曲线、离合/变速箱（多挡位、自动/手动换挡）、差速器、制动、转向、悬挂；
  - 轮胎滑移曲线（Forward/Sideways friction curve、Peak/Normalized 等）；
  - `ChaosModularVehicle`：把发动机、变速箱、悬挂、车轮拆成独立模块，更接近方程式赛车调校；
  - 输入与相机样板可参考 `TP_VehicleAdv`。
- **对应源代码位置**：
  - `D:\DevTools\Epic Games\UE_5.6\Engine\Plugins\Experimental\ChaosVehiclesPlugin\Source\ChaosVehicles\`（`ChaosWheeledVehicleMovementComponent.cpp`、`ChaosVehicleWheel.cpp` 等）
  - `D:\DevTools\Epic Games\UE_5.6\Engine\Plugins\Experimental\ChaosModularVehicle\Source\`
- **集成难度**：**中**。基础车辆可较快跑通，但要把 2024 F1 的 8 挡变速箱、DRS、ERS、地效空气动力学、轮胎温度/衰减调到可信，需要大量参数标定与 C++ 扩展。
- **潜在兼容性问题**：
  - 插件是通用车辆模型，没有现成的 F1 空气动力学（前/后翼、地效底板、DRS 主动减阻）、ERS 能量管理、能量回收与部署规则；
  - 轮胎模型为经验曲线，缺少 F1 级的胎温/胎压/载荷敏感性与热衰退；
  - 若车辆使用静态网格（当前 `FormulaCarActor` 就是 StaticMesh + 运动学回放），Chaos 需要改为骨骼网格/物理资产，资产与动画管线要重建；
  - 5.6 中插件处于 Experimental，升级 5.7+ 时需复核 API/序列化。
- **独立素材授权限制**：插件本身属引擎代码，按 UE EULA；不涉及独立素材授权。
- **实际价值**：**高**。是 UE5 路线上最省事的物理底座；可先接 8 挡齿轮比与扭矩曲线，再叠加自研空气动力学/DRS/ERS 力与能量逻辑；若项目追求强 F1 手感，仍建议自研或基于 KinetiForge 扩展。

## 3. KinetiForge Vehicle System

- **项目名称**：KinetiForge Vehicle System（插件名 KinetiForge）
- **官方地址**：https://github.com/myoozy/KinetiForge-Vehicle-System
- **许可证**：MIT（GitHub API 元数据；仓库 LICENSE 未单独下载全文）。代码与内容总体受 MIT 约束，仍建议接入前核对 `Content/` 默认资产是否附带额外声明。
- **依赖**：纯 C++ UE5 插件（`KinetiForge.uplugin`，含 `AsyncTickPhysics`、`KinetiForge` 模块以及演示工程）；不依赖第三方物理库（基于 UE Physics/Chaos）；需要 C++ 编译环境（本机 VS2022 Build Tools 可用）。
- **支持版本**：README 明确 **UE 5.3 为开发基线**；UE 5.7 最近复测通过；UE 5.5、5.6、5.8 早期测试通过但近期未复验；UE 5.4 未确认。**UE 5.6.1 需实际编译验证**。
- **最近维护**：**活跃**。GitHub 元数据：创建 2025-09-19，最近推送 2026-12-27（调研日 2026-12-31 前 4 天），196 stars、24 forks、12 open issues，无归档，仓库约 77.5 MB。
- **可直接利用模块**：
  - 轮胎：combined slip（纵横向耦合）、relaxation length、load sensitivity；
  - 悬挂：straight axle / MacPherson / double wishbone / solid axle 实时几何，支持 lookup-table；
  - 传动：1D drivetrain（engine、clutch、gearbox、differential、transfer case、axles、wheels）；
  - 电子辅助：基础 TC、ABS、自动变速箱；
  - 空气动力学：Simplified airfoil、aerodynamic volume 组件；
  - 示例与测试：`Content/DefaultConfigs`（曲线资产：Fy、Fx、downforce、camber、anti-roll 等）、`Source/**/Tests`（大量单元/集成测试）。
- **对应源代码位置**（仓库文件树，非本地检出）：
  - 插件描述：`KinetiForge.uplugin`
  - 主模块：`Source/KinetiForge/`（`Private/Tests/VehicleEngineTests.cpp`、`VehicleDrivetrainExtractionTests.cpp`、`VehicleDriveIntegrationTests.cpp` 等）
  - 异步物理：`Source/AsyncTickPhysics/`（`AsyncTickManager`、`AsyncTickPawn`）
  - 文档：`Docs/GettingStarted.md`、`Docs/SourceGuide.md`、`Docs/PhysicsModels.md`、`Docs/RuntimeMaintenance.md`
  - 默认数据：`Content/DefaultConfigs/Curves/*`、`Meshes/*`
- **集成难度**：**中–高**。C++ 插件加入工程需编译；组件较丰富，但要在 2024 F1 上达到可信圈速，需要把 F1 参数（质量分配、空气动力学、轮胎曲线、8 挡齿比）映射到其模型，并补齐 DRS/ERS。
- **潜在兼容性问题**：
  - UE 5.6/5.7 版本适配仅 README 自述，需本机实际编译与运行验证；
  - 当前项目 UE 示例车辆是自研运动学回放 Actor（`FormulaCarActor`，StaticMesh 轮组），改接插件需要新的骨架/物理表示与输入控制；
  - README 明确限制：无直接 camber-thrust 模型、未验证摩托/自行车；P1–P4 电机 API 与 ESP 未实现 → **ERS 混动能量模型需自研**；
  - 版本升级有类名/属性改名风险，需按 README 迁移 `CoreRedirects` 并重存资产；
  - MIT 与 UE 工程兼容（可商用，保留版权声明）；与 Epic 模板混用无 LGPL 问题。
- **独立素材授权限制**：MIT 允许商用与修改；`Content/DefaultConfigs` 随仓库提供，按 MIT 处理；如未来加入 Marketplace 资产需另行核对。
- **实际价值**：**中高**。适合作为“比 Chaos 原生更可调的 C++ 物理层”，尤其悬挂几何、轮胎 load sensitivity、传动链与现成测试；但 ERS/DRS/F1 空气动力学仍需自研，且要承担 5.6 适配与合并成本。

## 4. 与当前原型的衔接判断（仅技术选项，不替代 Codex 决策）

1. **最快验证路线**：以当前 `FormulaBenchmark` 的车辆/赛道/相机视觉为底座，接入 **Chaos Vehicles** 或 **KinetiForge** 作为物理层；把现有 `FormulaCarActor` 的视觉网格绑定为物理车体的表现层。
2. **官方模板的圈速门与 UI** 可独立移植到现有 HUD，但注意不要引入未经确认的 LGPL 资产/数据。
3. 无论选 Chaos 还是 KinetiForge，以下均无法直接复用、需要自主开发：**8 挡变速箱规则与换挡逻辑的 F1 标定、DRS 检测/致动与减阻、ERS 能量回收/部署/规则、2024 地效空气动力学图（前翼/底板/扩散器/尾翼）、轮胎温度与衰退、圈速/幽灵车**。其中 Chaos 提供通用变速箱骨架，KinetiForge 提供更细的传动/悬挂组件，但 F1 策略与规则代码都需自写。
