# 磁盘空间专项分析（Disk Analysis）

> 数据来源：`Results/Disk_Usage.csv` / `Results/Disk_Scan_Raw.json`（本机只读扫描，扫描耗时 101.2 s）。
> 扫描时间：2026-12-31T17:59:52+0800；扫描脚本：`Scripts/disk_scan.ps1` → `Scripts/disk_scan_core.py`。
> 所有体积为 **GiB（1024³ 字节）**。`逻辑` = 文件长度；`占用` = 簇对齐（4 KiB）后的实际分配，压缩/稀疏文件用 `GetCompressedFileSizeW` 修正。
> 本文件只做统计与建议，未删除、移动、压缩或卸载任何文件。

## 1. 统计口径与可靠性

| 项目 | 处理方式 |
| --- | --- |
| 重复计算 | 全量文件按 `(卷序列号, 文件索引)` 去重硬链接，本次扫描硬链接重复 = **0 字节** |
| 符号链接 / 目录联接 | 计为 `reparse_skipped` 且不遍历（NVIDIA 目录 14 个、Temp 48 个），避免重复累计目标 |
| 分区归属 | 每个路径只属于一个 `include_in_total=true` 条目；`*_Detail` 与 `*_Total_Reference` 行只做拆解参考，不计入合计 |
| 不可访问项 | 仅 `C:\ProgramData\NVIDIA Corporation\NvTelemetry`（2 个目录）和用户 Temp 内 152 个受保护目录被拒绝访问，均为系统目录，不影响引擎与工程统计 |
| 未纳入 | `D:\pagefile.sys`（28.59 GiB，系统保留）、`Analysis/DSF` 自身、个人软件/游戏/资料；因此本表是"开发相关占用"，不是全盘已用空间 |
| 不存在的项 | `Unity-URP/Temp`、`Unity-URP/obj`、`Unity-HDRP/Temp`、`Unity-HDRP/obj` 当前不存在（编辑器已关闭） |

**容量背景（实测）**：物理盘 YMTC YMSS2ED08D25MC 953.87 GiB NVMe；C: 300 GiB（剩余 24.77 GiB，使用 91.7%），D: 651.64 GiB（剩余 205.93 GiB，使用 68.4%）。当前开发占用主要位于 D:。

## 2. 总览

| 归类 | 逻辑 GiB | 实际占用 GiB | 占比 |
| --- | ---: | ---: | ---: |
| UE5（引擎 + Launcher/用户数据 + 工程 + 打包） | 34.43 | 34.93 | 40.7% |
| Unity 平台（两个编辑器 + Hub/用户数据） | 24.77 | 25.20 | 29.3% |
| Unity URP 工程 + 打包 | 1.90 | 1.95 | 2.2% |
| Unity HDRP 工程 + 打包 | 2.53 | 2.60 | 3.0% |
| 共享工程文件（SharedAssets/Tools/Docs/…） | 0.15 | 0.15 | 0.2% |
| 共享工具链（VS/MSVC、WinSDK、.NET、MinGW、安装包缓存） | 13.67 | 13.77 | 16.2% |
| 系统盘开发相关缓存（D3D/NVIDIA/Temp） | 7.12 | 7.02 | 8.4% |
| **合计（开发相关，不含 pagefile）** | **84.57** | **85.61** | **100%** |

### 2.1 UE5 明细（34.43 GiB）

| 子项 | 逻辑 GiB | 生命周期 |
| --- | ---: | --- |
| Engine\Binaries | 5.97 | 已安装引擎 |
| Engine\Plugins | 11.94 | 已安装引擎（含大量可选插件） |
| Engine\Source | 1.62 | 已安装引擎（源码，可选） |
| Engine\Content | 1.12 | 已安装引擎 |
| Engine\Intermediate | 2.12 | 可重新生成缓存 |
| Engine\DerivedDataCache（Compressed.ddp） | 1.32 | 可重新生成缓存 |
| Templates / Samples / Extras / 其他 Engine 子目录 | 1.67 | 模板与示例属可选 |
| Epic Games Launcher + ProgramData + 用户 AppData | 2.43 | 启动器与用户数据 |
| UE 工程（Content/Source/Binaries 约 0.29；Intermediate 3.95；Saved 1.49；DDC≈0） | 5.74 | 工程 + 构建缓存 |
| `Builds/UE5` 独立打包 | 0.50 | 独立游戏安装 |
| **合计** | **34.43** | |

引擎安装根目录本身（`D:\DevTools\Epic Games\UE_5.6`）= **25.76 GiB**。未安装调试符号、Android/iOS/Linux 平台支持，也未从源码编译引擎；这是它明显小于常见 50–100 GB 安装的原因。

### 2.2 Unity 明细

| 子项 | 逻辑 GiB | 备注 |
| --- | ---: | --- |
| `D:\Unity\Hub\Editor\6000.0.85f2`（工程实际使用版本） | 7.98 | PlaybackEngines 1.50；Resources 4.63；MonoBleedingEdge 0.66；Tools 0.41；il2cpp 0.10 |
| `C:\Program Files\Unity\Hub\Editor\6000.7.1f1` | 15.71 | 两个工程的 `ProjectVersion.txt` 均为 6000.0.85f2；此编辑器为额外版本，PlaybackEngines 6.88、Documentation 1.27、DotNetSdk 0.74 |
| Unity Hub + AppData（Roaming/Local/LocalLow） | 1.09 | Hub 本体 0.58 |
| URP 工程 `Assets`（含源码） | 0.11 | 工程真实资产体积 |
| URP `Library` | 1.62 | 必要导入缓存（删除后全量重导入） |
| URP 独立打包 `Builds/Unity-URP` | 0.17 | |
| HDRP 工程 + Library + 打包 | 2.53 | Library 2.23、Assets 0.10、打包 0.20 |

### 2.3 共享工具链与系统缓存

| 子项 | GiB | 说明 |
| --- | ---: | --- |
| VS 2022 Build Tools（含 MSVC） | 4.49 | UE5 C++ 编译必需 |
| `D:\DevTools\Installers` 安装包缓存 | 4.11 | 仅 4 个安装器文件，安装完成后属可选 |
| Windows SDK 10 | 3.44 | MSVC 链接必需 |
| .NET Runtime/SDK | 0.74 | |
| MinGW64 | 0.72 | 本项目未使用，可选 |
| VS Installer 共享组件 | 0.18 | |
| D3DSCache | 2.20 | 着色器缓存，可重新生成 |
| `AppData\Local\NVIDIA` | 1.91 | 用户着色器缓存/下载，可重新生成 |
| NVIDIA ProgramData / Program Files | 2.10 | 驱动组件与 FrameViewSDK |
| 用户 Temp | 0.91 | 可重新生成 |

## 3. 十类口径归类

| 类别 | GiB | 构成 |
| --- | ---: | --- |
| 1. 已安装引擎体积 | 49.45 | UE 25.76 + Unity 6000.0.85f2 7.98 + Unity 6000.7.1f1 15.71 |
| 2. 项目实际体积（不含可重建缓存） | 0.66 | UE 工程非缓存部分 ≈0.30 + URP 0.11 + HDRP 0.10 + 共享工程 0.15 |
| 3. 公共依赖 | 8.85 | VS 4.49 + WinSDK 3.44 + .NET 0.74 + VS Installer 组件 0.18（MinGW 0.72 另列为可选） |
| 4. 必要缓存 | 3.84 | URP Library 1.62 + HDRP Library 2.23（保留可显著缩短迭代；删除后可由引擎完整重建） |
| 5. 可重新生成缓存 | 14.06 | UE 工程 Intermediate 3.95 + Saved 1.49 + Engine Intermediate 2.12 + Engine DDC 1.32（合计 8.88）+ D3D/NVIDIA/Temp 5.02 + Unity 本地缓存 0.12 + Builds/_work 0.04（注：Saved 内含日志与本地状态，删除会丢日志/配置） |
| 6. 可选组件 | 23.58+ | 第二个 Unity 编辑器 15.71、安装器缓存 4.11、MinGW 0.72、UE Samples 0.60 + Templates 0.82 + Source 1.62；另加可裁剪的 UE 插件（MetaHuman 1.60、VirtualProduction 1.00、Experimental 2.78、FX 0.77 等，细项已含在 Engine\Plugins 11.94 内，不能重复相加） |
| 7. 独立游戏安装体积 | 0.87 | UE5 0.50 + URP 0.17 + HDRP 0.20 |
| 8. 正常开发稳定占用 | 84.57 | 当前三端并行 + 两套 Unity 编辑器 + 工具链 + 缓存 |
| 9. 构建期间峰值占用 | **UNKNOWN** | 本阶段没有在构建期间采样，不能用静态结果冒充峰值；现有 Intermediate/Saved 只是构建结束后的留存 |
| 10. 仅保留一个引擎后的独立占用 | 见下 | |

### 仅保留一个引擎的独立占用（含共享工程、工具链、系统缓存）

| 场景 | 逻辑 GiB | 相比当前 84.57 GiB 可减少 |
| --- | ---: | ---: |
| 仅 UE5（移除 Unity 两套编辑器、URP/HDRP 工程与打包） | **55.37** | 29.20 |
| 仅 Unity URP（移除 UE5 全栈、HDRP、未使用的 6000.7.1f1） | **31.91** | 52.66 |
| 仅 Unity URP 且不保留 MSVC/WinSDK/MinGW（Unity 自带工具链） | 23.08 | 61.49 |

> 仅统计表中路径；如果只做 Unity，`VS2022 BuildTools 4.49 + Windows SDK 3.44 + VS Installer 组件 0.18 + MinGW 0.72` 的 8.83 GiB 也可视为可选，但会失去 C++/UE 通用工具链。

## 4. 明确回答四个问题

### Q1. UE5 能否稳定控制在 100 GB 以内？
**能，按当前实测配置有充足余量。** UE5 全栈（引擎 25.76 + 启动器/用户数据 2.43 + 工程 5.74 + 打包 0.50）仅 **34.43 GiB**；即使加上全部共享工具链与系统缓存也只有 55.37 GiB。距 100 GiB 还有约 65.6 GiB 余量，可容纳后续更大的项目内容、DDC 与 Cook 产物。
风险条件：

- 若改用"从源码编译引擎"或额外安装 Android/iOS/Linux 平台、调试符号（PDB），体积会显著超过当前值（**尚未实测，不给出具体数字**）；
- 若同时保留多个 UE 版本，每个版本都按约 25 GiB 量级叠加；
- 构建/烘焙峰值未测量，长期运行前应预留至少数十 GiB 临时空间（同样未实测，仅为容量规划建议，不是实测值）。

### Q2. Unity URP 能节省多少磁盘空间？
- 与 UE5 全栈相比：Unity URP 全栈（活动编辑器 7.98 + Hub/用户 1.09 + 工程与打包 1.90）= **10.97 GiB**，比 UE5 的 34.43 GiB 少 **23.46 GiB（约 68%）**。
- 与当前"三端并行"状态相比：若只保留 Unity URP，可释放 **52.66 GiB**（84.57 → 31.91），其中最大单项是未使用的 Unity 6000.7.1f1 编辑器 **15.71 GiB**。
- 若仅清理明显冗余项（不动 URP 工程）：移除第二个 Unity 编辑器 15.71 + HDRP 工程 2.53 + 安装器缓存 4.11 + MinGW 0.72，可省约 **23.07 GiB**（仍保留 UE5 与 URP 两套方案）。

### Q3. 哪些资源可以选择性安装？
- **UE5**：`Samples`（0.60）、`Templates`（0.82，除 TP_VehicleAdv 等需要者外）、`Engine\Source`（1.62，仅在不做 C++ 调试时需要）、可选插件——MetaHuman 1.60、VirtualProduction 1.00、Experimental 2.78、FX 0.77、Animation 0.70、Media 0.48、Online 0.34、PCG 0.27、TextureGraph 0.25、Enterprise 0.28、Editor/Bridge/Developer/MovieScene/AI 合计约 0.71；以及额外的平台支持包、调试符号。注意 `Engine\Plugins` 总 11.94 GiB，细节行为独立统计，不能与总行相加。
- **Unity**：未使用的 6000.7.1f1 编辑器 **15.71**（其中 Documentation 1.27、DotNetSdk 0.74、PlaybackEngines 6.88 可继续拆分安装）；活动编辑器的 `PlaybackEngines` 1.50 若只需 Windows 可精简；Unity Hub 用户缓存约 1.09。
- **共享**：安装器缓存 4.11、MinGW 0.72、旧版本 UE 用户配置 `AppData\Local\UnrealEngine` 0.40。

### Q4. 哪些缓存即使删除也会重新生成？
- **UE5**：`Engine\DerivedDataCache`（1.32，单文件 Compressed.ddp）、`Engine\Intermediate`（2.12）、工程 `Intermediate`（3.95）、工程 `Saved`（1.49，删除会同时丢失日志/本地配置与缓存）、工程 `DerivedDataCache`；代价是下次启动/构建时重新编译着色器或重新 Cook。
- **Unity**：`Library`（URP 1.62、HDRP 2.23）删除后可由 `Assets` 与 `Packages` 完整重建，但首次导入耗时；`Logs`、`Temp`、`obj`、`AppData\Local\Unity`（0.12）、`LocalLow\Unity\Caches`；以及 `Builds\_work`（0.04，构建临时日志）。
- **系统/驱动**：`D3DSCache`（2.20）、`AppData\Local\NVIDIA`（1.91）、用户 Temp（0.91）会由系统/驱动按需重建。

> **结论**：可重建缓存合计约 17.90 GiB（纯可重建 14.06 + Unity Library 3.84）。它们不是"白占空间"，删掉只改变首次重建成本，不影响资产与源码；但按规范本报告不执行任何删除。

## 5. 建议（仅建议，未执行）

1. 若确定只保留 Unity URP：移除未使用的 6000.7.1f1 编辑器与 HDRP 工程是最划算的两项（预计 18.24 GiB，不含缓存）。
2. 若继续双引擎验证：保留现状 84.57 GiB 在 1 TB 盘上完全可行；C 盘仅剩 24.77 GiB（91.7% 已用），建议把新增缓存/安装目录放在 D 盘。
3. 不建议为"省空间"手工删除 `Intermediate`/`Library`：它们会重建，但会显著拉长下一次启动并可能影响 Neon 的测试节奏。
4. `D:\pagefile.sys` 为系统管理（当前 28.59 GiB），不要手工删除；本报告未计入开发占用。

## 6. 溯源

- 逐项数据：`Results/Disk_Usage.csv`（107 行，含 `path`、`include_in_total`、逻辑/占用/唯一字节、硬链接去重、reparse、错误与备注）
- 机器可读汇总：`Results/Disk_Scan_Raw.json`
- 硬件/磁盘剩余空间：`Results/Hardware.json`
- 扫描脚本：`Scripts/disk_scan.ps1`、`Scripts/disk_scan_core.py`

**未验证/限制**：构建峰值占用、删除缓存后的实际重建耗时、其他磁盘分区/个人数据占用均未测量；`Allocated` 对普通文件采用 4 KiB 簇对齐估算，仅压缩/稀疏文件调用系统 API 取精确值。
