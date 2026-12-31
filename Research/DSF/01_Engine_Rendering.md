# 01 · 引擎渲染技术知识库（Direction 1）

> 版本锚点：Unity **6000.0.32f1** + URP/HDRP **17.0.3**（项目实测，[P02]）；UE **5.6** 官方文档（项目 .uproject 的 `EngineAssociation` 为空，[P08]，实际安装版本需另行确认）。
> 证据等级 A/B/C 定义见 `07_References.md`。每条统一按 11 个字段整理，字段为空处写 `—`，不凑字数。
> **先看一张表**：三管线能力对照（仅列与赛车写实相关的项；`Yes/No` 逐字取自 [R01]，带 `*` 为本会话未在编辑器复核）。

| 能力 | URP 17.0（6000.0） | HDRP 17.0 | UE 5.6 |
| :--- | :--- | :--- | :--- |
| Screen Space Reflections | **No**（R01 原文） | Yes（三层开关，[R03]） | Yes（传统 SSR / Lumen screen traces） |
| Screen Space GI | **No** | Yes（另有 RTGI） | Lumen 取代 SSGI |
| Reflection Probes | Yes | Yes | Reflection Capture（Sphere/Box/Plane） |
| Adaptive Probe Volumes | Yes（无 probe 归一化、无 touchup） | Yes（全功能） | —（改用 Lumen / Lightmass 探针） |
| 烘焙 GI | Yes | Yes | Yes（Lumen 开启时 lightmap 被隐藏，[R10]） |
| 体积云 / 体积雾 | **No / No** | Yes / Yes | Volumetric Cloud / Exponential Height Fog + Volumetric Fog |
| Clear Coat、PBR | Yes | Yes | Yes（Clear Coat 类着色模型） |
| STP / TAA / TSR | STP、TAA（16-bit*） | STP、TAA、DLSS | TSR、TAA |
| GPU Resident Drawer | Yes（默认关闭，仅 Forward+，[R02]） | Yes（默认开启） | —（Nanite / HISM） |

**对基准的直接含义**：`Configs/quality_tiers.json` 中 URP 各档的 `"ssr": true` 在 6000.0.32f1 上没有可开启的官方特性（[P04]），URP 的“SSR 消融”只会得到“无效开关”的空对照；若要保留该变量，必须先升级 Editor 到确实带 URP SSR 的版本，或把该变量改名为“Probe/车漆反射”。

---

## 1. Unity URP（Universal Render Pipeline）

- **解决的问题**：为跨平台/中端硬件提供低开销前向渲染；在本项目里是“轻量、120 FPS 优先”的基线。
- **基本原理**：SRP 可编程管线；**Forward+** 用 compute 做按簇（cluster）光源剔除，解除旧 Forward 的每物体 8 灯限制；**Render Graph** 自动合并 Pass、复用瞬态纹理降峰值显存；SRP Batcher 降 SetPass；**GPU Resident Drawer** 基于 BatchRendererGroup 把实例绘制与 GPU 遮挡剔除下沉到 GPU（[R01][R02]）。
- **适用引擎与版本**：6000.0.32f1 / URP 17.0.3（[P02]）。
- **实现前提**：Forward+ 路径；GPU Resident Drawer 必须是 Forward+、图形 API 支持 compute（OpenGL ES 除外）、对象带 MeshRenderer，并在 Graphics 设置把 Shader Stripping → **BatchRendererGroup Variants 设为 Keep All**，否则打包后相关变体被剥离（[R02]）。
- **主要性能开销**：前向光照的逐像素灯数 × 像素；Forward+ 簇构建的固定 compute 开销；多 Pass（后视镜、阴影级联）直接倍增几何/绘制；无原生 SSR/SSGI/体积特效，写实成本被转嫁到 APV/烘焙与高光探针。
- **适用赛车游戏场景**：日间/黄昏干地赛道、单主车特写、把预算花在车漆 Clear Coat 与 STP/TAA；夜间多灯依赖 Forward+。
- **常见错误**：① 以为 6000.0 URP 内置 SSR（文档 [P01]、配置 [P04] 与事实 [R01] 冲突，代码 [P03] 反射找不到类型时只打一条日志）；② 开 GPU RD 却没设 Keep All；③ 期望在 URP 上做体积云/体积雾；④ 把 TAA 当万能——[R01] 原文：TAA “Not compatible with Dynamic Resolution, MSAA nor Camera Stacking. 16-bits”，且不支持透明物体自定义运动矢量。
- **轻量化替代方案**：SSR→烘焙 Reflection Probe + 高光车漆近似；SSGI→APV 或 Baked GI + AO；体积云/雾→HDRI 天空 + 距离雾/高度雾；实时阴影→低级联 CSM + 接触 AO。
- **验证方法**：Frame Debugger / Render Graph Viewer 看 Pass 列表是否真出现目标特性；URP Asset 与 Renderer Data 的序列化字段实读；单开关前后截图像素差 + Profiler 的 GPU Frame Time；最终以 PresentMon 外采为准。
- **原始资料**：[R01][R02][R04][R05][P02][P03][P04] ｜ **证据可信程度**：A（功能表、GPU RD 文档、包版本实测）；“URP SSR 自 6.1/17.1 起才有”仅见于项目代码注释，官方 6.1 新功能页未见此条 → **UNVERIFIED**。

## 2. Unity HDRP（High Definition Render Pipeline）

- **解决的问题**：面向 PC/主机级写实画面的延迟渲染管线，本项目“画质上限”侧。
- **基本原理**：Lit（GBuffer 延迟）+ Frame Settings + Volume 框架；内置 SSR/SSGI/Ray-traced GI/Reflections、Planar Reflection、Reflection Probe、Physically Based Sky、Volumetric Cloud/Fog、Contact Shadows、Area Light、物理相机（EV100）。
- **适用引擎与版本**：6000.0.32f1 / HDRP 17.0.3（[P02]）；SSR 文档为 HDRP 17.0（[R03]）。
- **实现前提**：特性需 **HDRP Asset → Frame Settings（或相机级覆盖）→ Volume Override** 三层同时打开（[R03]）；SSR 的 Ray Tracing / Mixed 模式要 DX12 + DXR 硬件；SSR Mixed 要求 Lit 为 Deferred（[R03]）；Planar/RT 需要额外资源。
- **主要性能开销**：G-Buffer 带宽（高分辨率 + 8GB 显存最敏感）；SSR 全屏步进 + 模糊链；SSGI/ray tracing 的降噪与加速结构更新；Planar 每面重渲一次场景；体积云/雾的全屏 ray-march；实时 Reflection Probe 等于再渲 6 面。
- **适用赛车游戏场景**：阴湿湿地（Planar + SSR + Clear Coat）、黄昏（PBS + 体积云）、夜间（大量灯 + Contact Shadows 解决轮胎接地漂浮感）、主车特写材质。
- **常见错误**：① 只加 Volume Override，Asset/Frame Settings 没开 → 特性完全无效（[R03] 明确三步）；② 指望 SSR 反射透明物体——SSR 的 Transparent 默认不进 GBuffer，`Receive SSR Transparent` 时只走 Approximation；③ Ray Tracing 模式反射中看不到 Decal（[R03] 限制）；④ 8GB 显存上 RTGI + 体积云 + 2K 同开。
- **轻量化替代方案**：SSR 关→Planar（仅平坦路面）+ Probe；SSGI 关→APV/Baked GI + SSAO；体积云关→HDRI 天空 + 高度雾；RT 关→SSR + Probe + Contact Shadow 关。
- **验证方法**：Rendering Debugger 逐项显示；Frame Debugger 确认 Pass 是否存在；在 Volume/Asset 分别关闭后记录帧时间差（同一相机、同一画面）；显存用独立遥测。
- **原始资料**：[R01][R03] ｜ **证据可信程度**：A。

## 3. Unreal Engine 5（5.6 文档基准）

- **解决的问题**：开箱即得的次世代写实渲染（Lumen + Nanite + VSM + TSR + Sky Atmosphere）。
- **基本原理**：延迟渲染；Lumen 做动态 GI/反射（屏幕追踪 + SDF 软件光追或 DXR 硬件光追）；Nanite 虚拟几何（GPU 簇剔除 + 自动 LOD）；VSM 虚拟化阴影页；TSR 时域超分/抗锯齿；LWC 大世界坐标。
- **适用引擎与版本**：5.6 文档（[R10]–[13]）；项目 `.uproject` 的 `EngineAssociation` 为空（[P08]），5.7 差异未核实。
- **实现前提**：DX12 + Shader Model 6（Nanite/VSM 需 **SM6.6 atomics**，或 Vulkan `VK_KHR_shader_atomic_int64`；NVIDIA Maxwell 及以上）（[R12][R13]）；Lumen 软件光追需开启 Generate Mesh Distance Fields（[R11]）。
- **主要性能开销**：Lumen Scene/Surface Cache 更新与 Final Gather；VSM 的 Shadow Depths（页数 × 页内几何，非 Nanite 贵得多）与 Shadow Projection；Nanite 的 overdraw（masked/聚合几何）；TSR 历史缓冲显存；任何一项在 8GB 峰值上都可能触发共享内存换页。
- **适用赛车游戏场景**：建筑/看台/护栏高模、黄昏与夜间氛围、GI 氛围光；**不适合**指望 Nanite 处理透明雨幕/玻璃、细丝铁丝网、骨骼蒙皮车体（骨骼 Nanite 为实验性，[R12]）。
- **常见错误**：① 项目级关 Nanite 仍假设 VSM 可用（[R14]）；② 同时想用 Lumen GI 与静态 lightmap（互相禁用，[R10]）；③ Lumen 不兼容 Forward Shading；④ 把 RHI primitives 当三角面数与 Unity 对比；⑤ 以为 Nanite 只是“无损提速”，忽略 masked/overdraw/材质数成本。
- **轻量化替代方案**：Lumen→关闭 GI/反射并回退到 SSR + Reflection Capture（反射回退见 [R10]“Reflection Method”）；Nanite→传统 LOD + HISM；VSM→Shadow Map Method 设为 CSM；TSR→TAA 或关闭。
- **验证方法**：`stat unit` / `stat gpu` / GPU Visualizer / `r.Nanite`、`ShowFlags`、Project Settings 实读；对每个开关记录“实际生效值”而非请求值；截图对比 + 独立帧时间采集。
- **原始资料**：[R10][R11][R12][R13][R14][P08] ｜ **证据可信程度**：A（官方文档）；VSM×Nanite 耦合为 B（Epic 员工论坛回复）。

## 4. Lumen（UE 5）

- **解决的问题**：全动态 GI 与反射，免烘焙，响应太阳/天气/材质变化。
- **基本原理**：先屏幕追踪，再回退到更可靠方法（软件 SDF 或硬件三角形光追，[R11]）；距离场用 Surface Cache 存材质属性与光照，分摊多帧更新；反射默认用 Surface Cache 求光照，HRT 可选 Hit Lighting 提升质量。
- **适用引擎与版本**：UE 5.6（[R10][R11]）。
- **实现前提**：软件路径 DX12+SM6、GTX-1070 及以上；硬件路径 DX12、RTX-2000/RX-6000 及以上（[R11]）；开启 **Generate Mesh Distance Fields**；软件路径要求模块化几何、墙厚 ≥10 cm，不支持 WPO（[R11]）。
- **主要性能开销**：Lumen Scene 每帧增量更新 + Final Gather；HRT 在 >10 万实例场景更新开销显著（[R10] 设置说明）；Surface Cache 分辨率/显存；8GB 显存 + 2K 分辨率下与体积云/VSM 叠加是主要爆显存组合（推断，需实测）。
- **适用赛车游戏场景**：看台/隧道/车底的环境反弹光，阴天与黄昏环境真实度；**高速移动是 Lumen 的弱项**——[R11] 原文：软件光追下 Lumen Scene 默认只覆盖相机 **200 m**（可调至 800 m），超出后仅剩屏幕追踪；**“Fast camera movement will cause Lumen Scene updating to fall behind where the camera is looking, causing indirect lighting to pop in as it catches up.”** 320 km/h（88.9 m/s）下 200 m 仅约 2.25 s 视野。
- **常见错误**：① 把 Lumen Reflections 当“免费镜面”——高质量镜面反射只有 HRT 才能做到（[R11]）；② 关掉 Lumen GI 只开 Lumen 反射却不启用 HRT（[R10] 明确 Standalone Lumen Reflections 要求 Lumen Hardware Ray Tracing，且自动启用 hit lighting）；③ 天气/太阳突变后立刻采样，GI 仍在数秒传播（[R10] Additional Notes）；④ 期待 ISM/Foliage 在 Surface Cache 中被支持而未用 Nanite（[R11]）。
- **轻量化替代方案**：关闭 Lumen GI → 传统 SkyLight + Reflection Capture + Distance Field AO / 烘焙；反射回退 SSR + Captures（scalability/设置项）；降低 Final Gather 质量与 Scene Detail；调低 `Lumen Scene View Distance` 省显存。
- **验证方法**：Lumen 可视化视图（Lumen Scene / Reflections）；对比“停表采样 vs 高速采样”的 GI 收敛；`r.DynamicGlobalIlluminationMethod`、`r.ReflectionMethod` 实际值读回；关闭 Lumen 后同机位截图 diff。
- **原始资料**：[R10][R11] ｜ **证据可信程度**：A。

## 5. Nanite（UE 5）

- **解决的问题**：超高面数几何免手动 LOD、GPU 端自动剔除与流送。
- **基本原理**：层次化簇（cluster）GPU 剔除 + 虚拟化几何流送；自动 LOD；Fallback Mesh 供碰撞、光追、烘焙等传统管线使用（[R12]）。
- **适用引擎与版本**：UE 5.6（[R12]）。
- **实现前提**：DX12 SM6.6 atomics；仅 Static Mesh / Geometry Collection（骨骼 Nanite 实验性）；材质 Blend Mode 仅 **Opaque / Masked**；场景实例硬上限 1600 万（[R12]）。
- **主要性能开销**：cull + raster 与材质求值（PS5 技术演示 1400p 内部渲染约 2.5 ms + 2 ms，[R12]）；**聚合几何**（发丝、枝叶、草）与**近层叠表面**导致 overdraw；顶点:三角比 >2:1 进入慢路径；每个独特材质一次开销；高位图/大量独特材质提升成本（[R12]）。
- **适用赛车游戏场景**：看台、维修区建筑、龙门架、雕塑、高模护栏主体；**不适合**：透明雨幕/玻璃（不支持 Translucent）、细丝铁丝网（masked 卡片配 Nanite 可能更慢，[R12] 原文“could be slower than non-Nanite”）、WPO 草（WPO 为 Beta，且与 VSM 缓存冲突）、22 辆各有独立材质的车（收益低、成本高）。
- **常见错误**：① 对 masked 植被卡片开 Nanite 期待提速；② 忽略 Nanite 不支持 MSAA/Forward/VR/光照通道；③ 用 `r.Nanite 0` 运行时关闭后仍把 VSM 计入基线；④ 只看三角数不看 overdraw 视口。
- **轻量化替代方案**：传统 LOD + HISM/Instanced Static Mesh；近景高模 + 远景 impostor；对于本项目 6 个赛道赛段的小资产包，Nanite 收益需要实测而非默认假设。
- **验证方法**：View Modes → Nanite Visualization（Overdraw、Clusters）；`NaniteStats`；对同一机位做 Nanite 开/关 A/B；VSM 页面统计（[R13]）。
- **原始资料**：[R12][R13] ｜ **证据可信程度**：A。

## 6. Virtual Shadow Maps（VSM，UE 5）

- **解决的问题**：匹配 Nanite 级别几何细节的高分辨率动态阴影，替代 CSM/逐物体阴影。
- **基本原理**：虚拟阴影贴图按 **128×128 page** 按需分配并按屏幕需求渲染，页跨帧缓存；Nanite 与非 Nanite 两条渲染路径并存（[R13]）。
- **适用引擎与版本**：UE 5.6（[R13]）。
- **实现前提**：DX12 SM6.6 atomics（或 Vulkan int64 atomics）、Maxwell 及以上；新项目默认 VSM，老项目用 `r.Shadow.Virtual.Enable` 或 Project Settings → Shadow Map Method 切换；启用后取代 CSM/预阴影等旧方法（[R13]）。**5.6 实测现象**：`r.Nanite.ProjectEnabled=False` 时 VSM 不工作（回退 CSM），Epic 员工确认源自 CL#41759390（非有意），且无计划正式恢复（[R14]，B 级）。
- **主要性能开销**：Shadow Depths ∝ 需渲染的页数 × 页内几何量（非 Nanite 贵得多）；Shadow Projection ∝ 全屏采样数；**骨骼/WPO/PDO 对象每帧使缓存失效**；大量小本地光源仍是 WIP（[R13]）。
- **适用赛车游戏场景**：树影、看台大阴影、夜间泛光灯；**风险点**：22 辆车（刚体+WPO 尾翼/车轮）+ WPO 草地会持续让页失效；护栏/铁丝网若为非 Nanite 且大量实例会推高 Shadow Depths。
- **常见错误**：① 5.6 项目关 Nanite 后仍认为 VSM 生效；② 用 CSM 的 `Dynamic Shadow Distance` 思维理解 VSM 距离；③ 开可视化视图后不关就测性能（[R13] 明确有可测影响）；④ 植被 WPO 不做距离裁剪。
- **轻量化替代方案**：传统 CSM（Shadow Map Method）；关闭远处非 Nanite 小物件投影；`r.Shadow.Virtual.NonNanite.IncludeInCoarsePages 0`（[R13] 推荐）；植被远距改用接触阴影。
- **验证方法**：VSM 可视化（vpage/cache）；`r.Shadow.Virtual.ShowStats 1`；切换 Shadow Map Method 对比；确认 `r.Nanite.ProjectEnabled` 实际值与 Nanite 资产占比。
- **原始资料**：[R12][R13][R14] ｜ **证据可信程度**：A（官方文档）+ B（论坛耦合问题）。

## 7. Reflection Probes（反射探针）

- **解决的问题**：提供屏幕外/粗糙表面的环境反射，是 SSR 失效区域的兜底。
- **基本原理**：在探针位置渲染 cubemap（或 HDRP 的 planar/probe 组合），按距离混合；box projection/视差校正让反射随相机移动有正确视差（否则反射“贴”在物体上）。
- **适用引擎与版本**：URP、HDRP（[R01]）、UE Reflection Capture；三端通用。
- **实现前提**：烘焙探针需静态场景；实时探针需渲染资源与更新策略；HDRP 里 SSR 与 Probe 的混合、URP 里 probe 归一化等细节按管线不同（[R01]：URP 无 “Reflection Probes Normalization”）。
- **主要性能开销**：烘焙成本一次性（显存 ≈ 面数 × 6 × mip）；实时探针每次重渲 6 面；每个像素多探针混合的采样成本。
- **适用赛车游戏场景**：沿 2.25 km 赛道布设 8–16 个烘焙探针 + Blend Distance；车漆/碳纤维/护栏/头盔；夜间泛光灯反射。
- **常见错误**：① 单探针覆盖整条赛道 → 车漆反射出远处错误的天空/看台；② 探针高度设在 10 m 而车在 0.5 m → 反射地平线错位；③ 每帧刷新实时探针；④ 天气切换后探针不更新，湿地反射仍是旧晴天。
- **轻量化替代方案**：赛道沿线稀疏烘焙探针 + 车体局部实时/球谐；夜间仅更新近车探针；用 cubemap 数组按赛段混合。
- **验证方法**：球体/车漆材质球绕车一周观察反射是否跳变；关闭 SSR 后探针是否仍给出合理反射；切换天气后检查探针贴图是否刷新。
- **原始资料**：[R01]（能力对照）、[R03]（HDRP 反射体系）｜ **证据可信程度**：A（能力）；具体调参为工程经验（B）。

## 8. Adaptive Probe Volumes（APV）

- **解决的问题**：替代旧 Light Probe Group，解决大场景动态物体（车）间接光接缝、按几何密度自动布点、支持流送与天空遮蔽。
- **基本原理**：把光照探针组织为体积（probe volume），运行时逐像素采样并做混合/流送；支持 Sky Occlusion。
- **适用引擎与版本**：URP 17.0、HDRP 17.0（[R01]：URP 支持 per-pixel、blending、streaming、sky occlusion；**不支持 touchup volumes 与 reflection probe normalization**）。
- **实现前提**：Compute Shader 支持；需烘焙探针数据（Baking 生成的 lighting data）；与场景/几何变更同步重新烘焙；和 Baked GI（lightmaps）组合时避免重复计光。
- **主要性能开销**：显存随 probe 密度与体积膨胀，流送池/磁盘占用；逐像素采样开销较小但非零；烘焙时间长。
- **适用赛车游戏场景**：一整条 2.25 km 赛道按赛段分块烘焙 APV（正好对应 6 赛段），22 辆车及其部件在 APV 中取间接光与天空遮蔽；阴天到夜晚的环境变化用 APV + 动态主光。
- **常见错误**：① probe 密度按默认全局设置铺满 2 km 赛道 → 显存/烘焙时间爆；② 只烘焙 APV 却没把场景标记为可烘焙/静态贡献者；③ 与 lightmap 双重计光；④ 以为 APV 能替代反射（它只做漫反射间接光）。
- **轻量化替代方案**：按赛段局部烘焙 + 车载/车周少量实时探针；纯 SH 环境光 + Light Probe Group；关闭 APV 时回退到环境光 + AO 的消融基线。
- **验证方法**：Rendering Debugger → Probe Volume 可视化；逐赛段截取“开/关 APV”差异图；测量开启后显存增量与加载时间。
- **原始资料**：[R01] ｜ **证据可信程度**：A（能力与限制）；参数建议为工程经验。

## 9. Baked GI 与 Hybrid Lighting（烘焙 GI + 混合光照）

- **解决的问题**：把静态环境（看台、建筑、护栏、赛道）的间接光/阴影预计算，换取运行时成本与稳定性。
- **基本原理**：Lightmap 存表面间接光/烘焙直接光；光照探针存动态物体间接光；Mixed 光照让主光实时、其余部分烘焙（Baked Indirect / Shadowmask / Subtractive 等模式）；HDRP 用 Volume/光照贴图 + 烘焙管线，UE 用 Lightmass（Lumen 开启时 lightmap 被隐藏，[R10]）。
- **适用引擎与版本**：URP/HDRP 17.0（[R01] Baked GI=Yes）、UE 5.6（Lightmass；Lumen 与静态光不共存，[R10]）。
- **实现前提**：静态几何标记；光照贴图 UV2；多套天气/时间需要多套烘焙或只烘焙间接光；APV 与 lightmap 需明确分工。
- **主要性能开销**：lightmap 显存与包体（分辨率×数量）；APV 数据流送；烘焙时间与迭代成本。
- **适用赛车游戏场景**：日间/黄昏静态环境烘焙 + 动态太阳（仅间接光烘焙）+ 动态车；夜间若灯位固定可烘焙泛光灯直接光。
- **常见错误**：① 动态太阳（天气预设改太阳高度角）却把直接光烘进 lightmap → 阴影不随太阳动；② lightmap 分辨率过高吃显存；③ 混用 Lumen 与 lightmap（UE 直接隐藏/禁用，[R10]）；④ Hybrid 模式下忘了“混合光照”对动态车不产生接触阴影，需要 Contact Shadow/SSAO 补。
- **轻量化替代方案**：只烘焙间接光 + 1 盏实时方向光（Baked Indirect）；单套光照数据配合天气参数做乘性调整；关闭烘焙改用 APV + AO。
- **验证方法**：关闭实时主光只看烘焙结果是否合理；旋转太阳后检查阴影是否动；对比烘焙开/关的 package 体积与显存；用 RenderDoc/Frame Debugger 确认 lightmap 采样通道。
- **原始资料**：[R01][R10] ｜ **证据可信程度**：A（能力/互相排斥），工作流细节为通用工程经验（B）。

## 10. Screen Space Reflections（SSR）

- **解决的问题**：在不烘焙 cubemap 的前提下给湿地、车漆、护栏、积水提供随画面变化的实时反射。
- **基本原理**：用当前帧（HDRP 为上一帧模糊 mip，[R03]）颜色 + 深度缓冲做屏幕空间射线步进；命中则取色，未命中回退到探针/环境。
- **适用引擎与版本**：**URP 17.0：无**（[R01]）；HDRP 17.0：有（Asset + Frame Settings + Volume 三层，[R03]）；UE 5.6：传统 SSR，或由 Lumen 的屏幕追踪承担（[R10]）。
- **实现前提**：HDRP 需 HDRP Asset 开启、Frame Settings 开启、Volume 加 Override；Transparent 默认不参与（特殊材质需开启 Receive SSR Transparent 且只走 Approximation）；DXR 反射模式不含 Decal（[R03]）。
- **主要性能开销**：全屏射线步进 + 层次化 Z 加速 + 模糊/时域降噪；反射越粗糙（roughness 越高）采样成本越高；分辨率线性放大。
- **适用赛车游戏场景**：干地车漆（主车）、湿滑路面的高光条带、积水、金属护栏、T-Cam 看不到的车身反射。
- **常见错误**：① 期待 SSR 反射屏幕外物体（看台/天空靠探针补）；② 高速下反射闪烁/拖尾归咎于“SSR bug”，实际是反射结果未做时域稳定；③ 在 URP 17.0 上设 `ssr=true` 做消融（配置 [P04] 与事实 [R01] 冲突，会得到无效对照）；④ 只加 Volume Override 不打开 Asset/Frame Settings（[R03]）。
- **轻量化替代方案**：平坦路面用 Planar Reflection（HDRP）；车漆用高质量 cubemap 探针 + box projection；降低 SSR 分辨率/最大距离；干地场景整体关闭。
- **验证方法**：Frame Debugger/GPU Visualizer 确认 SSR Pass 存在；在屏幕外放一个高对比物体，看其是否从反射中消失（SSR 的固有边界）；开/关 A/B 帧时间；湿地场景用静帧与 320 km/h 视频各检查一次。
- **原始资料**：[R01][R03][P01][P04] ｜ **证据可信程度**：A。

## 11. Screen Space Global Illumination（SSGI）

- **解决的问题**：不烘焙地近似屏幕内物体的间接光/颜色渗色与接触处反弹光。
- **基本原理**：屏幕空间射线/采样深度与颜色，时域降噪累积；只能利用当前画面可见信息。
- **适用引擎与版本**：HDRP 17.0：有（另有 Ray-traced GI）；**URP 17.0：无**（[R01] 原文 “Realtime Global Illumination: Screen space GI: No / No / Yes”）；UE 5.6：Lumen 取代 SSGI/DFAO（[R10]）。
- **实现前提**：HDRP Frame Settings/Asset 中启用；与体积雾、透明、粒子的交互有限；屏幕外无贡献。
- **主要性能开销**：半分辨率左右的射线 + 时域降噪；与 SSR 同时开启时叠加；在 8GB 显存 + 2K 下与 RT/体积云叠加风险最高。
- **适用赛车游戏场景**：车底/轮胎周围的环境反弹、隧道口、看台阴影下的暖色反弹、夜间泛光灯附近的溢光。
- **常见错误**：① 期待 SSGI 处理屏幕外光源/大场景全局（应使用 APV/烘焙/Lumen）；② 时域降噪在高速运动时产生拖影/漏光；③ 在 URP 上“开 SSGI 做消融”（不存在该特性）。
- **轻量化替代方案**：APV/烘焙间接光 + SSAO + 环境光；HDRP 仅对特定 Volume（维修区/隧道）启用；关闭后以 AO 补足。
- **验证方法**：Rendering Debugger 单独查看 SSGI 通道；同机位开/关差异图；用静态相机与高速相机各录一段，检查拖影/漏光。
- **原始资料**：[R01][R10] ｜ **证据可信程度**：A。

## 12. Physically Based Sky（物理天空）

- **解决的问题**：给出物理一致的太阳高度/大气散射/黄昏冷暖过渡，并驱动环境光与反射。
- **基本原理**：HDRP 内置物理天空（大气散射、气溶胶、行星参数，Volume 组件）；UE 为 Sky Atmosphere；URP 无，只能 HDRI 天空盒 + 雾。
- **适用引擎与版本**：HDRP 17.0（有）、UE 5.6（Sky Atmosphere）、URP 17.0（无，[R01]）。
- **实现前提**：统一曝光基准（EV/物理相机，HDRP）；天空/太阳角度与天气预设严格对齐；环境光与反射探针需随天空更新（否则车漆反射旧天空）。
- **主要性能开销**：全屏逐像素/查找表计算，通常可接受；真正成本来自配套的体积云/雾与探针重渲。
- **适用赛车游戏场景**：正午、黄昏（本项目 4 天气中的 sunset_dusk）、阴天；需要三引擎“同太阳高度角、同方位角、同色温”对齐。
- **常见错误**：① 各引擎曝光体系不同却用同一 EV/强度 → 画面亮度差异被误读为画质差异；② 太阳方向/朝向约定不一致（项目审计已发现三端白天光向不同，[P07]）；③ 改了天空但探针没更新。
- **轻量化替代方案**：URP 用 HDRI 天空盒 + 距离雾；HDRP/UE 关闭体积云只留物理天空仍能获得良好晴空/黄昏渐变（[R11] 同思路）。
- **验证方法**：固定机位四天气截图 + 曝光直方图；在同一帧读回太阳方向向量与主光方向做点积；切换天气后对比车漆反射。
- **原始资料**：[R01][R11] ｜ **证据可信程度**：A（能力）；对齐细节 B。

## 13. Volumetric Clouds（体积云）

- **解决的问题**：提供有厚度、可投射云影、可随时间变化的天空云层，提升黄昏/阴天写实度。
- **基本原理**：HDRP 体积云为多散射 + 时域重投影的体积渲染；UE 为 Volumetric Cloud 组件（依赖/配合 Sky Atmosphere）；URP 无（[R01]）。
- **适用引擎与版本**：HDRP 17.0、UE 5.6；URP 17.0 不支持（[R01]）。
- **实现前提**：HDRP Volume + Frame Settings/Asset；UE 需启用 Volumetric Cloud 组件与相关项目设置；显存与分辨率预算。
- **主要性能开销**：全屏 ray-march、受光步进、时域重投影与降噪；半分辨率/降低步进可显著降本；云影需要阴影参与。
- **适用赛车游戏场景**：黄昏低角度光、阴湿天的层次；高速移动下体积云的重投影需要检查拖影/呼吸感。
- **常见错误**：① 8GB 显存 + 2K 下全分辨率高步进云；② 云影与地面阴影精度/范围不匹配出现闪烁；③ 云变化速度与采样窗口冲突（30 s 预热内云形还在演化，A/B 两次采样云不同）。
- **轻量化替代方案**：HDRI 天空盒（烘焙云层）+ 距离雾 + 少量 2D 云片；只在截图/展示模式开启体积云。
- **验证方法**：开关云对比帧时间与显存；固定时间种子/暂停云演化后做 A/B；GPU Visualizer 看云 Pass 占比。
- **原始资料**：[R01][R15] ｜ **证据可信程度**：A（URP 无）、B（具体参数）。

## 14. Volumetric Fog（体积雾）

- **解决的问题**：给夜间灯光光柱、湿地薄雾、晨雾、隧道口空气感提供随光照变化的体积散射。
- **基本原理**：HDRP 为 froxel 网格体积雾（可受局部体积雾、阴影、光轴影响）；UE 为 Exponential Height Fog 的单向/体积雾选项；URP 无（[R01] 列出的 Volumetrics 项全为 No）。
- **适用引擎与版本**：HDRP 17.0、UE 5.6；URP 17.0 不支持（[R01]）。
- **实现前提**：密度、距离、网格分辨率与阴影距离需一起调；与天空/曝光一致。
- **主要性能开销**：froxel 分辨率 × 每 voxel 光照/阴影采样；体积纹理显存；在笔记本 8GB 上与 SSR/SSGI 叠加。
- **适用赛车游戏场景**：夜间赛道泛光灯体积光、阴湿天远景衰减、雨季薄雾。
- **常见错误**：① 体积雾作用距离短于可见距离 → 远处突然“干净”；② 网格分辨率过高吃 GPU；③ 把雾当万金油导致画面发灰对比下降。
- **轻量化替代方案**：高度雾/距离雾 + 少量雾片（URP 只能走这条）；降低 froxel 分辨率；只在夜间/湿地档开启。
- **验证方法**：开/关对比帧时间与显存；沿 320 km/h 直线录屏检查雾截断/闪烁；GPU Visualizer 看 Volumetric Lighting Pass。
- **原始资料**：[R01][R15] ｜ **证据可信程度**：A（能力）；参数为 B。

## 15. Clear Coat（清漆层）

- **解决的问题**：车漆/碳纤维/头盔的“双层高光”质感——底层金属漆 + 顶层低粗糙度透明清漆。
- **基本原理**：在基础 BRDF 上叠加一层低粗糙度介质层（清漆 Fresnel + 能量守恒衰减底层），代表清漆/罩光漆；Unity URP 用 Complex Lit 或自定义 Shader Graph/HLSL；HDRP 用 Lit/StackLit 的 Clear Coat；UE 用 Clear Coat / Clear Coat Simple 着色模型。
- **适用引擎与版本**：URP/HDRP 17.0（[R01] ClearCoat=Yes）、UE 5.6。
- **实现前提**：Clear Coat 需要环境反射来源（Probe/SSR/Lumen）质量足够，否则清漆高光会“糊”；需要正确法线（清漆法与底漆法线可分离：橘皮/划痕）。
- **主要性能开销**：第二层镜面高光 + 额外反射采样，像素成本近似翻倍；在 22 车全员开启时线性累积（尤其 T-Cam 近景大屏占比的车辆）。
- **适用赛车游戏场景**：主车车漆、碳纤维清漆、头盔 — **只对主车/近景车开启** 是最划算的策略。
- **常见错误**：① 全场景所有材质开清漆；② 清漆粗糙度设 0（像塑料/镜面），实际车漆清漆通常不是绝对镜面；③ 底层 metallic 设 1 又叠加过高清漆能量 → 过曝；④ 远处 LOD 不关清漆。
- **轻量化替代方案**：远处车与性能档用单层 Lit 高 smoothness 近似；只保留主车清漆；用贴图模拟第二高光。
- **验证方法**：材质球开/关清漆 GPU 抓帧对比；22 车场景开/关清漆的帧时间差；在黄昏与夜间各看一次高光是否自然。
- **原始资料**：[R01] ｜ **证据可信程度**：A（能力）；参数范围为工程经验 B。

## 16. PBR Materials（基于物理的材质）

- **解决的问题**：让不同引擎/不同材质在物理一致的模型下表现，减少“调参玄学”。
- **基本原理**：metallic/roughness 工作流 + 能量守恒；漫反射 albedo、F0（非金属 ~0.04）、微表面粗糙度；法线贴图提供切线空间细节。
- **适用引擎与版本**：三端均支持；差异在**通道打包**与**法线贴图绿通道方向**（Unity 为 OpenGL/Y+，UE 为 DirectX/Y−，导入 UE 需翻绿通道或翻转贴图）以及 Unity MaskMap（R=Metallic, G=Occlusion, B=Detail, A=Smoothness）与 UE ORM（R=AO, G=Roughness, B=Metallic）的通道顺序差异（项目已约定只做通道重排，[P07] 对应审计 06）。
- **实现前提**：sRGB/线性正确区分（albedo 用 sRGB，法线/粗糙度/金属度线性）；一致的 texel density；mipmap 与各向异性过滤。
- **主要性能开销**：纹理采样数、纹理带宽与 mip/流送；高分辨率 2K 贴图 × 多材质 × 车的数量；在 8GB 显存上纹理池是主要占用之一。
- **适用赛车游戏场景**：沥青（干/湿）、路缘石、碳纤维、车漆、轮胎橡胶、护栏金属、观众/看台；沥青需要高 texel density 以支撑 320 km/h 近景。
- **常见错误**：① 法线绿通道方向弄反导致凹凸反向；② 粗糙度贴图被 sRGB 采样、或把 smoothness 直接塞进 roughness → 反相；③ albedo 做过曝/过暗（非物理）；④ 认为 PBR 材质自带真实感而不调光照/曝光；⑤ 通道重排后未校验 RGBA。
- **轻量化替代方案**：远处材质降分辨率/mip 偏置；合并材质槽减少 draw；对同一车队的 11 套涂装用纹理图集/次表面贴图而非独立材质。
- **验证方法**：导入后逐通道抽样（R/G/B/A 与源对比）；法线贴图用“凹凸方向测试球”；渲染 Debugger 看 albedo/roughness/metallic 缓冲；同资产三端同机位截图。
- **原始资料**：[R01][P07] ｜ **证据可信程度**：A（通道约定与工具事实）；工作流为 B。

---

### 本文件给基准实验的三条提醒
1. **URP 的 SSR/SSGI/体积云/体积雾在 6000.0 上不存在**，任何围绕它们的“URP 轻量化结论”都必须先确认开关确实产生了效果（[R01] vs [P04]）。
2. **UE 5.6 的 VSM 与“项目级关闭 Nanite”耦合**（[R14]），消融矩阵里的 `Nanite=false + VSM` 组合在 5.6 上跑出来的是 CSM，而不是“VSM 关闭”对比。
3. **Lumen 在高速相机下的 GI 追赶延迟**（[R11]）意味着 320 km/h 段的 GI 成本/质量与静止展示画面不是同一状态，采样窗口与预热长度需要单独讨论。
