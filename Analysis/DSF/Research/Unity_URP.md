# Unity URP 开源资源专项调研

> 调研日期：2026-12-31。方法：Unity 6 官方文档、GitHub API 元数据、仓库 README/许可证/文件树（源文件未整仓下载，元数据存档于 `Research/_sources/`）。
> 当前工程基线：Unity **6000.0.85f2** + URP 17.0.4（`Unity-URP/ProjectSettings/ProjectVersion.txt`）。目标游戏：2022–2025 地效时代规则的原创方程式赛车游戏，优先参考 2024 赛季体系。未向工程接入任何插件。

## 0. 结论速览

| 资源 | 类型 | 许可证 | 维护/版本 | 集成难度 | 对项目价值 |
| --- | --- | --- | --- | --- | --- |
| WheelCollider | Unity 内置组件 | Unity 引擎许可（随编辑器/运行时） | Unity 6000.0 文档现行 | 低 | **中（原型/AI/简单圈速验证）**，轮胎物理不足以支撑 2024 F1 手感 |
| TLabVehiclePhysics | 开源 Unity 工程/组件 | MIT | 活跃（2026-10-08 推送；2022.3.19f1 + URP） | 中 | **中高（Pacejka 轮胎 + LUT 下压力 + 8 字/计时赛样板）**，需升级到 Unity 6 并处理子模块/第三方 SDK |
| Randomation Vehicle Physics | 开源 Unity 工程 | 代码 MIT；模型/贴图公有领域；音频混合许可 | 低（最近推送 2022-11-13；测试到 2019.2.9） | 中 | **中（完整通用车辆系统与传动/悬挂参考）**，偏街车，需大改为 F1 且旧输入/工程设置冲突多 |

---

## 1. Unity 内置 WheelCollider

- **项目名称**：Wheel Collider（`UnityEngine.WheelCollider`）
- **官方地址**：https://docs.unity3d.com/6000.0/Documentation/Manual/class-WheelCollider.html
- **许可证**：Unity 引擎/编辑器许可（随 Unity 使用，无独立开源许可证）。
- **依赖**：Unity 内置 PhysX 物理、Rigidbody、WheelCollider 组件；无需第三方包。
- **支持版本**：Unity 6000.0 文档现行（本机安装 6000.0.85f2 可用）。
- **最近维护**：Unity 官方长期维护的内置组件（文档 "Last updated 4 months ago"，相对调研日）。
- **可直接利用模块**：
  - 内置悬挂（Spring/Damper/Target Position/Suspension Distance）；
  - 基于滑移的纵向/横向摩擦曲线（Extremum/Asymptote Slip/Value、Stiffness）；
  - `motorTorque`、`brakeTorque`、`steerAngle`、`GetGroundHit`、`GetWorldPose` 等标准 API；
  - 可用于快速搭建 8 挡自动/手动变速逻辑与基础圈速原型。
- **对应源代码位置**：Unity 引擎内置组件（非项目源码）；当前工程无任何 WheelCollider 使用（`Unity-URP/Assets/Scripts` 为运动学样条回放）。
- **集成难度**：**低**。接入一个 `Rigidbody` + 四轮 `WheelCollider` 即可跑起来。
- **潜在兼容性问题**：
  - 每轮单接触点、摩擦曲线是简化经验模型，无法表达 F1 级轮胎载荷敏感性、胎温/胎压、combined slip 细节；高速下压力与地效需要额外施加力；
  - 需要严格固定 `FixedUpdate` 步长与物理参数，不同帧率下行为可能变化；不适合直接作为“圈速可信”的物理基准；
  - 与当前样条的确定性回放（`FormulaCarController` / `RaceGridManager`）架构不同，需新增玩家控制模式而非替换回放；
  - 做 22 车 AI 时性能开销需验证（每车 4 个 WheelCollider）。
- **独立素材授权限制**：无额外素材；仅引擎组件。
- **实际价值**：**中**。适合快速验证输入、挡位、圈速、幽灵车闭环，或在物理精度要求不高的 AI 车上使用；要达到 2024 F1 手感，建议用自研轮胎/气动模型或参考 TLab/Randomation 的实现。

## 2. TLabVehiclePhysics

- **项目名称**：TLabVehiclePhysics（"Open Source WheelCollider for Unity"）
- **官方地址**：https://github.com/TLabAltoh/TLabVehiclePhysics
- **许可证**：**MIT**（仓库根 `LICENSE.md`，Copyright (c) 2023 TLabAltoh）。
- **依赖**：
  - Unity **2022.3.19f1** + **URP**（README 明确 Prerequisites）；
  - Git 子模块（`.gitmodules`）：`Assets/TLab/TLabCurveTool`、`Assets/TLab/Unity-SDF-UI-Toolkit`、`Assets/TLab/TLab-Spline`（均为 TLabAltoh 仓库，需 `git submodule update --init`）；
  - 演示内含 Logitech G29 SDK 封装（`Assets/TLab/TLabVehiclePhysics/Script/Runtime/G29Plugin/Logitech SDK`）与 PC 输入；**G29 SDK 属 Logitech 第三方代码，不等同 MIT**，若使用方向盘外设需单独核对 Logitech SDK 许可；
  - URP 管线与 `com.unity.render-pipelines.universal`（工程 Packages 中锁定）。
- **支持版本**：开发/验证基线 2022.3.19f1 URP。当前工程为 Unity 6000.0.85f2，**需实际升级验证**（API 变更、URP 17 渲染特性、Input/Editor 脚本兼容）。
- **最近维护**：**活跃但社区很小**。GitHub：创建 2023-05-14，最近推送 **2026-10-08**；15 stars、2 forks、0 open issues；仓库约 427 MB（含 Media/演示资源，体量主要来自二进制素材）。
- **可直接利用模块**：
  - `Pacejka` / `MultiPacejka`：Pacejka 轮胎模型与 LUT 工具，支持纵向/横向力、滑移角/滑移率、yaw 相关插值；
  - `AeroDynamics` + Front/Rear Downforce Multi-LUT：多查表下压力（可扩展 DRS 状态切换表）；
  - `Engine` / `EngineInfo`：扭矩曲线（Multi-LUT）与转速；
  - `Vehicle` / `DriveData`：车辆装配、驱动数据；
  - 计时赛：`CheckPoint`、`CheckPointManager`、`FinishCallback`、`CountDown`、`Timer`、`TachoMeter`（挡位/速度 UI）；
  - 相机/输入：`CameraInputManager`、`InputManager`、`VirtualInputAxis`。
- **对应源代码位置**（仓库文件树，非本地检出）：
  - 核心物理：`Assets/TLab/TLabVehiclePhysics/Script/Runtime/{Vehicle.cs, AeroDynamics.cs, DriveData.cs}`
  - 轮胎：`.../Script/Runtime/PacejkaTool/{Pacejka.cs, MultiPacejka.cs, PacejkaUtil.cs}`
  - 引擎：`.../Script/Runtime/Engine/{Engine.cs, EngineInfo.cs}`
  - 计时/UI：`Assets/Scripts/Runtime/Game/TimeAttack/{CheckPoint.cs, CheckPointManager.cs, FinishCallback.cs}`、`Assets/Scripts/Runtime/UI/{Timer.cs, TachoMeter.cs, CountDown.cs}`
  - 输入：`.../Script/Runtime/Input/{InputManager.cs, CameraInputManager.cs}`
  - 编辑器工具：`.../Script/Editor/Pacejka/{PacejkaEditor.cs, MultiPacejkaEditor.cs}`
- **集成难度**：**中**。需要：初始化子模块 → 升级到 Unity 6/URP 17 → 剥离 G29 第三方 SDK 与演示场景 → 用我们自己的赛车/赛道资产替换 → 将脚本改名空间并接入现有输入/相机/UI 架构。
- **潜在兼容性问题**：
  - 基线 2022.3，当前工程 6000.0.85f2；`PacejkaEditor` 等 Editor 脚本可能使用旧 `SerializedObject`/`Handles` API；
  - 子模块版本未锁定在 README，需核对 commit；`Unity-SDF-UI-Toolkit` 可能与 URP 的 UI 管线无关但会增加依赖；
  - G29 SDK 为第三方许可，不能默认视为 MIT；
  - 演示资源（车辆模型/贴图/音频）的许可需逐个核对，README 未逐项列出（仅根 LICENSE 为 MIT，建议只取脚本与自建资产，避免直接复用演示美术）；
  - 物理为单刚体 + 射线车轮，缺少完整 8 挡变速箱/ERS/DRS 规则；`AeroDynamics` 可加 DRS LUT，但变速箱与能量管理要自写。
- **独立素材授权限制**：代码 MIT；**演示内模型/贴图/音频与 Logitech SDK 不在 MIT 明确覆盖内**，接入时只取代码并保留 LICENSE 声明即可规避。
- **实际价值**：**中高**。如果走 Unity 自研物理，TLab 的 Pacejka + Multi-LUT 下压力 + 计时赛 UI 是可直接抄思路/改代码的成熟样板；但需承担升级到 Unity 6 的移植成本。

## 3. Randomation Vehicle Physics

- **项目名称**：Randomation Vehicle Physics
- **官方地址**：https://github.com/JustInvoke/Randomation-Vehicle-Physics
- **许可证**：
  - **代码：MIT**（仓库根 `MIT LICENSE.txt`；README 明确代码 MIT，可商用，需保留版权与许可声明）；
  - **模型与贴图：公有领域**（README："All models and textures are public domain"）；
  - **字体**：Roboto 为 Apache-2.0；
  - **音频**：来自 freesound.org，混合 CC0 / CC-BY 3.0 / CC Sampling Plus 1.0，README 列有逐条链接，**商用前需逐条核对署名/授权**（部分 CC Sampling Plus 已废弃但仍适用）。
- **依赖**：Unity 引擎；无外部包；但依赖旧版 Input Manager/旧工程设置。GitHub 元数据：语言 C#，仓库约 68 MB（含演示资产与 PDF 手册）。
- **支持版本**：README：原为 Unity 5.6 开发，**最后测试版本 Unity 2019.2.9**。当前 Unity 6000.0.85f2 属跨代迁移，未验证。
- **最近维护**：**低**。最近推送 2022-11-13；创建 2017-01-06；947 stars、196 forks、24 open issues；无归档但基本处于维护停滞。
- **可直接利用模块**：
  - 车辆动力学：`Wheel.cs`、`Suspension.cs`、`SuspensionPart.cs`、`VehicleParent.cs`、`AntiRollBar` 相关（需看源码确认）；
  - 传动：`GasMotor.cs`、`Motor.cs`、`GearboxTransmission.cs`（多挡位齿轮比，含自动/手动）、`ContinuousTransmission.cs`、`DriveForce.cs`；
  - 地面/摩擦：`GroundSurfaceMaster.cs`、`GroundSurfaceInstance.cs`、`TerrainSurface.cs`（不同路面摩擦）；
  - 相机/输入：`CameraControl.cs`、`BasicCameraInput.cs`；
  - 原型辅助：`FollowAI.cs`（路点 AI）、`VehicleDamage.cs`、`DetachablePart.cs`、`VehicleHud.cs`、`PerformanceStats.cs`。
- **对应源代码位置**（仓库文件树）：
  - `Assets/Scripts/Drivetrain/{GasMotor.cs, Motor.cs, GearboxTransmission.cs, ContinuousTransmission.cs, DriveForce.cs, Wheel.cs, Transmission.cs}`
  - `Assets/Scripts/Vehicle/`（`VehicleParent.cs` 等，具体文件见仓库树）
  - `Assets/Scripts/Ground/{GroundSurfaceMaster.cs, GroundSurfaceInstance.cs}`
  - `Assets/Scripts/Camera/{CameraControl.cs, BasicCameraInput.cs}`
  - `Assets/Scripts/AI/{FollowAI.cs, VehicleWaypoint.cs}`
  - 文档：`Assets/RVP_Manual.pdf`
- **集成难度**：**中**。代码结构清晰，但要把一辆“通用街车”改成 2024 F1：
  - 需重写/重标定轮胎与悬挂（偏乘用车）；
  - 需自写 F1 空气动力学（地效、DRS）、ERS、8 挡序列式换挡策略；
  - 需迁移旧 Input Manager 到新输入系统、清理演示资源/工程设置冲突；
  - Unity 6000 兼容性未知（2019 代码可能使用已弃用 API）。
- **潜在兼容性问题**：
  - 最后测试 2019.2.9，Unity 6 的物理/输入/渲染 API 变更可能造成编译/行为问题；
  - 旧演示工程可能覆盖/冲突 `ProjectSettings`（README 提醒合并工程设置要小心）；
  - 音频许可混合，演示场景直接打包有合规风险；
  - 无 DRS/ERS/现代 F1 规则。
- **独立素材授权限制**：模型/贴图公有领域；**音频需逐条署名/限制核对**；Roboto 字体 Apache-2.0。
- **实际价值**：**中**。适合作为“多挡变速箱 + 地面摩擦 + 通用车辆系统”的参考实现；直接接入当前 Unity 6 URP 工程成本较高，且对 F1 目标仍缺核心系统。

## 4. 与当前原型的衔接判断（仅技术选项，不替代 Codex 决策）

1. 当前 URP 示例是**运动学样条回放 + 程序化车辆**（`FormulaCarController.cs`、`RaceGridManager.cs`），没有真实轮胎物理；接入任一车辆物理方案都需要新增“玩家驾驶模式”，保留回放模式用于基准/幽灵。
2. 若选 Unity 内置 `WheelCollider`：最快打通输入→车辆→圈速→幽灵车闭环；但 2024 F1 的空气动力学、轮胎与 ERS 仍需大量自研，适合先做玩法原型。
3. 若选 TLabVehiclePhysics：可复用 Pacejka + LUT 下压力 + 计时赛 UI，但需先完成 Unity 6 升级、子模块与第三方 SDK 清理；适合作为自研物理的起点。
4. 若参考 Randomation：主要借鉴 `GearboxTransmission` 的挡位模型与地面摩擦系统；不建议整包迁入当前工程。
