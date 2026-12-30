# Phase 1：官方技术资料深度调研报告

> 调研遵循 `source-driven-development` 原则，所有版本特性、API 与兼容性约束均核对 Unity 6、Unreal Engine 5.5–5.7、Intel PresentMon 及 EA SPORTS F1 25 (EGO Engine) 官方技术资料。

---

## 1. 商业参考基准：EA SPORTS F1 25 (EGO Engine) 的核心视觉特征

基于 Codemasters / EA 公开的 F1 25 EGO Engine 技术剖析，商业级方程式赛车画面在“写实感”上最关键的 5 个视觉锚点并非单一的特效堆砌，而是：

1. **高精度微起伏沥青与湿滑粗糙度过渡**：干地沥青包含粗骨料微法线、高速行车线（Racing Line）深色橡胶沉积与刹车区胎痕；雨后湿地并非整条路变成镜面，而是由微地形低洼决定局部积水（Puddle），水膜填平微观孔隙后使粗糙度骤降并反射赛车与赛道灯。
2. **多层车漆（Clear Coat）与材质对比度**：现代方程式赛车同时存在高光清漆、哑光涂装、编织裸露碳纤维（翼片/底板/Halo/悬挂）与半哑光橡胶胎面，高光反射在高速移动下的连贯性直接决定“商业质感”。
3. **T-Cam 高速画面稳定性**：320 km/h 高速直线行驶时，极易暴露路面标线/远处沥青摩尔纹、铁丝网 Alpha 闪烁、TAA/TSR 尾迹重影、轮胎旋转运动矢量异常及穿越广告桥/树荫时的曝光剧烈跳变（Auto-Exposure Pumping）。
4. **物理天空大气散射与多场景曝光一致性**：正午硬朗阴影、黄昏低角度逆光长阴影与金色大气散射、阴湿低对比环境光、夜间大量人工泛光灯的多光源高光可读性。
5. **路径追踪 / 光追的真实代价**：即便在 EGO 这样深度特化的引擎中，夜间湿地开启全光追也高度依赖 DLSS/FSR/XeSS 重建；因此面向 RTX 4070 Laptop 8GB 的独立开发，必须在 **100% 原生栅格/轻量混合方案** 中把钱花在刀刃上。

---

## 2. Unity 6 LTS（6000.x）渲染管线核查

Unity 6 采用 `6000.x` 版本编号体系（含 `6000.0 LTS`、`6000.3 LTS` 及后续 `6000.7 LTS` 等长期支持分支，开发时以实际安装版本为准并在日志中精确记录）。

### 2.1 Unity 6 URP（Universal Render Pipeline）核心能力与边界

| 技术项 | Unity 6 URP 实际支持情况（官方文档核实） | 赛车游戏验证价值 |
| :--- | :--- | :--- |
| **Render Graph API** | 全面集成，自动合并 Pass 并复用瞬态纹理内存，显著降低峰值 VRAM | 对 8GB 显存极其友好 |
| **Forward+ 渲染路径** | 原生支持，打破传统 Forward 单物体 8 光源限制 | **夜间赛道多盏泛光灯必选** |
| **GPU Resident Drawer + GPU Occlusion Culling** | Unity 6 旗舰特性（依赖 Forward+ 与 BatchRendererGroup），将大批量网格剔除与合批下沉至 GPU，可降低高达 50% CPU Draw/SetPass 开销 | 22 车 + 数百棵树/护栏/看台的核心利器 |
| **Clear Coat** | 通过 `Complex Lit` Shader 或自定义 HLSL/Shader Graph 支持（文档提示增加片元开销，仅应用于赛车车漆） | 赛车近景质感关键 |
| **Screen Space Reflections (SSR)** | [Unity 6000.0 功能表](https://docs.unity3d.com/6000.0/Documentation/Manual/render-pipelines-feature-comparison.html)列明 URP 不支持原生 SSR | 本工程关闭，待有自定义实现及帧捕获后单独评估 |
| **Screen Space GI (SSGI)** | **无原生支持**（需依赖 Baked GI + APV 或第三方方案） | 需验证 Baked GI + APV 是否足够替代 |
| **Adaptive Probe Volumes (APV)** | 原生支持按几何密度自动布点、逐像素采样、支持分块流式加载与 Sky Occlusion | 替代旧版 Light Probe Group，解决赛车大车身光照接缝 |
| **Volumetric Clouds / Fog** | **无内置体积云/物理体积雾**（需 HDRI/自定义天空与轻量高度雾） | 轻量化优势，但大气立体感弱于 HDRP/UE5 |
| **STP (Spatial-Temporal Post-Processing)** | Unity 6 核心内置软升频与高阶时域抗锯齿（Shader Model 5.0 Compute，Render Scale 1.0 时作为高质 TAA 运行） | 重点对比高速行驶下防闪烁与防重影表现 |
| **NVIDIA DLSS** | **URP 无原生官方集成**（仅 HDRP 原生集成） | 需记录在扩展选型考量中 |
| **Decal / SSAO / CSM / SRP Batcher** | 全部原生支持 | 路面胎痕/积水、接触遮蔽与主光阴影 |

### 2.2 Unity 6 HDRP（High Definition Render Pipeline）核心能力与边界

| 技术项 | Unity 6 HDRP 实际支持情况（官方文档核实） | 赛车游戏验证价值 |
| :--- | :--- | :--- |
| **Physically Based Sky + Volumetric Clouds + Volumetric Fog** | 全套原生生产级物理大气、多散射体积云（可投射云影）与体积雾 | 黄昏日落与阴天层次感上限极高 |
| **Lit / StackLit Clear Coat** | 管线一等公民，支持多层 BRDF 与微表面涂层 | 车漆写实质感优势明显 |
| **SSR + Planar Reflections + Reflection Probes** | 全套原生支持；Planar Reflection 专克大面积湿地赛道镜面倒影 | **阴天湿地赛道关键杀手锏** |
| **SSGI / RTGI（可选 DXR）** | 原生内置 SSGI，RTX 4070 上可扩展至硬件光追 RTGI/RTR | 消融实验重点：测试关闭 SSGI/体积云后的画质保留度与性能释放 |
| **Contact Shadows & Area Lights** | 原生支持屏幕空间接触阴影（解决轮胎接地漂浮感！）与维修区面光源 | 轮胎接地阴影真实度远胜普通 CSM |
| **Physical Camera & Exposure** | 原生基于真实 EV100 / ISO / 快门 / 光圈物理曝光体系 | 便于多天气统一物理曝光基线 |
| **STP & NVIDIA DLSS** | 同时原生支持 STP 与 NVIDIA DLSS（DX11/DX12/Vulkan） | RTX 4070 未来高帧率 2560×1600 储备方案 |

---

## 3. Unreal Engine 5（5.5 / 5.6 / 5.7+）渲染管线核查与关键兼容性陷阱

### 3.1 核心渲染特性与官方兼容性约束

1. **Nanite 与 Virtual Shadow Maps**
   - 按[UE 5.6 阴影文档](https://dev.epicgames.com/documentation/en-us/unreal-engine/virtual-shadow-maps-in-unreal-engine?application_version=5.6)分别检查 Nanite 几何、回退网格和非 Nanite 几何的实际阴影路径。运行时开关不能证明项目级着色器依赖。
   - 同时关闭 Nanite 和 VSM 按组合实验记录。仅关闭 VSM 时也要核验网格、CSM 和阴影质量变化。
   - [UE 5.6 独立 Lumen 反射](https://dev.epicgames.com/documentation/en-us/unreal-engine/lumen-global-illumination-and-reflections-in-unreal-engine?application_version=5.6)要求硬件光追。当前 SWRT 基线下跳过仅关 GI 的对照。
2. **Lumen GI 与 Lumen Reflections**：
   - 支持 Software Ray Tracing（基于 Mesh Distance Fields + Surface Cache）与 Hardware Ray Tracing（DXR，RTX 4070 支持）。
   - 关闭路径：`r.DynamicGlobalIlluminationMethod=0` 关闭 Lumen GI，`r.ReflectionMethod=2` 回退至传统 SSR + Reflection Captures（`0` 为全关）。
   - **传统烘焙回退注意事项**：UE5 默认新建开放世界模板会开启 World Partition 并勾选 `Force No Precomputed Lighting`，导致无法使用 CPU Lightmass 烘焙。若测试传统烘焙回退，必须使用标准非 World Partition 关卡并取消勾选 `Force No Precomputed Lighting`。
3. **Sky Atmosphere + Volumetric Cloud + Exponential Height Fog**：
   - UE5 的物理大气散射开箱即用质量极高，且与 Lumen 深度联动；关闭体积云 (`r.VolumetricCloud=0`) 后仅保留 Sky Atmosphere 仍能提供出色晴空与黄昏色彩渐变。
4. **TSR（Temporal Super Resolution）**：
   - 默认高质量时域抗锯齿与重建，但在高速赛车场景中需重点检查前翼边缘、旋转轮毂与地面标线的 **Ghosting（拖影）**。
5. **HISM（Hierarchical Instanced Static Mesh）与 HLOD**：
   - 针对赛道两旁树木、护栏、灯杆与看台，HISM 支持按 Cluster 剔除与每实例 LOD，是 UE5 非 Nanite 轻量化的主力。

---

## 4. 自动化开发与 CLI 能力对比（AI Agent 视角预研）

| 能力维度 | Unity 6 (C#) | Unreal Engine 5 (C++ + Python) |
| :--- | :--- | :--- |
| **命令行静默执行** | `Unity.exe -batchmode -quit -projectPath ... -executeMethod ... -logFile ...` | `UnrealEditor-Cmd.exe <uproject> -run=pythonscript -script=... -unattended -nosplash` |
| **资产导入与材质创建** | `AssetDatabase` + `AssetPostprocessor` + C# 实例化 `Material` / `Shader`（纯文本 `.mat`/`.unity` YAML） | `InterchangeManager` / `AssetImportTask` + `MaterialEditingLibrary`（输出二进制 `.uasset` / `.umap`） |
| **无人值守打包** | `BuildPipeline.BuildPlayer(...)`（无需额外 C++ 编译器即可走 Mono，IL2CPP 需 MSVC） | `RunUAT.bat BuildCookRun -build -cook -stage -package -archive`（强依赖 MSVC 2022 + Windows SDK） |
| **Git 友好度** | 场景/预制体/材质/设置默认 Force Text YAML，可 Diff、低冲突 | `.uasset`/`.umap` 为二进制格式，不可文本 Diff；C++/Config/Python 为文本 |
| **底层帧时间采集** | 统一外部 `PresentMon_x64.exe` + 引擎内 `Unity.Profiling.ProfilerRecorder` | 统一外部 `PresentMon_x64.exe` + 引擎内 `GGPUFrameTime` / `GRenderThreadTime` / `GNumDrawCallsRHI` |

---

## 5. 官方参考来源

- Unity 6 Manual — Render Graph, GPU Resident Drawer, Adaptive Probe Volumes, STP & HDRP Volumetric Clouds (`docs.unity3d.com`)
- Unity CLI Arguments & Batchmode Automation (`docs.unity3d.com/Manual/EditorCommandLineArguments.html`)
- Unreal Engine 5.5–5.7 Documentation — Nanite, Lumen, Virtual Shadow Maps, Interchange Python Scripting, AutomationTool `RunUAT` (`dev.epicgames.com/documentation/en-us/unreal-engine/`)
- Intel PresentMon Console Application CLI Specification (`github.com/GameTechDev/PresentMon`)
- EA SPORTS F1 25 / EGO Engine Path Tracing & LIDAR Tarmac Technical Disclosures (`ea.com`, GDC Vault)
