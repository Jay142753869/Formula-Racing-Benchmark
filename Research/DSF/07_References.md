# 07 · 参考资料索引与可信度标注

> 采集日期：2026-12-30（GMT+8）。本文件是所有文档 `[R##]` / `[P##]` 引用的唯一真值表。
> 秩级：**A** = 本次会话直接抓取的官方文档/官方仓库元数据/本机命令输出；**B** = 官方人员论坛回复、官方博客/镜像（经搜索或镜像读取，未逐段对照官方原文）；**C** = 本次未打开正文的常见引用（URL 可能可达，但内容或编号未核验，使用前请点开确认）。
> URL 存活检查（2026-12-30）：本文件 33 个 URL 均做了 HTTP 检查，除 `sourceforge.net/projects/torcs`（403 反爬）与 GitHub 单页（429 限流，README 已于会话内通过 raw 读取）外，其余可达；R02 的 curl 结果为连接超时，但会话内 WebFetch 成功取得该页正文。

## 一、Unity 6（项目锁定 6000.0.32f1 / URP 17.0.3）

| ID | 资料 | 版本锚点 | 秩级 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| R01 | [Render pipeline feature comparison](https://docs.unity3d.com/6000.0/Documentation/Manual/render-pipelines-feature-comparison.html) | 6000.0 | A | 官方 URP/HDRP/Built-in 功能对照表。**URP: SSR=No、SSGI=No、Volumetric Clouds=No、局部体积雾=No、DLSS=No；STP=TAA=ClearCoat=APV=Yes；GPU Resident Drawer=Yes（默认关闭，仅 Forward+）；TAA 为 16-bit、不支持透明物 Motion Vector 覆盖、与 MSAA/动态分辨率/Camera Stacking 不兼容** |
| R02 | [Enable the GPU Resident Drawer in URP](https://docs.unity3d.com/6000.0/Documentation/Manual/urp/gpu-resident-drawer.html) | 6000.0 | A | 仅 Forward+ + 支持 Compute 的 API（OpenGL ES 除外）+ MeshRenderer 对象；需 graphics 设置 Shader Stripping → BatchRendererGroup Variants = **Keep All**；构建时间变长；最适合同一网格大量实例 |
| R03 | [Use the screen space reflection (SSR) override](https://docs.unity3d.com/Packages/com.unity.render-pipelines.high-definition@17.0/manual/Override-Screen-Space-Reflection.html) | HDRP 17.0 | A | SSR 需 HDRP Asset(Lighting>Reflections) + Frame Settings + Volume 三层同时启用；SSR 读取**上一帧**模糊 mip 的颜色缓冲；Transparent 默认不参与；Ray Tracing 模式不支持 Decal |
| R04 | [Unity 6.1 What's New](https://docs.unity3d.com/6000.1/Documentation/Manual/WhatsNewUnity61.html) | 6000.1 | B | 6.1 新增 URP **Deferred+**、实验性 `GraphicsStateCollection` PSO 追踪预热、DX12 默认图形 API。正文经中文镜像 `docs.unity3d.org.cn/Manual/WhatsNewUnity61.html` 读取，官方 URL 已确认可达（HTTP 200）但未逐段对照 |
| R05 | [Unity 6.1 is now available（官方博客）](https://unity.com/blog/unity-6-1-is-now-available) | 6000.1 | B | 更新版（非 LTS）支持策略、Deferred+ 与 GPU Resident Drawer 组合、VRS |
| R06 | [The Unity 2025 Roadmap（官方博客）](https://unity.com/en/blog/unity-engine-2025-roadmap) | 2025 路线 | B | 6.0 LTS 两年支持、6.1 发布节奏 |

## 二、Unreal Engine 5（项目文档写 5.5–5.7；本机 EngineAssociation 为空）

| ID | 资料 | 版本锚点 | 秩级 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| R10 | [Lumen Global Illumination and Reflections](https://dev.epicgames.com/documentation/en-us/unreal-engine/lumen-global-illumination-and-reflections-in-unreal-engine?application_version=5.6) | 5.6 | A | GI 与 Reflections 可独立设置；**Standalone Lumen Reflections（关掉 Lumen GI 只用 Lumen 反射）要求 Lumen Hardware Ray Tracing**，并自动启用 hit lighting；Lumen 启用后烘焙 lightmap 被隐藏 |
| R11 | [Lumen Technical Details](https://dev.epicgames.com/documentation/en-us/unreal-engine/lumen-technical-details-in-unreal-engine?application_version=5.6) | 5.6 | A | 先 Screen Trace 再回退；SRT 需 DX12+SM6（GTX-1070+）；HRT 需 RTX-2000/RX-6000+；**SRT 下 Lumen Scene 默认 200 m（可调至 800 m）**，Far Field 1 km 需 HLOD1；**快速移动相机会导致 Lumen Scene 更新滞后、间接光 pop-in**；Surface Cache 中 ISM/Foliage 需 Nanite 才被支持；Lumen 不兼容 Forward Shading 与烘焙静态光 |
| R12 | [Nanite Virtualized Geometry](https://dev.epicgames.com/documentation/en-us/unreal-engine/nanite-virtualized-geometry-in-unreal-engine?application_version=5.6) | 5.6 | A | 仅 Opaque/Masked；不支持 MSAA/Forward/VR/光照通道/传统 LOD 面板的逐物体距离剔除；DX12 SM6.6 atomics；运行时 `r.Nanite 0`；卡式 Foliage+Masked 可能**比非 Nanite 更慢**；聚合几何/近层叠表面导致 overdraw；顶点:三角比 >2:1 落入慢路径；PS5 演示 1400p 下 cull+raster ≈2.5 ms、材质 ≈2 ms |
| R13 | [Virtual Shadow Maps](https://dev.epicgames.com/documentation/en-us/unreal-engine/virtual-shadow-maps-in-unreal-engine?application_version=5.6) | 5.6 | A | 128×128 page；开销分 Shadow Depths 与 Shadow Projection；**非 Nanite 几何送入 VSM 贵得多**；骨骼/WPO/PDO 对象**每帧使缓存页失效**；大量本地小光源仍不理想；文档正文**未出现** `r.Nanite.ProjectEnabled` |
| R14 | [Epic 论坛：In 5.6 VSM not working unless Nanite is enabled?](https://forums.unrealengine.com/t/in-5-6-vsm-not-working-unless-nanite-is-enabled/2652638) | 5.6 | B | Epic 员工回复：项目级关闭 Nanite 后 VSM 失效源自 CL#41759390（**非有意**），官方不打算重新正式支持“无 Nanite 的 VSM”，只能改引擎源码 `RenderUtils.cpp` 回退；另有同现象帖 `/t/2663232` |
| R15 | [Volumetric Cloud Component（5.6 文档）](https://dev.epicgames.com/documentation/en-us/unreal-engine/volumetric-cloud-component-in-unreal-engine?application_version=5.6) | 5.6 | C | URL 已确认可达（HTTP 200），正文本次未打开 |
| R16 | [Temporal Super Resolution（5.6 文档）](https://dev.epicgames.com/documentation/en-us/unreal-engine/temporal-super-resolution-in-unreal-engine?application_version=5.6) | 5.6 | C | URL 已确认可达（HTTP 200），正文本次未打开 |

## 三、性能测量工具

| ID | 资料 | 版本锚点 | 秩级 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| R20 | [PresentMon README-ConsoleApplication（main）](https://github.com/GameTechDev/PresentMon/blob/main/README-ConsoleApplication.md) | main（2.3.x） | A | 全部 CLI 选项名与 CSV 列定义；`--v1_metrics` / `--v2_metrics`；`CPUStartTime` 默认是“距录制开始的相对时间” |
| R21 | [PresentMon v1.9.2 README](https://github.com/GameTechDev/PresentMon/blob/v1.9.2/README.md) | 1.9.2 | C | 1.x 列定义与 CS 列（`MsBetweenPresents` 等），本次未直接打开 |
| R22 | 本机 `C:\Program Files\NVIDIA Corporation\FrameViewSDK\bin\PresentMon_x64.exe --help` | 随 FrameView SDK 1.9.12728 | A | 实测输出：具备 `--process_name --process_id --output_file --delay --timed --terminate_after_timed --terminate_on_proc_exit --stop_existing_session --no_console_stats --restart_as_admin --session_name --no_track_gpu --no_track_display --exclude_dropped --v1_metrics`；**帮助里没有 `--v2_metrics`** |

## 四、开源项目（元数据均为 2026-12-30 通过 GitHub REST API `/repos/{owner}/{repo}` 实测；star 数为当日值）

| ID | 仓库 / 页面 | 许可证（API 字段） | 最近 push | Stars | 主语言 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| R30 | [projectchrono/chrono](https://github.com/projectchrono/chrono) | BSD-3-Clause | 2026-12-29 | 3259 | C++ |
| R31 | [TUMFTM/Open-Car-Dynamics](https://github.com/TUMFTM/Open-Car-Dynamics) | Apache-2.0 | 2026-11-13 | 166 | C++ |
| R32 | [TUMFTM/sim_vehicle_dynamics](https://github.com/TUMFTM/sim_vehicle_dynamics) | LGPL-3.0 | 2022-06-22 | 154 | MATLAB |
| R33 | [carla-simulator/carla](https://github.com/carla-simulator/carla) | MIT | 2026-12-28 | 14922 | C++ |
| R34 | [microsoft/AirSim](https://github.com/microsoft/AirSim) | NOASSERTION（需人工核 LICENSE） | 2026-09-15 | 18726 | C++ |
| R35 | [VDrift/vdrift](https://github.com/VDrift/vdrift) | GPL-3.0 | 2026-12-27 | 427 | C++ |
| R36 | [NVIDIA-Omniverse/PhysX](https://github.com/NVIDIA-Omniverse/PhysX) | BSD-3-Clause | 2026-12-29 | 4913 | C++ |
| R37 | [bulletphysics/bullet3](https://github.com/bulletphysics/bullet3) | NOASSERTION（zlib，需核对） | 2026-10-09 | 15037 | C++ |
| R38 | [supertuxkart/stk-code](https://github.com/supertuxkart/stk-code) | NOASSERTION（需人工核 LICENSE） | 2026-12-20 | 5562 | C++ |
| R39 | [FritzsHero/RoadArchitect](https://github.com/FritzsHero/RoadArchitect) | MIT | 2026-10-08 | 371 | C# |
| R40 | [SergeyMakeev/ArcadeCarPhysics](https://github.com/SergeyMakeev/ArcadeCarPhysics) | MIT | 2020-03-10 | 463 | C# |
| R41 | [racehub-io/f1-telemetry-client](https://github.com/racehub-io/f1-telemetry-client) | MIT | 2026-12-08 | 174 | TypeScript |
| R42 | [f1tenth/f1tenth_simulator](https://github.com/f1tenth/f1tenth_simulator) | 无（API license=null） | 2022-01-05 | 102 | C++ |
| R43 | [f1tenth/f1tenth_racetracks](https://github.com/f1tenth/f1tenth_racetracks) | GPL-3.0 | 2023-07-09 | 96 | Python |
| R44 | [TORCS @ SourceForge](https://sourceforge.net/projects/torcs/) | GPL-2.0（项目页声明） | 未核 | — | C++ |
| R45 | [Speed Dreams 官网](https://www.speed-dreams.net/) | GPL-2.0+（项目自述） | 未核 | — | C++ |
| R46 | [ugo-nama-kun/gym_torcs](https://github.com/ugo-nama-kun/gym_torcs) | MIT | 2018-03-21 | 427 | C++ |
| R47 | [MicroGSD/RoadArchitect](https://github.com/MicroGSD/RoadArchitect) | MIT | 2020-08-25 | 989 | C# |

> 许可证合规提示：GPL/AGPL/LGPL 代码（R35、R43、R44、R45、R32）**不可**被链接或复制进闭源商业游戏；R34/R37/R38 的 GitHub 自动识别为 NOASSERTION，复用前必须人工阅读仓库 `LICENSE`。本调研只借鉴思路、公式与接口设计，不复制代码。

## 五、车辆动力学教材与论文

| ID | 资料 | 秩级 | 说明 |
| :--- | :--- | :--- | :--- |
| R50 | H. B. Pacejka & E. Bakker, *Tyre Modelling for Use in Vehicle Dynamics Studies*, SAE Technical Paper **870421** (1987) | C | 魔术公式原始文献；SAE 论文编号为公开文献普遍引用，本次未在 SAE 站点付费核验 |
| R51 | H. B. Pacejka, *Tire and Vehicle Dynamics*, 3rd ed., Butterworth-Heinemann, 2012（ISBN 978-0-08-097016-5） | C | MF 5.x/6.1、联合滑移、松弛长度、热模型的权威教材；ISBN 未核验 |
| R52 | W. F. Milliken & D. L. Milliken, *Race Car Vehicle Dynamics*, SAE, 1995（ISBN 978-1-56091-526-3） | C | 赛车载荷转移、轮胎载荷敏感性、气动、摩擦椭圆的标准参考 |
| R53 | T. D. Gillespie, *Fundamentals of Vehicle Dynamics*, SAE, 1992（ISBN 978-1-56091-199-9） | C | 悬架/转向/制动/轮胎基础教材 |
| R54 | E. Fiala (1954) 刷子模型；H. Dugoff, P. Fancher & L. Segel, *An Analysis of Tire Traction Properties and Their Influence on Vehicle Dynamic Performance*, SAE 700377 (1970) | C | 经典理论刷子模型；编号未核验，常被 Pacejka 教材与 Chrono 文档引用 |
| R55 | Project Chrono API 文档（`api.projectchrono.org`，`chrono_vehicle` tire 模块） | C | `ChPac89Tire`/`ChPac02Tire`/`ChFialaTire`/`ChTMeasyTire`/`ChReissnerTire` 接口与理论说明；本次只核了源码目录，文档页未开 |

## 六、项目内证据（只读引用，路径相对 `Formula-Racing-Benchmark/`）

| ID | 证据 | 要点 |
| :--- | :--- | :--- |
| P01 | `Docs/01_Technical_Research.md`（§2.1 表） | 写“URP 原生支持 SSR/STP、无内置体积云/雾”，其中 **SSR 与 R01 矛盾** |
| P02 | `Unity-URP/Packages/manifest.json`、`ProjectSettings/ProjectVersion.txt` | URP `17.0.3`，Editor `6000.0.32f1` |
| P03 | `Unity-URP/Assets/Scripts/Editor/ProjectBootstrap.cs:463-471` | 用反射找 `ScreenSpaceReflection` RendererFeature，找不到只打日志；注释自称“6.1+/17.1+”才有 |
| P04 | `Configs/quality_tiers.json`（balanced/quality/ultra） | URP 各档仍设置 `"ssr": true`，与 17.0 事实不符 |
| P05 | `Tools/Analysis/analyze_benchmarks.py:91-140, 217-235, 395-415` | PresentMon v1 按 `MsBetweenPresents`、不按 PID/SwapChain/PresentMode 过滤；1% Low = 1000/P99 帧时间；0.1% Low = 1000/P99.9 |
| P06 | `Configs/benchmark_matrix.json` | 60 s 采样、3 次重复、1920×1200 主分辨率、`stutter_threshold_ms=33.33` |
| P07 | `Audit/12_Issue_Tracker.md`、`Audit/06_Benchmark_Fairness.md` | 独立审计已登记的 P0/P1 问题（窗口对齐、车群位置、镜面/光向、消融开关、构建来源等） |
| P08 | 本机 `ProjectVersion.txt`（HDRP 同 6000.0.32f1）；`Unreal-Engine/*.uproject` `EngineAssociation=""` | UE 实际版本尚未绑定，任何“UE 5.x”结论都需在安装后确认小版本 |
