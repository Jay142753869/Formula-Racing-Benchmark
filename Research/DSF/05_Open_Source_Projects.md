# 05 · 开源项目与可复用资源（Direction 5）

> **元数据采集时间：2026-12-30**，来自 GitHub REST API `/repos/{owner}/{repo}`（license、pushed_at、stargazers_count、language 原样抄录）与源码目录列举（仅列已核实的路径）。star 与最近推送会随时间变化，引用时请注明日期。
> **合规底线**：GPL/LGPL/AGPL 项目（R32/R35/R43/R44/R45 等）只能读思路、公式与接口设计，**不得复制代码或资产**进闭源游戏；NOASSERTION 项目复用前必须人工阅读 `LICENSE`。本调研未复制任何第三方代码。
> 集成难度：低 = 可直接引用/包管理；中 = 需要独立模块适配或跨语言封装；高 = 架构级引入（构建系统、大依赖）。

## 总览表

| # | 项目 | 仓库/主页 | 许可证 | 语言 | 最近 push | ★ | 类别 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | Project Chrono | [R30] github.com/projectchrono/chrono | BSD-3-Clause | C++ | 2026-12-29 | 3259 | 多体动力学 / 轮胎模型 |
| 2 | Open-Car-Dynamics (TUM) | [R31] github.com/TUMFTM/Open-Car-Dynamics | Apache-2.0 | C++ | 2026-11-13 | 166 | 双轨车辆动力学库 |
| 3 | sim_vehicle_dynamics (TUM) | [R32] github.com/TUMFTM/sim_vehicle_dynamics | LGPL-3.0 | MATLAB | 2022-06-22 | 154 | 车辆动力学参考模型 |
| 4 | VDrift | [R35] github.com/VDrift/vdrift | GPL-3.0 | C++ | 2026-12-27 | 427 | 开源赛车游戏 |
| 5 | NVIDIA PhysX | [R36] github.com/NVIDIA-Omniverse/PhysX | BSD-3-Clause | C++ | 2026-12-29 | 4913 | 物理 SDK（含 Vehicle） |
| 6 | Bullet3 | [R37] github.com/bulletphysics/bullet3 | NOASSERTION（zlib，待核） | C++ | 2026-10-09 | 15037 | 物理 SDK（btRaycastVehicle） |
| 7 | ArcadeCarPhysics | [R40] github.com/SergeyMakeev/ArcadeCarPhysics | MIT | C# | 2020-03-10 | 463 | Unity 街机车辆物理 |
| 8 | CARLA | [R33] github.com/carla-simulator/carla | MIT | C++ | 2026-12-28 | 14922 | Unreal 自动驾驶仿真平台 |
| 9 | AirSim | [R34] github.com/microsoft/AirSim | NOASSERTION（待核） | C++ | 2026-09-15 | 18726 | UE/Unity 无人载具仿真 |
| 10 | TORCS | [R44] sourceforge.net/projects/torcs | GPL-2.0 | C++ | 未核 | — | 开源赛车模拟器 |
| 11 | Speed Dreams | [R45] speed-dreams.net | GPL-2.0+ | C++ | 未核（社区称 2026 仍有 2.4.x 发布，B 级） | — | TORCS 衍生赛车模拟器 |
| 12 | SuperTuxKart | [R38] github.com/supertuxkart/stk-code | NOASSERTION（待核） | C++ | 2026-12-20 | 5562 | 卡丁车竞速游戏（非模拟） |
| 13 | RoadArchitect | [R39] github.com/FritzsHero/RoadArchitect（原 [R47] MicroGSD） | MIT | C# | 2026-10-08 | 371 / 989 | Unity 程序化道路 |
| 14 | f1-telemetry-client | [R41] github.com/racehub-io/f1-telemetry-client | MIT | TypeScript | 2026-12-08 | 174 | F1 官方游戏 UDP 遥测解析 |
| 15 | gym_torcs | [R46] github.com/ugo-nama-kun/gym_torcs | MIT | C++/Python | 2018-03-21 | 427 | TORCS 的 Gym 接口 |
| 16 | F1TENTH simulator / racetracks | [R42][R43] github.com/f1tenth/… | 无 / GPL-3.0 | C++ / Python | 2022-01-05 / 2023-07-09 | 102 / 96 | 1:10 自动驾驶竞速仿真 / 赛道数据 |

---

## 逐项说明

### 1. Project Chrono（首选参考）
- **功能**：C++ 多体动力学库（含 PyChrono）；`chrono_vehicle` 子模块覆盖轮式/履带车辆、悬架、动力总成、轮胎、驾驶员、地形与可视化。
- **核心代码位置（已核实）**：`src/chrono_vehicle/wheeled_vehicle/tire/` 下有 `ChPac89Tire`、`ChPac02Tire`、`ChFialaTire`、`ChTMeasyTire`、`ChReissnerTire`、`ChANCFTire`（有限元轮胎）、`ChRigidTire` 等；上层 `src/chrono_vehicle/` 含 `ChChassis`、`ChDriveline`、`ChEngine`、`ChTransmission`、`wheeled_vehicle`、`terrain`、`driver`、`powertrain`。
- **可借鉴**：MF89/MF2002 与 Fiala/TMeasy 的**参数化方式与单位约定**；轮胎测试台（自建测试夹具）思路；多体悬架与地形接触。
- **集成难度**：**高**（独立 C++ 库 + CMake + 较重依赖；PyChrono 可先在离线脚本里做参考对照）。
- **已知局限**：不是实时游戏循环，默认求解器面向离线/准实时精度；Pacejka 系数需自备轮胎数据；开源仓库 ≠ 教学文档，需配合 [R55] API 文档读。
- **许可证**：BSD-3-Clause（可闭源集成，保留版权声明）。

### 2. Open-Car-Dynamics（TUM，最适合“可读的 C++ 模块化参考”）
- **功能**：面向自动驾驶赛车的模块化车辆动力学（单轨/双轨模型、轮胎、气动、动力传动、转向执行器）。
- **核心代码位置（已核实目录）**：`lib/ocd_tire_models_cpp/`、`lib/ocd_tire_model_base_cpp/`、`lib/ocd_vehicle_dynamics_double_track_cpp/`、`lib/ocd_vehicle_dynamics_single_track_cpp/`、`lib/ocd_aerodynamics_models_cpp/`、`lib/ocd_drivetrain_rwd_lsd_cpp/`、`lib/ocd_steering_actuator_pt1_cpp/`；另含 `ros2/`、`python3/`。
- **可借鉴**：模型接口切分（基类 + 具体模型）、双轨模型与 LSD 后驱传动实现、气动模型；适合作为未来物理核心的“结构模板”。
- **集成难度**：**中**（Apache-2.0，可改造；需适配到你的固定步长与状态接口）。
- **已知局限**：参数与用例来自 TUM Roborace 场景，不覆盖 F1 地效/热磨损；维护已趋缓（仍有 2026 提交）。

### 3. sim_vehicle_dynamics（TUM）
- **功能**：MATLAB 车辆动力学仿真栈（Roborace 团队软件栈的一部分）。
- **可借鉴**：模型结构、验证用例、与传感器/状态估计的接口；适合做“第二意见”的离线对照。
- **集成难度**：**不适用**（MATLAB；且 **LGPL-3.0** 不可复制进闭源游戏）。
- **已知局限**：2022 后无提交；MATLAB 许可依赖。

### 4. VDrift
- **功能**：开源赛车游戏（C++，较活跃，2026-12 仍有提交）。
- **可借鉴**：游戏循环、输入/回放、车辆与赛道组织方式的阅读材料；**GPL-3.0，代码不可复用**。
- **集成难度**：高（仅作阅读）。
- **已知局限**：GPL 传染性；物理真实度与商业 F1 游戏有差距（未实测）。

### 5. NVIDIA PhysX SDK
- **功能**：物理引擎，含 Vehicle SDK（Raycast/Sweep 车辆、简化轮胎模型、发动机/传动/差速器组件）。
- **核心位置（未逐一核实）**：`physx/compiler/public` 与 `PhysX/physx/source/physxvehicle`（版本不同路径略有差异）。
- **可借鉴**：AI 车/轻量车辆的现成稳定方案；路面材质驱动的摩擦；车辆组件结构。
- **集成难度**：**中**（Unity 已内置 PhysX 车辆能力；UE5 用 Chaos，不接 PhysX）。
- **已知局限**：车辆模型为实时简化，轮胎无 MF/热/磨损级精度，不适合承担主车物理真实度目标。

### 6. Bullet3
- **功能**：物理 SDK，含 `btRaycastVehicle`（经典 raycast 车辆）。
- **可借鉴**：极简原型、AI 车低开销碰撞；算法可读。
- **集成难度**：低（但 Unity/UE 内不直接使用）。
- **已知局限**：raycast 轮胎忽略轮胎宽度/载荷敏感性；驾照考试式手感，非赛车模拟。许可证 GitHub 标 NOASSERTION，实际为 zlib（需核对 `LICENSE`）。

### 7. ArcadeCarPhysics（Unity）
- **功能**：Unity3D 街机车辆物理（C#）。
- **可借鉴**：Unity 侧 WheelCollider 之上的悬浮/扭矩分配组织方式、可读性好。
- **集成难度**：低（MIT，C#）。
- **已知局限**：2020 后无提交，需核对 Unity 6 兼容性；定位是街机手感，不能当 F1 轮胎模型。

### 8. CARLA
- **功能**：基于 Unreal 的自动驾驶仿真平台（C++/Python API、传感器、场景）。
- **可借鉴**：大规模世界流送与 Python 场景编排；传感器数据接口；基准测试/回放架构。**MIT**。
- **集成难度**：**高**（独立引擎分支与资产，不适合并入本项目工程）。
- **已知局限**：车辆物理偏“可控驾驶”而非赛道极限；引擎版本绑定严格；体积巨大。

### 9. AirSim
- **功能**：微软的无人载具（无人机/汽车）仿真器，支持 UE 与 Unity。
- **可借鉴**：UE/Unity 两侧的 C++ 子系统接口、传感器模型、Python 客户端。
- **集成难度**：高（项目整体偏重，且维护活跃但非赛车方向）。
- **已知局限**：GitHub license 字段 NOASSERTION，复用前核 LICENSE。

### 10–12. TORCS / Speed Dreams / SuperTuxKart
- **TORCS**：最经典的开源赛车模拟器/研究平台，内含 AI 机器人（robots）、赛道与车辆 XML 数据；**GPL-2.0**，仅可读 AI 架构与赛道数据组织。
- **Speed Dreams**：TORCS 衍生分支，持续更新（社区称 2026 年仍有 2.4.x，**B 级来源**，官方仓库现托管在官方 Forgejo 而非 GitHub）；**GPL-2.0+**。
- **SuperTuxKart**：街机卡丁车，物理非模拟向；**许可证字段 NOASSERTION**（历史为 GPL 系，需核）；参考价值在渲染/UI/多平台工程，不在车辆动力学。
- **集成难度**：均高（仅阅读）；**已知局限**：GPL 系全部不可闭源复用；物理/画面代际较老。

### 13. RoadArchitect（Unity 程序化道路）
- **功能**：在 Unity 编辑器内由样条生成道路网格、路口、路肩与护栏（C#，MIT）。
- **可借鉴**：道路网格生成、路口拼接、网格缝合；对照 `02` 的 §2 自研 Spline 放样。
- **集成难度**：**中**（老 Unity 代码，导入 Unity 6 需改 API；且 MIT 要求保留版权声明）。
- **已知局限**：面向普通公路，无赛道 bank/路缘石/赛车护栏细节；原仓库 2020 后停更，活跃 fork [R39] 维护较慢。
- **备注**：Unity 官方 `com.unity.splines` 包不是 GitHub 开源（Unity Companion License），仅可在 Unity 内使用。

### 14. racehub-io/f1-telemetry-client
- **功能**：Node/TS 解析 Codemasters/EA F1 系列游戏的 UDP 遥测包（MIT，2026-12 仍更新）。
- **可借鉴**：**遥测字段清单与包结构**（速度/挡位/转速/四轮温度与磨损/燃油/ERS/轮胎配方等）——可直接作为本项目自研遥测协议（对齐 `Configs/benchmark_matrix.json` 的 telemetry CSV）的字段参考与对照验证。
- **集成难度**：低（仅参考格式，或作为外部回放工具）。
- **已知局限**：仅解析协议，不含物理；仅覆盖该游戏版本。

### 15–16. gym_torcs / F1TENTH
- **gym_torcs**：TORCS 的 OpenAI Gym 包装（MIT，2018 后未更新）；可借鉴**把仿真封装成 RL/基准环境的接口形态**（观测/动作/重置），对本项目“确定性回放 + 自动化测试”有结构参考价值。
- **f1tenth_simulator**：1:10 F1TENTH 赛道仿真（无 LICENSE 字段 → 不可复用）；**f1tenth_racetracks**（GPL-3.0）：20+ 真实赛道地图数据；可借鉴**赛道中心线/边界/raceline 的数据格式**，但 GPL 数据不可打包进游戏。
- **已知局限**：尺度（1:10）、物理简化、维护停滞（2022–2023）。

---

## 复用建议（供后续实现参考，非本阶段实施）

1. **公式与数值参考**：Chrono（BSD-3）+ Open-Car-Dynamics（Apache-2.0）足以覆盖 MF、Fiala、双轨模型、LSD、气动的高质量参考，且都允许闭源集成（保留声明/NOTICE）。
2. **主车物理**：优先自研固定步长核心（见 `04` §17–18 与验证清单），只把 Chrono/OCD 当“对照实现”；不建议把游戏车辆直接绑到 Chrono 求解器（集成成本 + 实时性未验证）。
3. **AI 车/多车环境**：PhysX/Chaos 或引擎内置车辆只是“廉价占位”，不能替代 22 车真实物理；若用，须在报告中标注其简化性质（与 [P06] 对多车场景的声明的精神一致）。
4. **遥测协议**：[R41] 的字段表可省去一轮设计推敲；注意 F1 游戏遥测含 ERS/DRS/轮胎配方等赛车专属字段。
5. **需要规避**：所有 GPL 系（VDrift、TORCS、Speed Dreams、F1TENTH 地图、TUM sim_vehicle_dynamics）以及许可证标注 NOASSERTION 的仓库，在法务确认前不要拷贝任何文件。
