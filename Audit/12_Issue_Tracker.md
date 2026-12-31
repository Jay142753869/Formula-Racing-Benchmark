# 开发期问题清单 · 按修复优先级排序

P0 表示在相关批跑前需解决的实验有效性问题，P1 表示影响专项判断或自动化，P2 表示文档与维护偏差。严重度只描述风险。下表各项的“重测”均指若已有受影响结果，应补证或重跑，未假设已执行。复核步骤供开发方及第二阶段使用，本阶段仅做静态推演。

**路径约定**　U、H 分别指 `Unity-URP/Assets/Scripts/` 和 `Unity-HDRP/Assets/Scripts/`，默认文件在 Runtime 下，E 指 `Unreal-Engine/Source/FormulaBenchmark/Private/`。Runner 为各端 BenchmarkRunner.cs，Sub 为 E/FormulaBenchmarkSubsystem.cpp，分析器为 `Tools/Analysis/analyze_benchmarks.py`。行号对应 cutoff。

## 01 · P0 · 旧数据、失败运行和不同来源可以进入正式表

**已确认代码路径。** `Run-Benchmarks.ps1:391–399,417–457,470–508,534–547,564` 用固定 run_N，采集器可跳过，状态只看游戏退出码，CSV 只查存在，账本覆盖，脚本结尾仍可返回 0。H/Runner:314–324,358–361,495–498,882–887 写失败仅记录错误后正常退出。Sub:828–834,1001–1013,1042–1045,1183–1185 未传播写入结果。U/Runner:436–450 有区分写失败的正面示例。

分析器:262–290,393–419,512–523,1073–1100 不要求 run_meta 或账本成功，不要求重复齐全，缺 PresentMon 可回退引擎数据，汇总只保留首轮来源。第 1019 行模板仍统一声称 PresentMon。此处是来源误标路径，未观察到实际错报。

**复核与修复。** 隔离副本先放旧 CSV，再让新采集失败。另测仅内部 CSV、失败元数据、混源、少一轮、多余旧轮。每次分配唯一批次和运行 ID，目录必须新建。逐项校验退出、文件新鲜度、身份、时长、完整性，失败保留原件并退出非零。按批次白名单分析，内部数据仅诊断。重测 YES，无法证明来源的全部受影响单元。

## 02 · P0 · 采样窗口与进程没有对齐

`Run-Benchmarks.ps1:424–458` 先启动游戏，750 ms 后按进程名启动 PresentMon、按 PID 启动 sidecar，各自再延迟预热秒数。U/Runner:127–150,213–231、H/Runner:154–156,220–241、Sub:331–399,807–828 在场景逻辑中启动预热。外部窗口取决于启动耗时，未见共同起止事件。分析器:91–140 只筛正有限值，未分 PID、交换链或实际测量区间。H:184,229,238 记录自预热起的截断模拟时钟，U:412 和 Sub:887 记录采样阶段累计时间。仅减首时间无法保证同场景。

环境 JSON 报 FrameView 版 1.9.12728.0。上游 [PresentMon 1.9.2 CLI](https://github.com/GameTechDev/PresentMon/blob/v1.9.2/README.md) 与[参数实现](https://github.com/GameTechDev/PresentMon/blob/v1.9.2/PresentMon/CommandLine.cpp)列 no_top，调度器传 no_console_stats。厂商构建兼容性待核，不能断言必然失败。[当前上游说明](https://github.com/GameTechDev/PresentMon/blob/main/README-ConsoleApplication.md)区分 PID、计时方式和指标模式。不能仅凭列名认定二进制版本。

**复核与修复。** 比较不同启动延迟、同名进程和多个 swapchain。先核实际 --help、版本与哈希。用单调时钟记录 READY、测量开始和结束，外采覆盖前后保护区，按同源时钟裁剪完整区间，记录真实渲染 PID 和主交换链。校验采样覆盖、边缘帧策略和时钟漂移。禁止停止无关 ETW 会话。重测 YES，不能重建窗口的外采。

## 03 · P0 · 车辆数量相同，运动及可见负载不同

U/RaceGridManager.cs:74–108 把全部对手放在前方，间距 8.2 m。H/同名文件:90–124 按 ceil(0.75 × 对手数) 放在前方，另加扰动。E/FormulaRaceManager.cpp:265–312 按 min(8, 总车数整除 2) 布车。以 5、10、22 车代入，三端前方对手数依次为 4/3/2、9/7/5、21/16/8。这里是起始纵向关系，不是实际可见数。

U/FormulaCarController.cs:287–297 以 18/38 限速率，H/RaceGridManager.cs:141–157 直接按目标速度推进，E/FormulaRaceManager.cpp:356–391 用误差反馈和 14/32 限幅，还会聚拢车群。共同种子不能抵消差别。U/Runner:181–185、H/Runner:184–191、Sub:794–809 在预热时已推进，22 车发车段不能保证进入测量窗。

**复核与修复。** 核对 0、5、30、60 秒全车里程、横移、速度、相机、可见数、LOD 和赛段占比。使用同一份全车时间回放、统一采样起点，拆分发车与巡航。重测 YES，多车组及轨迹未对齐的单车组。

## 04 · P0 · 实验 A 的镜面、光向与呈现模式不同

U/AdaptiveMirrorController.cs:58–75,87–110 为单个半高 HDR 目标。H/同名文件:70–117,189–201 为两个方形 HDR 目标。E/FormulaMirrorCapture.cpp:15–19,46–72,109–126 为单个半高 LDR 目标，E/FormulaRaceManager.cpp:429–437 限制主车。Balanced 每次计划写入 73,728 / 294,912 / 73,728 像素。四倍指目标像素数，不能据此推算 GPU 时间。`generate_formula_car.py:849–850` 镜片使用 MAT_Glass_Visor，U/Editor/ProjectBootstrap.cs:650,963,1523–1558 使用另一镜面材质，E/FormulaCarActor.cpp:162–165,268–272 按 Mirror 名称绑定。两端需证明渲染结果确实出现在镜片上。

U/EnvironmentController.cs:121–142 取负太阳方向，E/../Public/FormulaCoordUtils.h:112–116 给方位加 180°，H/HdrpEnvironmentController.cs:209–218,427 直接把太阳方位当光线朝向，白天水平分量相反。夜间三端也有不同处理。`Run-Benchmarks.ps1:65–79` 对 UE 传全屏，Sub:410–421 打包路径又设 Windowed，而 U/Runner:308、H/Runner:136 走 [Unity 无边框全屏](https://docs.unity3d.com/6000.0/Documentation/ScriptReference/FullScreenMode.FullScreenWindow.html)。请求分辨率不能证明实际内部分辨率相同。

**复核与修复。** A 先关闭全部后视镜，再另设一致的数量、尺寸、格式、裁剪和频率。用同一点竖杆投影与世界方向校验日照，记录主相机、镜子实际更新次数、视口、内部缓冲、交换链尺寸和 PresentMode。重测 YES，受影响的基础对照与画面对比。

## 05 · P1 · 消融开关无法单独解释

|项目|证据与限制|复核和修复|
|---|---|---|
|URP SSR|Docs/01:31 与 [Unity 6000.0 功能表](https://docs.unity3d.com/6000.0/Documentation/Manual/render-pipelines-feature-comparison.html)冲突。U/Editor/ProjectBootstrap.cs:463–471 查找类型，U/UrpQualityAndAblationController.cs:147–165,259–313 在找不到时可记录 false。Configs/ablation_matrix.json:14–15 却假定基线开启|以实际版本、Renderer Feature、帧捕获证明存在，缺失标 N/A，禁止把无效对照解释成零成本|
|URP GI、Clear Coat|同控制器:316–349,371–396 会换完整 Shader、禁用光照贴图和探针。未见生成阶段完成 APV 或烘焙的证据|提交烘焙产物、采样变化和材质参数差分。切换整个 Shader 记组合效应|
|HDRP 探针和 DXR|矩阵:32 记 coupled=false，H/HdrpQualityAndAblationController.cs:81–88,107,243–255 同时控制 Planar 和 Probe。硬件支持与请求值直接构成 ActuallyActive。H/Editor/ProjectBootstrap.cs:281–294,1483–1490 未匹配的序列化字段可静默跳过|拆分或标耦合。按 [HDRP 17 SSR 要求](https://docs.unity3d.com/Packages/com.unity.render-pipelines.high-definition@17.0/manual/Override-Screen-Space-Reflection.html)核 Asset、Frame Settings、Volume 及实际 Pass，DXR 另核分派|
|UE 单关 GI|矩阵:41–42，Sub:524–540,585–589 保留软件路径。[Epic 5.6](https://dev.epicgames.com/documentation/en-us/unreal-engine/lumen-global-illumination-and-reflections-in-unreal-engine?application_version=5.6)明确独立 Lumen 反射要求 HWRT|另建同为 HWRT 的成对基线，验证反射仍工作。否则标组合或不适用|
|UE 阴影和网格|Sub:604–620 同时指定 CSM 参数，运行时 r.Nanite 与项目编译开关不同。Sub:441–448,1084–1092 查不到 CVar 时可返回预设值。setup_ue5_project.py:1009–1017 Nanite 设置失败只警告|保存查找状态、覆盖来源、资产启用表、可视化及实际阴影通道。区分[逐网格 Nanite](https://dev.epicgames.com/documentation/en-us/unreal-engine/nanite-virtualized-geometry-in-unreal-engine?application_version=5.6)与[阴影和灯光兼容性](https://dev.epicgames.com/documentation/en-us/unreal-engine/virtual-shadow-maps-in-unreal-engine?application_version=5.6)。不能从两开关同时关闭推证项目级强制依赖|

重测 YES，仅有效基线和受影响变体。先验证开关有效，若需重建、重新烘焙或重编 Shader，应分包并统一缓存条件。

## 06 · P1 · 共享源文件没有保证相同场景

`Tools/AssetGenerator/generate_circuit.py:667–669` 导出 Tracks/track_distant_terrain。U/Editor/ProjectBootstrap.cs:1147–1150 已匹配，H 同文件:936 指向 Tracks/terrain_distant，UE 导入脚本:1334–1344 寻找 distant_terrain，赛道 JSON 无对应覆盖字段。另有 U/TrackSpline.cs:87–97、H/RaceGridManager.cs:230–239、E/FormulaTrackManager.cpp:50–72、UE 导入脚本:1194–1221 等替代赛道、简模或跳过网格路径。可用于调试，正式测试需拒绝降级。

`mesh_io.py:1019–1028,1048–1059,1161–1164` 中 OBJ 仅有 RGB，GLB 有 VEC4，伴随 JSON 保存 RGBA。S0 的 A 覆盖 0–1。U 在 review 后新增补录，cutoff 的 U/Editor/ProjectBootstrap.cs:1127,1338–1366 同顶点数直接按序复制，未命中按模回填，但 UrpAssetPostprocessor.cs:38–39 开启[顶点重排](https://docs.unity3d.com/6000.0/Documentation/ScriptReference/ModelImporter-optimizeMeshVertices.html)。同数不保证同序。H/Editor/ProjectBootstrap.cs:220–245,469–472,576–605,928,1150–1153 复制文件、优先绑定 LayeredLit，未见把 JSON 还原到网格的逻辑。自定义 Shader:197–219 读 A，创建该材质不能证明路面在用它。

**复核与修复。** 用统一清单定位，导入后校验网格数、空间标记、材质槽、顶点位置与 UV 对应的 RGBA、LOD、回退和加载来源。禁用无依据取模，记录冲突数。重测 YES，资产差异涉及的湿地、画质及性能组。

## 07 · P1 · 图表和截图关联错误

`Run-Benchmarks.ps1:385–389` 已传 Results/Screenshots/引擎。U/Runner:636–639、H/Runner:508、Sub:978 再追加截图子目录，而 `Tools/Capture/compose_comparisons.py:74–86` 仅查第一层。第 92–120、241–251 行按引擎和天气取首个成绩，可能把晴天单车附给 22 车，甚至缺图仍有性能标签。分析器:737–755 按档位混合车数、分辨率、天气和合成负载，部分缺项用 0 绘图。

**复核与修复。** 用同天气不同车数的两组文件测试关联。统一清单和完整设置键，缺项留空，视觉批次默认不贴性能。按相同负载分面绘图。重测 NO，能关联原图时重出报告，否则补拍。

## 08 · P1 · 合成负载与统计解释

U/CpuSimulationLoad.cs:16,99–173 为 4 子步及车对计算，H/同名文件:14,53–94 为 8 子步及前瞻计算，Sub:840–880 为 8 子步及不同尾流公式。逐渲染帧运行，不能作为相同物理负载。调度器:217,269–271,382–384 按引擎成块、消融默认一次。分析器:395–415 单次样本 SD 输出 0。复核时以相同输入对比计算次数及状态校验值，按固定仿真频率运行，串行轮换顺序，单次 SD 留空。重测 YES，余量及需稳定性依据的单次组合。

## 09 · P2 · 横向视场角参考值与公式不符

`Configs/cameras.json` 五相机两种宽高比的参考值均与公式有偏差。Docs/02:17 T-Cam 48° 在 16:10 应为 70.92955°，文档为 70.66°。E/FormulaCameraRig.cpp:281–303 使用实时比例和正确公式，不能据此认定运行时 FOV 错。用 [fov 结果](Evidence/cutoff/contracts.json)重生成参考值，并检查实机投影矩阵。重测 NO，若运行时使用错误参考值则补测。
