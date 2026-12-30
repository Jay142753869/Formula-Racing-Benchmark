# Phase 0：实际执行环境审计报告

> 审计时间：2026-12-30  
> 审计方式：本机 PowerShell / CIM / `nvidia-smi` / 注册表 / 路径实测采集（全部为真实返回数据）

---

## 1. 实际运行设备与用户目标设备比对

经核验，**当前执行环境即为用户目标开发设备本身**（非云端或虚拟机），硬件完全一致：

| 项目 | 用户描述目标设备 | 本机实测检测结果 | 一致性 |
| :--- | :--- | :--- | :--- |
| 设备型号 | Lenovo Legion Y7000P IRX9 | `LENOVO 83DG` | 一致 |
| 操作系统 | Windows 11 | `Microsoft Windows 11 家庭版 中文版 10.0.26300 (Build 26300) 64-bit` | 一致 |
| CPU | Intel Core i7-14700HX (20C/28T) | `Intel(R) Core(TM) i7-14700HX` (20 Cores, 28 Logical Processors) | 一致 |
| GPU | NVIDIA GeForce RTX 4070 Laptop GPU 8GB | `NVIDIA GeForce RTX 4070 Laptop GPU` (8188 MiB, 140W TGP) | 一致 |
| GPU 驱动 | 未指定 | Driver `621.14` (WDDM `32.0.16.2114`), CUDA `13.5` | 已记录 |
| 系统内存 | 16GB DDR5-5600（单通道） | `16,944,848,896 Bytes` (~15.78 GiB) | 一致 |
| 显示屏 | 2560 × 1600 @ 165Hz | `2560 × 1600 @ 165Hz` | 一致 |
| C 盘可用空间 | ~39.7 GB | **48.57 GB 可用**（已用 251.44 GB） | 充裕于预期 |
| D 盘可用空间 | ~118.9 GB | **178.60 GB 可用**（已用 473.04 GB） | 充裕于预期 |
| 当前电源方案 | 未指定 | `平衡` (`381b4222-f694-41f0-9685-ff5bb260df2e`) | **基准前需切换高性能** |

---

## 2. 关键基线风险提示（实测发现）

1. **后台显存基线占用偏高**：实测空闲状态下 `nvidia-smi` 显示已占用 **`3367 ~ 3465 MiB / 8188 MiB`**（约 42% 显存），主要来自 `wallpaper64.exe`（Wallpaper Engine）、Chrome、Edge、微信、QQ、ChatGPT、Antigravity 等常驻进程。在 8GB 独立显存下，**正式跑分前必须暂停动态壁纸并关闭非必要浏览器/通讯软件**，否则 22 车复杂天气或 UE5 Lumen/HDRP 极易触发显存溢出至共享系统内存（Shared GPU Memory），造成严重卡顿失真。
2. **16GB 单通道内存约束**：宿主机总内存为 16GB，Unity Editor / UE5 Editor + IDE + 后台应用极易逼近内存上限并触发磁盘分页，这直接验证了本项目“编辑器内存占用”与“运行时内存 <= 8GB”指标的重要性。
3. **当前电源方案为“平衡”**：`Run-Benchmarks.ps1` 已内置电源方案检测与提示，正式采集需保持通电 + 高性能/野兽模式一致。

---

## 3. 已安装开发工具与游戏引擎状态

### 3.1 已就绪工具（可直接运行验证）

| 工具 / 组件 | 检测版本 / 路径 | 用途与验证状态 |
| :--- | :--- | :--- |
| **Git** | `2.50.1.windows.1` (`D:\Program Files\Git\cmd\git.exe`) | 版本管理，已验证可用 |
| **Python** | `3.10.11` (`C:\Users\Jay14\AppData\Local\Programs\Python\Python310\python.exe`) | 已预装 `numpy`, `PIL(Pillow)`, `matplotlib`, `scipy`, `pandas`, `psutil`, `yaml`, `jsonschema`，用于程序化资产生成、数据分析与绘图 |
| **NVIDIA FrameView SDK / PresentMon** | `1.9.12728.38614306` (`C:\Program Files\NVIDIA Corporation\FrameViewSDK\bin\PresentMon_x64.exe`) | **关键优势**：专业底层 ETW 帧时间采集器已安装，已验证 CLI 参数 |
| **NVIDIA-SMI** | `621.14` | GPU 温度、功耗、利用率与显存实时遥测，已验证可用 |
| **Windows SDK** | `10.1.22000.832` | Windows 底层头文件与桌面工具链 |
| **MinGW-W64 GCC/G++ & CMake** | `13.2.0` (`D:\mingw64\bin\`) | 辅助原生编译工具 |
| **Node.js / npm** | 已安装 (`D:\Program Files\nodejs\`) | 辅助脚本工具 |
| **Epic Games Launcher** | `1.3.150.0` (`C:\Program Files (x86)\Epic Games\`) | 已安装启动器，但 `LauncherInstalled.dat` 中 `InstallationList` 为空（尚未下载 UE5 引擎） |
| **.NET Runtime** | 5.0 / 6.0 / 7.0 / 8.0 / 10.0 | 仅运行库，未安装 `.NET SDK` |

### 3.2 当前缺失组件（阻塞实时引擎编译与跑分）

| 缺失组件 | 阻塞影响 | 预计占用磁盘 | 需要用户介入原因（遵循工作原则第 13 条） |
| :--- | :--- | :--- | :--- |
| **Unity Hub + Unity 6 LTS Editor** (`6000.0 LTS` / `6000.3 LTS` / `6000.7 LTS`) | 阻塞 `Unity-URP` 与 `Unity-HDRP` 的命令行编译、场景烘焙与 Release 打包 | ~12–16 GB（建议装在 D 盘） | 需用户登录 Unity 账号并激活 Personal/Pro 许可证、接受服务协议 |
| **Unreal Engine 5** (`5.5` / `5.6` / `5.7` 稳定版) | 阻塞 `Unreal-Engine` 工程的 Python Headless 导入、Shader 编译与 `RunUAT` 打包 | ~45–60 GB（建议装在 D 盘） | 需通过 Epic Games Launcher 登录账号并接受 EULA 协议 |
| **Visual Studio 2022 + MSVC C++ 工具链**（`使用 C++ 的桌面开发`、`使用 C++ 的游戏开发`） | 阻塞 UE5 C++ 模块编译（以及 Unity IL2CPP 构建） | ~12–15 GB（可设缓存至 D 盘） | 大型 IDE/工具链安装需管理员权限与许可确认（当前 `C:\Program Files (x86)\Microsoft Visual Studio\2022` 为空目录，`vswhere` 无输出） |
| **Blender**（可选） | 非阻塞：已使用纯 Python (`numpy`+`PIL`+`scipy`) 完成高质量 `.obj`/`.mtl`/`.glb` 与 PBR 纹理生成，并提供可选 Blender `.fbx` 转换脚本 | ~1.2 GB | 可选安装 |

---

## 4. 磁盘空间规划建议（D 盘当前剩余 178.60 GB）

D 盘剩余 **178.60 GB** 足以分阶段容纳全部三个引擎与测试产物，推荐安装顺序（遵循工作原则，先轻后重）：

1. **第一阶段（Unity URP + HDRP）**：安装 Unity Hub 与单个 Unity 6 LTS Editor（约 14 GB）+ 两个工程 Library 缓存与打包产物（约 10 GB）→ 合计约 **24 GB**。
2. **第二阶段（Unreal Engine 5）**：安装 VS 2022 Build Tools/Community C++ 工作负载（约 14 GB）+ UE 5.6/5.7（安装时可取消勾选 Android/iOS/Linux/调试符号以将体积从 ~55 GB 压至 ~26 GB）+ DDC 与打包产物（约 15 GB）→ 合计约 **55 GB**。
3. **总占用估算**：~80 GB，D 盘仍保留近 **100 GB** 安全余量；C 盘（48.57 GB 可用）应尽量避免存放 Unity/UE 引擎本体及 DerivedDataCache（可通过环境变量 `UE-LocalDataCachePath=D:\UE_DDC` 迁移至 D 盘）。
