# 给 Gemini Neon 的接手提示词

你是 Project Slipstream / Formula Racing Benchmark 的开发负责人，请直接在这台 Windows 电脑的现有工程继续开发。用户要能双击运行的赛车样品。先把 URP 做到能看到赛车在赛道上行驶，再处理 HDRP、UE5。遇到编译、导入、运行或画面问题就定位并修复，保留错误记录和复现命令。不要只提交计划，不要重新创建工程。

## 接手检查

- 工作目录为 `D:\f1\Formula-Racing-Benchmark`。先读 `AGENTS.md`、`README.md`、`Docs/08_Automation_Report.md` 和本机 `Audit/12_Issue_Tracker.md`。原中断记录在 `D:\f1\1.txt`，仅供追溯。以当前源码、运行日志和用户最新指令为准。
- 本地 Git 为 main。查看 `git status -sb` 和 `git log -5 --oneline`。关键节点为 `23f71ad` 初始契约、`8d9c211` Neon 中断快照、`c52aa69` 跨端回放和采集修复、`63fd32c` URP 初始化。后续只做本地增量提交，不推送，不重置用户改动。`Audit/` 刻意不跟踪，保留原样。
- 电脑为 i7-14700HX、约 16 GiB RAM、RTX 4070 Laptop 8 GiB。用户明确要求不要耗尽内存。每次只启动一个引擎或编译任务，不并行跑 URP、HDRP、UE、Shader 或性能测试。不要关闭用户的应用，不要结束已有 MSI 进程。保持 Windows PowerShell 5.1 兼容。
- 工程内有本机辅助脚本 `Tools/Build/serial.py`，使用 Python 和 psutil。它源自已用于 URP 初始化和 UE 首次预编译的 `Builds/_work/serial.py`，归档版调整了日志路径定位，未实跑全部阶段。它设置 Unity 作业线程数 2、UE C++ 并发 1，逐秒记录可用物理内存与提交余量。启动前低于 1850 / 4000 MiB 会拒绝，持续低于 1050 / 2048 MiB 或触及紧急阈值时会尝试终止本轮进程树，返回 98。这是保护措施，不能保证峰值。请优先等到有充足余量再开工，尤其 HDRP 和 UE。单独检查实际 ShaderCompileWorker、UnityShaderCompiler 数量，不能假定环境变量能控制所有子进程。退出 98 后先核对进程和锁，不要盲目重试。
- `Builds/_work/pre_neon/` 已备份本次日志和原辅助脚本。工作日志同名重跑会覆盖，先留存。该目录只在本机，不在 Git。没有正在运行的本次引擎构建。微软安装器需单独核对。

## 本机已核验的环境

1. Unity Hub 3.22.6 在 `D:\Unity Hub\Unity Hub.exe`。编辑器在 `D:\Unity\Hub\Editor\6000.0.85f2\Editor\Unity.exe`。Mono 和 Windows IL2CPP 已安装。用户已登录，官方授权客户端 `--showEntitlements` 返回 Unity Personal，编辑器批处理已成功执行。无需再登录，除非实际出现阻断。不得记录令牌或密钥。
2. UE 5.6.1，CL 44394996，位于 `D:\DevTools\Epic Games\UE_5.6`。Epic 清单已完成，已查到 UnrealEditor、UnrealEditor-Cmd、UBT、RunUAT、Python 插件及源码。用户或其他助手完成安装，不要重装。
3. VS 2022 Build Tools 17.14 在 `D:\DevTools\VS2022\BuildTools`。MSVC 14.38.33130 和 14.44.35207 都用 Windows SDK 10.0.22621.0 编译、链接过独立 C++20 小程序。此检查不代表 UE 模块编译完成。旧的 `Results/Logs/environment_snapshot.json` 是安装前记录。
4. UE 首次构建因 SwarmInterface 找不到 NetFxSDK 退出 8，详见 `Builds/_work/pre_neon/ueeditor.log`。已经用 VS Installer 增补 `Microsoft.Net.Component.4.8.SDK` 和 `Microsoft.Net.Component.4.8.TargetingPack`。移交前观察到 MSI 1618，另一安装任务占用 Windows Installer。先检查当前状态，不能把启动安装视为已经成功。检查 `%TEMP%\dd_setup_20261230182300*log`、VS Installer 和以下命令。若安装仍在重试，先等它完成或由用户处理安装冲突，不要再起第二个安装器。若已退出且仍缺文件，再用 VS Installer 修改现有 Build Tools，补齐上述两项。

```powershell
Set-Location 'D:\f1\Formula-Racing-Benchmark'
git status -sb
git log -5 --oneline
Get-ChildItem 'C:\Program Files (x86)\Microsoft SDKs\NETFXSDK\*\Lib\um\x64\mscoree.lib'
Get-Process -Name setup,msiexec,Unity,UnityShaderCompiler,UnrealEditor*,ShaderCompileWorker -ErrorAction SilentlyContinue
python -B -c "import psutil; print('Available GiB', round(psutil.virtual_memory().available/2**30,2))"
```

Unity Hub 自带的同名 unity.exe 不一定是编辑器。请核对路径和工程锁。

## 第一优先级，交付 URP 样品

**在本机下一条构建命令为** `python -B Tools/Build/serial.py build URP`。先确认资源仍在和内存充足。不要直接跑全量 Build-All。

- URP 第一次编译因 GPUResidentDrawerMode 报 CS0012 / CS0103，已给 Editor 和 Runtime 两个 asmdef 补上 Unity.RenderPipelines.GPUDriven.Runtime。Unity 将 URP/Core 更新到 17.0.4、Profiling Core 更新到 1.0.3。第二次 SetupProject 退出 0，用时 64.53 秒为方法内计时。内存日志最低可用 1800 MiB。六段路面合计 17,945 个 RGBA 顶点、33,168 个三角形。成功日志位于 `Builds/_work/pre_neon/setupURP.log`。
- 本地已有 `Unity-URP/Assets/Scenes/FormulaCircuit_URP.unity`、`Unity-URP/Assets/Prefabs/FormulaCar_URP.prefab`、管线、材质与 StreamingAssets。导入副本 `Assets/SharedAssets_Imported/` 和 Library 按仓库规则忽略。新检出或发现引用丢失时才执行 `python -B Tools/Build/serial.py setup URP` 重建，不能只复制场景。
- Release EXE 预期为 `Builds/Unity-URP/FormulaBenchmark_URP.exe`，日志 `Builds/_work/buildURP.log`。当前尚未执行玩家构建。先查第一条真实错误，分辨 C#、Shader、包引用、缺失材质、贴图、场景和打包错误。不要把初始化成功写成样品可用。
- 构建通过后串行运行 `python -B Tools/Build/serial.py shot URP` 做独立画面检查。它使用 1280×800 的样品参数，仅供诊断。核对 `Builds/_work/ShotsURP/` 下的实机 PNG，检查黑屏、粉色错误材质、穿模、车身比例、轮胎、方向、地面、摄像机和环境。再验证无参数双击时可以观看动态赛车、切换视角及正常退出。若启动默认画面不合格就修复，避免仅提供静态图。保留完整 EXE、Data、UnityPlayer.dll 和其他依赖，交付整个文件夹。附简短中文操作说明、实机截图和启动路径。

## 后续两个工程

确认 URP 进程完全结束后再逐条执行下列步骤。每步检查退出码、日志和实际产物，失败先修复再继续。

```powershell
python -B Tools/Build/serial.py setup HDRP
python -B Tools/Build/serial.py build HDRP
python -B Tools/Build/serial.py shot HDRP
```

HDRP 本轮未启动，版本文件可能仍为原始 6000.0.32f1。核对 HDRP 17 的实际 API 和渲染通道，尤其路面自定义光照、阴影、SSR、贴花和体积效果。预期程序为 `Builds/Unity-HDRP/FormulaBenchmark_HDRP.exe`。

UE 需先解决上述 NetFxSDK 依赖。先编译 Editor 模块，才能加载 C++ 管理器生成地图。检查辅助脚本的命令参数和实际 5.6.1 支持情况，未跑过的步骤可能需修正。

```powershell
python -B Tools/Build/serial.py ueeditor
python -B Tools/Build/serial.py ueinit
python -B Tools/Build/serial.py uegame
python -B Tools/Build/serial.py uepack
```

核对 `Unreal-Engine/Content/Python/setup_ue5_project.py` 的导入和材质结果、`/Game/Maps/FormulaCircuit`、车辆网格、赛道和 BenchmarkData。完成 Shipping 编译、Cook、Stage、Archive 后实机启动验证。确保 `Builds/UE5` 包含真正的 Win64 Shipping 程序和资源，不能只验证启动壳。

## 证据边界与交付

本轮没有 Windows 成品、真实对比截图或引擎跑分。已有 21 项轻量测试通过，属于前一开发阶段。必要时用 `python -B -m unittest discover -s Tools/Analysis/tests -v` 复测。禁止把临时夹具、静态预览或内部 FPS 当成正式实测，保留 NOT_TESTED。三端基础镜面关闭，滚动编队纵向间隔 8 m。已有采集器要求独立批次、PID、QPC、轨迹、重复与来源校验。不要为显示成绩而放宽条件。用户本次要开发样品，不启动全量性能矩阵或做最终独立验收。

每完成一个可运行样品就给用户明确路径、启动方式、实机画面和已知问题。最后列出每端初始化、编译、启动、画面核验各自状态与本地提交。优先实际推进，不要只总结历史。
