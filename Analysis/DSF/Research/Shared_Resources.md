# 通用开源资源专项调研（赛道 / 车辆动力学 / 素材）

> 调研日期：2026-12-31。方法：GitHub API 元数据、README/许可证/文件树、tevy.dev 与 polyhaven 官方页面（元数据存档于 `Research/_sources/`）。未向工程接入任何资源，未下载完整仓库正文。
> 场景：2022–2025 地效时代原创方程式赛车游戏，优先参考 2024 赛季技术体系；需要上海赛道原型、圈速记录与最快圈幽灵车。

## 0. 结论速览

| 资源 | 许可证 | 最近更新（截至 2026-12-31） | 集成难度 | 实际价值与建议 |
| --- | --- | --- | --- | --- |
| juanmanzanero/fastest-lap | MIT | 2023-08-16 | 中（离线工具链） | **高（参考级）**：3DOF F1 瞬态模型，可离线生成基准圈速/车辆目标，不直接嵌入运行时 |
| TUMFTM/racetrack-database | **LGPL-3.0** | 2021-09-18 | 低（技术）/**高（许可）** | 上海中心线/宽度/赛车线可直接做原型参考；**勿直接并入 UE 工程**（见 §8） |
| TUMFTM/global_racetrajectory_optimization | **LGPL-3.0** | 2023-07-06 | 中（Python 旧依赖） | 可离线生成最小曲率/最小时间赛车线，为幽灵车速度曲线提供参考 |
| TUMFTM/race-simulation | **LGPL-3.0** | 2023-03-25 | 中（Python 3.8 + TF 旧版） | 偏策略/进站/轮胎衰减模拟，当前最小可玩范围用不到，后续赛季模式可参考 |
| bacinger/f1-circuits | MIT | 2026-11-23 | 低 | 轻量 GeoJSON 赛道轮廓，含中国上海站；适合做地图/赛道选择原型 |
| tevy.dev Formula Car | **CC0 1.0** | v1 2026-10-27 | 低 | **高**：46,816 三角形原创通用 F1 外形，3 级 LOD，带 DRS 襟翼/车轮/方向盘运动部件，可做原型/占位 |
| Poly Haven | **CC0** | 持续更新 | 低 | **高**：HDRI 天空、沥青/轮胎/金属 PBR 贴图与模型，免署名可商用 |

---

## 1. fastest-lap

- **项目名称**：fastest-lap（车辆动力学模拟器）
- **官方地址**：https://github.com/juanmanzanero/fastest-lap
- **许可证**：**MIT**（GitHub API 识别）。
- **依赖**：C++ 核心库 + Python API；README 说明使用 **Ipopt**（非线性求解器）与 **CppAD** 进行自动微分/优化；需 CMake 构建；提供 macOS/Linux/Windows CI；示例依赖 Python 科学栈（具体见仓库 `examples/`）。未随仓库提供开箱即用的 Windows 二进制。
- **支持版本**：持续 CI（Windows/Linux/macOS badge）；文档在 fastest-lap.readthedocs.io；无明确游戏引擎版本概念（独立工具链）。
- **最近维护**：最近推送 **2023-08-16**；663 stars、57 forks、8 open issues；之后无新提交（约 3 年）。
- **可直接利用模块**：
  - 3DOF 车辆模型（纵向/横向/偏航），F1 默认参数：`database/limebeer-2014-f1.xml`；
  - 最优圈速（optimal laptime）求解：瞬态动力学 + 一阶配点/梯形积分 + Ipopt；
  - G-G 图（给定速度下 ax-ay 可行域）；
  - Python 示例：`examples/python/f1/optimal-laptime`、`examples/python/kart/gg-diagram`。
- **对应源代码位置**：`src/main/`（C++ 库）、`src/main/python/fastest_lap.py`（Python 绑定）、`examples/python/`（示例）、`database/limebeer-2014-f1.xml`（F1 参数）。
- **集成难度**：**中（仅离线使用）**。需要配置 Python/C++ 构建与 Ipopt/CppAD；若仅用其模型公式/参数做参考，难度低。
- **潜在兼容性问题**：不能直接作为实时游戏物理（求解慢、面向离线最优控制）；依赖较老（2023 停更）；Windows 构建需自行处理 Ipopt 动态库；输出圈速与真实 2024 F1 规则（ERS/DRS/轮胎）并非一一对应，只适合趋势/基准参考。
- **独立素材授权限制**：MIT 代码与参数可商用，保留版权声明；`database/` 参数来自公开文献（Limebeer 2014），引用文献不等同素材授权，需自行确认参数来源。
- **实际价值**：**高（参考/验证工具）**。可用于离线评估“某组车辆参数在一条赛道上的理论圈速/极限”，帮助校准游戏内车辆或生成幽灵车速度曲线的上界；不建议嵌入运行时。与 UE/Unity 无直接集成冲突。

## 2. racetrack-database

- **项目名称**：TUMFTM/racetrack-database（赛道中心线/宽度/赛车线数据库）
- **官方地址**：https://github.com/TUMFTM/racetrack-database
- **许可证**：**LGPL-3.0**（GitHub API 识别；仓库根 `LICENSE`）。
- **依赖**：无运行时代码依赖；纯 CSV 数据（`tracks/*.csv`: x_m, y_m, w_tr_right_m, w_tr_left_m；`racelines/*.csv`: x_m, y_m）。README 建议配合 TUMFTM/trajectory_planning_helpers 使用。
- **支持版本**：纯数据，与引擎版本无关；覆盖 25 条赛道（F1/DTM/IndyCar），**包含 Shanghai, China (F1)**。
- **最近维护**：最近推送 **2021-09-18**；348 stars、47 forks；无后续更新。
- **可直接利用模块**：
  - `tracks/Shanghai.csv`：中心线 + 左右宽度；
  - `racelines/Shanghai.csv`：最小曲率赛车线；
  - 其他 24 条赛道可作布局对照/程序化生成参考。
- **对应源代码位置**：`tracks/Shanghai.csv`、`tracks/*.csv`、`racelines/Shanghai.csv`、`racelines/*.csv`、`README.md`。
- **集成难度**：**低（技术）/ 高（许可合规）**。CSV → 样条 → Unity/UE 网格的转换不难；但 LGPL 数据直接嵌入游戏资源需评估分发义务，且与 UE 的 Epic Content License 存在冲突风险。
- **潜在兼容性问题**：
  - 数据源自 OpenStreetMap + 卫星影像宽度提取，精度随地区差异大；无海拔、路肩、DRS 区、维修区通道、路面倾角等 2024 所需细节；
  - 赛道名称/布局涉及真实赛事与商标，**只适合作为原型参考**，正式发行版应使用原创赛道或取得授权；
  - LGPL-3.0 与 Epic Content License 第 5(b) 条的组合限制（见 §8）。
- **独立素材授权限制**：LGPL-3.0 要求提供对应源代码/数据及许可声明、允许修改与再链接；作为“数据”而非库使用仍存在义务解释空间，建议法务确认。
- **实际价值**：**高（原型几何参考）**。上海原型阶段可离线读取其中心线/宽度，生成自己的样条与赛道网格；若决定商用，建议以“参考后自行重建/程序化生成”的方式规避直接再分发 LGPL 数据与真实赛道复刻风险。

## 3. global_racetrajectory_optimization

- **项目名称**：TUMFTM/global_racetrajectory_optimization
- **官方地址**：https://github.com/TUMFTM/global_racetrajectory_optimization
- **许可证**：**LGPL-3.0**。
- **依赖**：Python 3.7（Ubuntu 20.04 开发）；`requirements.txt` 含 numpy/scipy/matplotlib/cvxpy/quadprog/cython 等（以仓库文件为准）；Windows 上 `cvxpy`/`quadprog` 需 MSVC Build Tools（本机已有 VS2022 Build Tools）。
- **支持版本**：Python 3.7 时代；未声明支持 Python 3.12/3.13，需虚拟环境与版本锁定。
- **最近维护**：最近推送 **2023-07-06**；643 stars、246 forks、9 open issues。
- **可直接利用模块**：
  - `main_globaltraj.py`：主入口（最短路径/最小曲率/最小时间/含动力总成行为）；
  - `frictionmap/`：摩擦图生成/处理；
  - `helper_funcs_glob/`：导入/插值/赛道预处理/导出/绘图；
  - `opt_mintime_traj/`：最小时间轨迹、动力总成/热/电池状态模型（可用于 ERS 简化参考）；
  - `inputs/`、`params/`：示例赛道与参数。
- **对应源代码位置**：`main_globaltraj.py`、`main_gen_frictionmap.py`、`params/`、`inputs/tracks/`、`inputs/veh_dyn_info/`、`opt_mintime_traj/`。
- **集成难度**：**中**。需 Python 3.7–3.10 环境、旧版依赖；作为离线管线运行，输出赛车线 CSV 给游戏使用。
- **潜在兼容性问题**：旧依赖在 Python 3.13 上安装困难；许可 LGPL-3.0（同 §8）；最小时间优化结果依赖车辆参数，不能直接当作真实 2024 F1 圈速。
- **独立素材授权限制**：LGPL-3.0；示例赛道数据也可能继承第三方（OpenStreetMap）许可，需核对。
- **实际价值**：**中高（离线工具）**。可用于为原创赛道生成平滑赛车线/速度剖面，作为幽灵车参考轨迹与 AI 线路；如果仅参考算法思路自行实现，则无需引入 LGPL 代码。

## 4. race-simulation

- **项目名称**：TUMFTM/race-simulation
- **官方地址**：https://github.com/TUMFTM/race-simulation
- **许可证**：**LGPL-3.0**。
- **依赖**：Python 3.8；`requirements.txt` 固定旧版本：numpy 1.18.4、matplotlib 3.2.1、pandas 1.0.4、scipy 1.4.1、cvxpy 1.1.7、tensorflow 2.2.0、tensorflow-probability 0.10.1、tf-agents 0.5.0（Windows 需 VC++ 编译器）。
- **支持版本**：Python 3.8 / Windows 10、Ubuntu；现代 Python 与 TensorFlow 版本不兼容。
- **最近维护**：最近推送 **2023-03-25**；128 stars、45 forks、4 open issues。
- **可直接利用模块**：`racesim/`（整场赛事逐圈模拟：进站、轮胎衰减、燃油、车手/车辆交互、蒙特卡洛）、`racesim_basic/`（基础策略）、`main_racesim.py`、`main_racesim_basic.py`、`machine_learning/`（VSE 预处理器）、`machine_learning_rl_training/`（强化学习训练）。
- **对应源代码位置**：`racesim/src/{car.py, combustioncar.py, electriccar.py, driver.py, _race_montecarlo.py, _race_raceanalysis.py}`、`main_racesim.py`、`main_racesim_basic.py`、`helper_funcs/`。
- **集成难度**：**中**（环境搭建重）；与当前“单车圈速 + 幽灵车”最小范围关联弱。
- **潜在兼容性问题**：旧 TensorFlow 依赖安装困难、体积大；不提供实时物理；LGPL-3.0；车辆模型聚焦策略层，不是 2024 F1 驾驶物理。
- **实际价值**：**低（当前阶段）/ 中（未来赛季模式）**。如果后续做多车正赛、轮胎策略、进站窗口，可离线参考其模型；不要把该 Python 栈塞进游戏运行时。

## 5. f1-circuits

- **项目名称**：bacinger/f1-circuits（Formula 1 circuits in GeoJSON）
- **官方地址**：https://github.com/bacinger/f1-circuits
- **许可证**：**MIT**（GitHub API 识别；仓库根 `LICENSE.md`）。
- **依赖**：无；纯 GeoJSON/JSON 数据；可直接用 JS/Python/引擎 JSON 解析器读取。
- **支持版本**：与引擎无关；2026 赛季版（含 `championships/f1-locations-2026.json`、`circuits/es-2026.geojson`）。
- **最近维护**：**活跃**。最近推送 **2026-11-23**；420 stars、78 forks、0 open issues。
- **可直接利用模块**：`circuits/cn-2004.geojson`（上海国际赛车场轮廓）、`f1-circuits.geojson`（全部合并）、`f1-locations.geojson`/`.json`（地点坐标）、`championships/f1-locations-*.json`。
- **对应源代码位置**：`circuits/cn-2004.geojson`、`f1-circuits.geojson`、`f1-locations.geojson`、`README.md`。
- **集成难度**：**低**。GeoJSON 折线 → 平滑样条 → 赛道网格。
- **潜在兼容性问题**：仅几何轮廓，**无赛道宽度、海拔、倾角、路肩、维修区、DRS 区**；坐标是经纬度，需投影/局部米制转换；赛道布局/名称涉及 Formula 1 商标与真实赛道版权，**只可作原型参考，正式发布建议原创化**；MIT 要求的版权与许可声明需随分发保留。
- **独立素材授权限制**：MIT 仅覆盖数据/代码；真实赛道名称/布局的商标与赛事权属不由 MIT 授予。
- **实际价值**：**中**。可与 TUM 数据库互相对照/补充，快速搭出上海原型的地图轮廓；正式产品需原创赛道。

## 6. tevy.dev — Open-Wheel Formula Car

- **项目名称**：Open-Wheel Formula Car（tevy.dev 模型库）
- **官方地址**：https://tevy.dev/models/formula-car
- **许可证**：**CC0 1.0**（页脚："All tevy assets are CC0 1.0"）。
- **依赖**：GLB 格式（LOD0 46,816 tris / 1.2 MB；LOD1 11,940 tris / 484 KB；LOD2 4,124 tris / 160 KB）；标准 glTF 2.0 导入器即可（UE Interchange/glTF、Unity glTFast 或 Blender 中转）。
- **支持版本**：v1（2026-10-27），带 pinned URL（`/v1/lod0.glb`，版本固定）与 latest URL。
- **最近维护**：模型页显示 v1 发布于 2026-10-27，属当前在售/在架资产；站点提供 models.json / skies.json / materials.json 列表。
- **可直接利用模块**：完整车体与多部件：车轮（`wheel_FL/FR/RL/RR`）、方向盘（`steering_wheel`）、前翼（`front_wing`）、尾翼（`rear_wing`）、**DRS 襟翼（`drs_flap`）**；尺寸 2.01×0.95×5.5 m；18 英寸光头胎；含 Halo、驾驶员坐姿、多元素翼片、侧箱；3 级 LOD。
- **对应源代码位置**：`https://tevy.dev/models/formula-car/v1/lod0.glb`（及 lod1/lod2）；站点 `models.json` 索引。
- **集成难度**：**低**。导入后核对坐标轴、比例、材质槽与部件命名即可。
- **潜在兼容性问题**：通用设计、**非 2024 真实车队复刻**（适合作为原创原型或占位，最终仍需符合项目“原创 2024 时代赛车”设定）；DRS 襟翼是独立部件，需在引擎中绑定旋转枢轴与规则；GLB 材质为 PBR，需要按 URP/UE 管线重绑（URP Lit / UE 材质），并生成碰撞/物理资产；无 LOD 碰撞体；需核对轮胎半径/轴距与项目锁定规格（当前项目轮径 0.36 m、轴距 3.4 m，tevy 尺寸 5.5×2.01 m 需缩放或重定向）。
- **独立素材授权限制**：**CC0，无署名要求、可商用、可再分发**；仍建议在 `THIRD_PARTY` 记录来源与版本。
- **实际价值**：**高（短期原型）**。最快拿到带 DRS 襟翼与多 LOD 的完整方程式外形，用于验证 T-Cam、DRS 动画、LOD、光照与性能；长期看若要突出“2024 地效时代原创设计”，需在它的结构基础上做造型差异化或自建高模。

## 7. Poly Haven

- **项目名称**：Poly Haven（HDRI / PBR 贴图 / 3D 模型库）
- **官方地址**：https://polyhaven.com/ ；许可页 https://polyhaven.com/license
- **许可证**：**CC0**（全部 HDRI、贴图、模型均为 CC0；官方明确可商用、无需署名、可再分发）。
- **依赖**：下载的 `.hdr`/`.exr` HDRI、贴图（JPG/PNG/EXR，分辨率 1K–16K）、`.blend`/`.fbx`/`.gltf` 模型；需引擎导入管线。批量下载建议使用官方 API（api.polyhaven.com，受单独 API ToS 约束，禁止网页抓取）。
- **支持版本**：资产跨引擎通用；与引擎版本无关。
- **最近维护**：持续更新的大型社区/工作室资产库；ToS 明确禁止未经许可的网页抓取，使用 API 需遵守 API ToS。
- **可直接利用模块**：晴天/黄昏/阴天/夜间 HDRI 天空；沥青、混凝土、草地、轮胎橡胶、金属、碳纤维等 PBR 贴图；可作赛道环境、天空盒、材质库。用于本项目 T-Cam 环境反射、湿地反射、夜间照明背景等。
- **对应源代码位置**：站点资产页/下载链接；仓库 `_sources` 未保存资产；API 索引 `https://api.polyhaven.com/assets`。
- **集成难度**：**低**。下载 → 导入 → 设置 HDR 强度/旋转与贴图 sRGB/法线/ORM 通道；注意分辨率与显存预算（8 GB VRAM 上 8K/16K 贴图需谨慎）。
- **潜在兼容性问题**：HDRI 文件体积大（8K EXR 可达数百 MB），会增加构建/显存占用；不同资产曝光/色温不一致，需要统一校准；CC0 虽无署名义务，仍建议记录来源与下载日期；ToS 禁止抓取但不限制资产本身使用。
- **独立素材授权限制**：无（CC0）；仅站点商标/示例图/文本不在 CC0 内，不得单独再分发。
- **实际价值**：**高**。可快速搭建高质感环境与材质，且许可最干净；只需控制分辨率以适配笔记本 8 GB 显存与磁盘预算。

## 8. 许可合规重点：LGPL 与 UE / Unity 的混合风险

1. **TUM 三个仓库（LGPL-3.0）不要直接并入 UE 工程**：Epic Content License Agreement 第 5(b) 条明确限制将 Licensed Content 与 GPL、LGPL（仅动态链接共享库例外）、CC BY-SA 代码/内容组合。若项目使用 UE 模板/引擎内容，再把 LGPL 数据/代码放进同一工程/发行包，存在违反 Epic 协议的实质风险（详见法务原文，非法律意见）。
2. **Unity 也对 LGPL 敏感**：LGPL 要求允许用户替换/重新链接库；纯数据（CSV/JSON）是否构成“库”有解释空间，但直接随游戏分发仍可能触发提供源代码/许可义务。建议把 TUM 仓库严格当作**离线研究与参考**；进入游戏的赛道/赛车线/策略数据应自行重建或使用许可更宽松的来源（MIT/CC0）。
3. **MIT/CC0 资产**（fastest-lap、f1-circuits、tevy.dev、Poly Haven）可商用，风险主要是保留版权声明（MIT）与真实赛道/商标问题；tevy.dev/Poly Haven 为 CC0，无需署名。
4. **真实赛道与赛事名称**：上海国际赛车场布局、F1 标识、车队/车手涂装均涉及第三方权利；原型阶段可参考，正式发行需原创赛道命名/造型或取得授权。

## 9. 对当前开发优先级的建议

| 优先级 | 资源 | 用法 |
| --- | --- | --- |
| P0 | tevy.dev Formula Car、Poly Haven | 低成本补齐原型车体（含 DRS 襟翼）与环境/材质，许可干净 |
| P0 | 当前项目原创程序化赛道 | 上海原型先用 TUM/f1-circuits 离线参考几何，自建样条/网格，不直接分发 LGPL 数据 |
| P1 | fastest-lap | 离线估算 2024 风格车辆的目标圈速/速度剖面，校验游戏内手感与幽灵车数据 |
| P2 | global_racetrajectory_optimization | 如需更专业的赛车线/速度曲线，仅离线生成后转成自有格式（注意 LGPL 输出数据的义务） |
| P3 | race-simulation | 后续赛季模式/轮胎策略再评估；当前不纳入 |
