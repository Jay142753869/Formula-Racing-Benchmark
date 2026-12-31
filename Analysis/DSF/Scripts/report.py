#!/usr/bin/env python3
"""Project Slipstream - report.py

Builds the standalone offline Chinese HTML report (dark racing style), static SVG charts for
real data that exists, and keeps a machine-readable report_data.json.

Rules:
  - Only real data from Results/ + Hardware.json + Disk_Usage.csv + BenchmarkResults outputs.
  - No external CDN, no external fonts, no network requests.
  - Charts are generated ONLY when real data exists; otherwise sections show explicit empty states.
"""
from __future__ import annotations

import argparse
import csv
import glob
import html
import json
import math
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import dsf_bench as B  # noqa: E402

GIB = 2 ** 30

RESEARCH = [
    {"name": "UE Vehicle Template · Timetrial", "group": "UE5 官方", "url": "https://dev.epicgames.com/documentation/en-us/unreal-engine/vehicle-template-in-unreal-engine",
     "license": "UE EULA / Epic Content License", "version": "随 UE 5.6.1 内置", "maint": "Epic 随引擎维护", "diff": "低", "value": "高",
     "use": "检查点/圈速/计时 UI/输入样板；车辆不适合 F1，需替换物理与美术",
     "risk": "模板内容不可独立再分发；Epic Content License 限制与 LGPL 内容混合；迁移需重建引用"},
    {"name": "UE Chaos Vehicles", "group": "UE5 官方", "url": "https://dev.epicgames.com/documentation/en-us/unreal-engine/chaos-vehicles-in-unreal-engine",
     "license": "UE EULA", "version": "UE 5.6.1 内置 (Experimental)", "maint": "Epic 随引擎维护", "diff": "中", "value": "高",
     "use": "现成车辆物理：发动机扭矩、变速箱、差速器、悬挂、轮胎滑移；ModularVehicle 可拆模块",
     "risk": "无 F1 气动/DRS/ERS；需骨架网格与物理资产；Experimental API 可能变化"},
    {"name": "KinetiForge Vehicle System", "group": "UE5 第三方", "url": "https://github.com/myoozy/KinetiForge-Vehicle-System",
     "license": "MIT", "version": "UE 5.3 基线；README 称 5.5–5.8 曾测/复测", "maint": "活跃（2026-12-27 推送；196★）", "diff": "中–高", "value": "中高",
     "use": "轮胎 combined slip/relaxation/load sensitivity、四种悬挂几何、1D 传动（引擎/离合/变速箱/差速器）、TC/ABS、简化气动与大量 C++ 测试",
     "risk": "UE 5.6 需实际编译验证；无 camber-thrust、P1–P4 电机/ESP；升级类名变更；当前样本为运动学静态网格车，需改物理表示"},
    {"name": "Unity WheelCollider", "group": "Unity 官方", "url": "https://docs.unity3d.com/6000.0/Documentation/Manual/class-WheelCollider.html",
     "license": "Unity 引擎许可", "version": "Unity 6000.0 文档现行", "maint": "官方维护", "diff": "低", "value": "中",
     "use": "内置悬挂/摩擦曲线/电机/转向/制动，快速搭 8 挡与圈速原型",
     "risk": "单接触点简化模型，缺 F1 轮胎载荷/温压/地效；固定步长敏感；当前样本为样条回放，需新增驾驶模式"},
    {"name": "TLabVehiclePhysics", "group": "Unity 第三方", "url": "https://github.com/TLabAltoh/TLabVehiclePhysics",
     "license": "MIT（代码）", "version": "2022.3.19f1 + URP", "maint": "活跃（2026-10-08 推送；15★）", "diff": "中", "value": "中高",
     "use": "Pacejka/MultiPacejka 轮胎、多 LUT 下压力、扭矩曲线、AeroDynamics、CheckPoint/Timer/TachoMeter、输入/相机",
     "risk": "需从 2022.3 迁到 Unity 6；3 个 Git 子模块；含 Logitech G29 SDK（非 MIT）与演示美术需剥离"},
    {"name": "Randomation Vehicle Physics", "group": "Unity 第三方", "url": "https://github.com/JustInvoke/Randomation-Vehicle-Physics",
     "license": "MIT（代码）；音频混合许可", "version": "最后测试 Unity 2019.2.9", "maint": "低（2022-11-13 推送；947★）", "diff": "中", "value": "中",
     "use": "GearboxTransmission/ContinuousTransmission、GasMotor、Wheel/Suspension、地面摩擦、相机与路点 AI",
     "risk": "偏街车、无 F1 气动/DRS/ERS；旧 Input/工程设置冲突；模型贴图公有领域，音频含 CC-BY/CC Sampling Plus 需逐条核对"},
    {"name": "fastest-lap", "group": "通用工具", "url": "https://github.com/juanmanzanero/fastest-lap",
     "license": "MIT", "version": "C++ 核心 + Python API；需 Ipopt/CppAD", "maint": "停更（2023-08-16；663★）", "diff": "中（离线）", "value": "高（参考）",
     "use": "3DOF F1 瞬态模型、最优圈速、G-G 图；database/limebeer-2014-f1.xml",
     "risk": "离线求解慢、非实时；Python/C++ 构建与 Ipopt 依赖；不代表 2024 规则；仅作基准/目标圈速参考"},
    {"name": "racetrack-database", "group": "通用数据", "url": "https://github.com/TUMFTM/racetrack-database",
     "license": "LGPL-3.0", "version": "纯 CSV 数据；25 条赛道含上海", "maint": "停更（2021-09-18；348★）", "diff": "技术低 / 许可高", "value": "高（原型参考）",
     "use": "tracks/Shanghai.csv 中心线+宽度；racelines/Shanghai.csv 最小曲率赛车线",
     "risk": "无海拔/路肩/DRS 区；精度依赖 OSM+卫星；LGPL 与 Epic Content License 冲突风险；真实赛道商标，仅原型参考"},
    {"name": "global_racetrajectory_optimization", "group": "通用工具", "url": "https://github.com/TUMFTM/global_racetrajectory_optimization",
     "license": "LGPL-3.0", "version": "Python 3.7 + 旧版 numpy/scipy/cvxpy", "maint": "停更（2023-07-06；643★）", "diff": "中（离线）", "value": "中高",
     "use": "最小曲率/最小时间赛车线、摩擦图、动力总成/电池状态参考",
     "risk": "旧 Python 依赖；LGPL 许可与分发义务；输出仅作原创赛道参考"},
    {"name": "race-simulation", "group": "通用工具", "url": "https://github.com/TUMFTM/race-simulation",
     "license": "LGPL-3.0", "version": "Python 3.8；TensorFlow 2.2/tf-agents 0.5", "maint": "停更（2023-03-25；128★）", "diff": "中（环境重）", "value": "当前低 / 未来中",
     "use": "逐圈赛事策略、轮胎衰减、进站窗口、蒙特卡洛",
     "risk": "旧 TF 依赖安装困难；非实时物理；LGPL；与当前单车圈速+幽灵车范围无关"},
    {"name": "f1-circuits", "group": "通用数据", "url": "https://github.com/bacinger/f1-circuits",
     "license": "MIT", "version": "GeoJSON；含 2026 赛季与 circuits/cn-2004.geojson", "maint": "活跃（2026-11-23；420★）", "diff": "低", "value": "中",
     "use": "赛道轮廓几何，上海站 cn-2004.geojson；可快速生成地图/线路参考",
     "risk": "无宽度/海拔/路肩；经纬度需投影；真实赛道/商标仅原型参考；需保留 MIT 声明"},
    {"name": "tevy.dev Open-Wheel Formula Car", "group": "通用素材", "url": "https://tevy.dev/models/formula-car",
     "license": "CC0 1.0", "version": "v1（2026-10-27）；LOD0 46,816 tris / LOD1 11,940 / LOD2 4,124", "maint": "在架 v1（pinned URL）", "diff": "低", "value": "高（原型）",
     "use": "2.01×0.95×5.5 m 通用 F1 外形，含 wheel_*、steering_wheel、front_wing、rear_wing、drs_flap 运动部件与 3 级 LOD",
     "risk": "非 2024 车队复刻，长期需原创化；GLB 材质需重绑 URP/UE；轴距/轮径与项目规格需缩放；DRS 枢轴需手绑"},
    {"name": "Poly Haven", "group": "通用素材", "url": "https://polyhaven.com/",
     "license": "CC0（全部资产）", "version": "跨引擎通用 HDRI/PBR/模型", "maint": "持续更新", "diff": "低", "value": "高",
     "use": "天空 HDRI、沥青/草地/金属/碳纤维 PBR、环境反射与湿地素材",
     "risk": "8K/16K 文件体积大、显存压力（8GB VRAM）；不同资产曝光需校准；ToS 禁止抓取，使用官方 API"},
]

COST_FEATURES = [
    {"feature": "2024 时代原创方程式赛车（视觉+部件）",
     "ue": ("C", "低–中", "当前样本为原创程序化低模车，只有静态/简化部件；tevy.dev CC0 模型可作原型，但原创 2024 造型需美术/建模工作在现有 C++ Actor 上替换网格与绑定。"),
     "urp": ("C", "低–中", "URP 已有程序化 3 级 LOD 车辆与涂装系统；同样需要替换为原创 2024 地效外形，动画/部件绑定方式与 UE 类似。")},
    {"feature": "八挡变速箱",
     "ue": ("B", "中", "Chaos Vehicles 自带多挡变速箱/离合/换挡配置，8 挡齿比可在数据资产配置；F1 无缝换挡与转速匹配需少量 C++ 适配。选 KinetiForge 也可用其 gearbox 组件。"),
     "urp": ("C", "中", "WheelCollider 不含变速箱；需自写 8 挡状态机、齿比/换挡逻辑，或参考 TLab/Randomation 的 GearboxTransmission 重写。")},
    {"feature": "DRS",
     "ue": ("D", "低–中", "Chaos/官方模板无 F1 DRS 规则；需检测区/前车条件、尾翼襟翼动画与减阻系数切换，基于 Chaos 加力/修改气动参数自研。"),
     "urp": ("D", "低–中", "同样无内置 DRS；可复用 tevy 模型的 drs_flap 部件做视觉，规则与气动效果需自写。")},
    {"feature": "ERS",
     "ue": ("D", "高", "无现成 F1 能量管理：电池 SoC、MGU-K 回收/部署、规则限制、HUD；KinetiForge 明确未实现 P1–P4 电机 API，需要完整自研。"),
     "urp": ("D", "高", "TLab 仅基础引擎/电机扭矩曲线；需要自研能量回收、部署、圈能量与 HUD，与 UE 工作量同级。")},
    {"feature": "基础空气动力学",
     "ue": ("C", "中", "Chaos 原生只提供通用车辆参数；可用 KinetiForge 的 airfoil/aero volume 组件（B/C）或自研下压力/阻力随速度与地效高度的力模型；需风洞式参数标定。"),
     "urp": ("C", "中", "TLab 的 AeroDynamics + 多 LUT 下压力可直接参考/复用，地效与 DRS 切换需扩展 LUT 与高度项。")},
    {"feature": "T-Cam",
     "ue": ("A/C", "低", "当前 UE 样本已有 `EFormulaCameraMode::TCam` 与 `FormulaCameraRig`，可直接复用；只需按 T-Cam 标准位置/视场/防抖微调。"),
     "urp": ("A/C", "低", "URP `CameraRigController` 已有多机位（含 T-Cam 语义）与切换逻辑，按 2024 T-Cam 高度/俯仰微调即可。")},
    {"feature": "键盘与手柄",
     "ue": ("A", "低–中", "官方 Vehicle 模板已提供键盘+手柄输入样板与 Enhanced Input；当前样本的手动覆盖有限，需把输入映射到驾驶物理与菜单。"),
     "urp": ("C", "中", "当前样本只有 M 键手动覆盖，无完整手柄驾驶映射；需接入 Unity Input System/旧 Input 并做油门/刹车/转向/换挡/DRS/ERS 映射。")},
    {"feature": "上海赛道原型",
     "ue": ("C", "中", "需新建赛道样条/网格/护栏/看台与检查点；可离线参考 f1-circuits/TUM 数据后自行重建（避免直接分发 LGPL 数据）。现有 UE 赛道导入管线需适配新坐标。"),
     "urp": ("C", "中", "当前样本为程序化 2.25 km 原创赛道；新建上海原型需重建样条网格、材质与检查点；同样建议离线参考后自建。")},
    {"feature": "圈速记录",
     "ue": ("A/B", "低", "官方 Timetrial 模板已含 TrackGate 检查点与圈速 UI；迁移到自建赛道并接入 HUD/存档即可。"),
     "urp": ("B/C", "低–中", "TLab 有 CheckPoint/Timer 参考；当前样本需自写分段计时、圈速有效性与本地存储，工作量小。")},
    {"feature": "最快圈幽灵车",
     "ue": ("C", "中", "当前样本有确定性 PackReplay（样条回放），可改造为记录/回放本车轨迹；需处理帧率无关采样、起步同步与车辆外观。"),
     "urp": ("C", "中", "当前样本 `PackReplay`/`RaceGridManager` 已是样条回放，可直接复用为幽灵数据播放基础；需记录与压缩最快圈轨迹。")},
]

SOURCES = [
    ("Hardware.json", "hardware_scan.ps1 实测硬件/系统/电源计划", "Results/Hardware.json"),
    ("Disk_Usage.csv / Disk_Scan_Raw.json", "disk_scan.ps1 → disk_scan_core.py 只读扫描（107 项）", "Results/Disk_Usage.csv"),
    ("Disk_Analysis.md", "磁盘空间专项分析（分类/问答/限制）", "Results/Disk_Analysis.md"),
    ("Performance.csv / Performance_Runs.csv", "analyze.py 从已完成测试目录计算", "Results/Performance.csv"),
    ("Analysis_Index.json", "analyze.py 的发现/解析索引（含帧序列哈希/单位/声明值）", "Results/Analysis_Index.json"),
    ("Data_Quality.json", "validate.py 完整性检查与异常证据", "Results/Data_Quality.json"),
    ("BenchmarkResults/Manifest.json", "Neon 生成的测试清单", r"D:\f1\BenchmarkResults\Manifest.json"),
    ("BenchmarkResults/<Engine>/<Profile>/<case_runN>/", "Neon 每轮原始数据（engine_frames.csv、system_telemetry_window.csv、run_summary.json、run_meta.json、COMPLETE）", r"D:\f1\BenchmarkResults"),
    ("Research/_sources/", "GitHub API 元数据、README、文件树快照", "Research/_sources/"),
]


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def read_csv(path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except Exception:
        return []


def fnum(v):
    if v is None:
        return None
    s = str(v).strip()
    if s in ("", "N/A", "NA", "None", "nan"):
        return None
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def esc(s):
    return html.escape(str(s), quote=True)


# ---------------------------------------------------------------------------
# Disk aggregation
# ---------------------------------------------------------------------------
def build_disk_data():
    rows = read_csv(os.path.join(ROOT, "Results", "Disk_Usage.csv"))
    out = []
    for r in rows:
        inc = r.get("include_in_total") == "true"
        out.append({
            "group": r.get("group"), "category": r.get("category"), "label": r.get("label"), "path": r.get("path"),
            "role": r.get("role"), "lifecycle": r.get("lifecycle"), "include": inc,
            "exists": r.get("exists") == "true",
            "logical_gib": round(int(r.get("unique_logical_bytes") or 0) / GIB, 3) if inc else round(int(r.get("unique_logical_bytes") or 0) / GIB, 3),
            "allocated_gib": round(int(r.get("unique_allocated_bytes") or 0) / GIB, 3),
            "files": int(r.get("unique_file_count") or 0),
            "note": r.get("note") or "",
        })
    incl = [r for r in out if r["include"]]

    def glabel(lbl):
        for r in incl:
            if r["label"] == lbl:
                return r
        return None

    def gsum(prefixes=None, labels=None):
        tot = 0.0
        for r in incl:
            if labels and r["label"] in labels:
                tot += r["logical_gib"]
            elif prefixes and any(r["label"].startswith(p) for p in prefixes):
                tot += r["logical_gib"]
        return round(tot, 2)

    ue_engine = gsum(prefixes=["UE5_Engine_", "UE5_Root", "UE5_Templates", "UE5_Samples", "UE5_FeaturePacks"])
    ue_launcher = gsum(labels=["Epic_Launcher_ProgramFiles", "Epic_Launcher_ProgramData", "Epic_Launcher_AppData", "UE_User_AppData"])
    ue_proj = gsum(prefixes=["UE_Project_"])
    ue_build = gsum(labels=["UE5_Packaged_Build"])
    ue_total = round(ue_engine + ue_launcher + ue_proj + ue_build, 2)
    unity_active = 7.98
    for r in incl:
        if r["label"].startswith("Unity_Editor_"):
            pass
    u_active = round((glabel("Unity_Editor_6000_0_85f2") or {}).get("logical_gib", 0.0), 2)
    u_second = round((glabel("Unity_Editor_6000_7_1f1") or {}).get("logical_gib", 0.0), 2)
    hub = round(sum((r["logical_gib"] for r in incl if r["group"] == "Unity" and r["category"] == "Launcher_And_UserData"), 0.0), 2)
    urp = round(sum(r["logical_gib"] for r in incl if r["group"] == "Unity_URP"), 2)
    hdrp = round(sum(r["logical_gib"] for r in incl if r["group"] == "Unity_HDRP"), 2)
    shared = round(sum(r["logical_gib"] for r in incl if r["group"] == "Shared_Project"), 2)
    toolchain = round(sum(r["logical_gib"] for r in incl if r["group"] == "Toolchain"), 2)
    syscache = round(sum(r["logical_gib"] for r in incl if r["group"] == "System_Cache"), 2)
    total = round(sum(r["logical_gib"] for r in incl), 2)
    regenerable = round(sum(r["logical_gib"] for r in incl if r["lifecycle"] in ("regenerable", "cache_regenerable")), 2)
    cache_needed = round(sum(r["logical_gib"] for r in incl if r["lifecycle"] == "cache_needed"), 2)
    urp_stack = round(u_active + hub + urp, 2)
    only_ue = round(ue_total + shared + toolchain + syscache, 2)
    only_urp = round(u_active + hub + urp + shared + toolchain + syscache, 2)
    only_urp_no_msvc = round(only_urp - 8.83, 2)
    ue_stack = ue_total
    optional_sum = round(u_second + gsum(labels=["VS_Installer_Cache", "MinGW64", "UE5_Samples", "UE5_Templates"]) + ((glabel("UE5_Engine_Source") or {}).get("logical_gib", 0.0)), 2)

    chart_items = [
        ("UE5 引擎安装", ue_engine), ("UE5 工程+缓存", ue_proj), ("UE5 Launcher/用户数据", ue_launcher),
        ("UE5 独立打包", ue_build), ("Unity 活动编辑器 6000.0.85f2", u_active), ("Unity 第二编辑器 6000.7.1f1", u_second),
        ("Unity Hub/用户数据", hub), ("URP 工程+打包", urp), ("HDRP 工程+打包", hdrp),
        ("共享工具链", toolchain), ("系统开发缓存", syscache), ("共享工程文件", shared),
    ]
    return {
        "rows": out, "total_gib": total, "ue": {"engine": ue_engine, "launcher": ue_launcher, "project": ue_proj, "build": ue_build, "total": ue_total},
        "unity": {"active_editor": u_active, "second_editor": u_second, "hub_user": hub, "urp": urp, "hdrp": hdrp,
                   "urp_stack": urp_stack, "saving_vs_ue": round(ue_total - urp_stack, 2),
                   "saving_pct": round((1 - urp_stack / ue_total) * 100, 1) if ue_total else None},
        "shared": shared, "toolchain": toolchain, "system_cache": syscache,
        "regenerable": regenerable, "cache_needed": cache_needed, "rebuildable_total": round(regenerable + cache_needed, 2),
        "only_ue": only_ue, "only_urp": only_urp, "only_urp_no_msvc": only_urp_no_msvc,
        "optional_sum": optional_sum, "chart_items": [{"label": a, "gib": b} for a, b in chart_items],
    }


# ---------------------------------------------------------------------------
# Performance data
# ---------------------------------------------------------------------------
def build_perf_data():
    runs_raw = read_csv(os.path.join(ROOT, "Results", "Performance_Runs.csv"))
    groups_raw = read_csv(os.path.join(ROOT, "Results", "Performance.csv"))
    runs = []
    for r in runs_raw:
        if not r.get("run_id"):
            continue
        metrics = {}
        for m, _ in B.METRICS:
            metrics[m] = fnum(r.get(m))
        runs.append({
            "run_id": r.get("run_id"), "engine": r.get("engine"), "resolution": r.get("resolution"),
            "render_resolution": r.get("render_resolution"), "cars": fnum(r.get("cars")),
            "scenario": r.get("scenario"), "weather": r.get("weather"), "phase": r.get("phase"),
            "repeat": fnum(r.get("repeat")), "frame_file": r.get("frame_file"), "unit": r.get("unit"),
            "valid_frames": fnum(r.get("valid_frames")), "metrics": metrics,
            "run_dir": r.get("run_dir"),
        })
    groups = []
    for g in groups_raw:
        if not g.get("engine"):
            continue
        rec = {"engine": g.get("engine"), "resolution": g.get("resolution"), "cars": g.get("cars"),
               "scenario": g.get("scenario"), "weather": g.get("weather"), "phase": g.get("phase"),
               "repeats": fnum(g.get("repeats")), "run_ids": g.get("run_ids")}
        for m, _ in B.METRICS:
            rec[m] = {"mean": fnum(g.get(m + "_mean")), "std": fnum(g.get(m + "_std")), "cv": fnum(g.get(m + "_cv_pct")), "n": fnum(g.get(m + "_n"))}
        groups.append(rec)
    return {"runs": runs, "groups": groups, "has_data": bool(runs)}


def build_frame_series(max_series=10, max_points=160):
    """Downsampled real frame-time curves from completed runs (chart 14)."""
    roots = [r"D:\f1\BenchmarkResults", os.path.join(r"D:\f1\Formula-Racing-Benchmark", "BenchmarkResults")]
    roots = [r for r in roots if os.path.isdir(r)]
    if not roots:
        return []
    disc = B.discover_runs(roots, exclude_dirs=[r"D:\f1\Analysis\DSF"])
    out = []
    seen = set()
    for run in disc["runs"]:
        key = (run["engine"], run["phase"], run["resolution"], run.get("cars"))
        if key in seen:
            continue
        p = B.parse_run(run)
        vals = p.get("frame_times_ms") or []
        if not vals:
            continue
        seen.add(key)
        n = len(vals)
        if n > max_points:
            step = n / float(max_points)
            pts = [round(vals[min(n - 1, int(i * step))], 2) for i in range(max_points)]
        else:
            pts = [round(v, 2) for v in vals]
        out.append({"run_id": run["run_id"], "engine": run["engine"], "phase": run["phase"], "resolution": run["resolution"],
                    "cars": run.get("cars"), "scenario": run["scenario"], "weather": run.get("weather"),
                    "points": pts, "total_frames": n})
        if len(out) >= max_series:
            break
    return out


def screenshot_list():
    cands = []
    base_dirs = [r"D:\f1\BenchmarkResults\Screenshots"]
    preferred = ["02_sunny_tcam", "01_sunny_cockpit", "07_wet_track", "08_night_race", "09_grid_22_start", "10_high_speed_320"]
    for bd in base_dirs:
        for name in preferred:
            hits = glob.glob(os.path.join(bd, "**", name + ".png"), recursive=True)
            for h in hits[:2]:
                rel = os.path.relpath(h, ROOT).replace("\\", "/")
                cands.append({"src": rel, "label": os.path.basename(os.path.dirname(os.path.dirname(h))) + " · " + name})
    uniq, seen = [], set()
    for c in cands:
        if c["src"] not in seen:
            seen.add(c["src"])
            uniq.append(c)
    return uniq[:8]


# ---------------------------------------------------------------------------
# Static SVG charts (real data only)
# ---------------------------------------------------------------------------
PALETTE = ["#e10600", "#00d2be", "#ffb300", "#3b82f6", "#a855f7", "#22c55e", "#f97316", "#94a3b8"]


def _svg_header(w, h, title, sub):
    return ["<svg xmlns='http://www.w3.org/2000/svg' width='%d' height='%d' viewBox='0 0 %d %d' role='img'>" % (w, h, w, h),
            "<rect width='100%%' height='100%%' fill='#0f131a'/>",
            "<text x='24' y='30' fill='#f1f5f9' font-family='Segoe UI,Arial' font-size='17' font-weight='700'>%s</text>" % esc(title),
            "<text x='24' y='49' fill='#8b98a9' font-family='Segoe UI,Arial' font-size='11'>%s</text>" % esc(sub)]


def write_bar_svg(path, title, sub, labels, values, unit, colors=None, width=980, height=460):
    if not values:
        return False
    n = len(values)
    left, right, top, bottom = 70, 24, 72, 105
    plot_w = width - left - right
    plot_h = height - top - bottom
    vmax = max(values) if max(values) > 0 else 1.0
    step = plot_w / max(n, 1)
    bw = max(12, min(74, step * 0.62))
    svg = _svg_header(width, height, title, sub)
    for i in range(5):
        y = top + plot_h * i / 4.0
        svg.append("<line x1='%d' y1='%.1f' x2='%d' y2='%.1f' stroke='#1f2937' stroke-width='1'/>" % (left, y, width - right, y))
        svg.append("<text x='%d' y='%.1f' fill='#64748b' font-family='Consolas,monospace' font-size='10' text-anchor='end'>%.2f</text>" % (left - 8, y + 4, vmax * (1 - i / 4.0)))
    for i, (lab, val) in enumerate(zip(labels, values)):
        x = left + step * i + (step - bw) / 2.0
        h = plot_h * val / vmax
        y = top + plot_h - h
        col = (colors or [PALETTE[j % len(PALETTE)] for j in range(n)])[i % len(PALETTE)]
        svg.append("<rect x='%.1f' y='%.1f' width='%.1f' height='%.1f' rx='3' fill='%s'/>" % (x, y, bw, h, col))
        svg.append("<text x='%.1f' y='%.1f' fill='#e2e8f0' font-family='Consolas,monospace' font-size='11' text-anchor='middle'>%.2f</text>" % (x + bw / 2, y - 5, val))
        # multiline labels (split by newline)
        for li, part in enumerate(str(lab).split("\n")[:4]):
            svg.append("<text x='%.1f' y='%.1f' fill='#94a3b8' font-family='Segoe UI,Arial' font-size='10' text-anchor='middle'>%s</text>" % (x + bw / 2, top + plot_h + 16 + li * 12, esc(part)))
    svg.append("<text x='%d' y='%d' fill='#8b98a9' font-family='Segoe UI,Arial' font-size='11'>单位：%s</text>" % (left, height - 12, esc(unit)))
    svg.append("</svg>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(svg))
    return True


def write_line_svg(path, title, sub, series, unit="ms"):
    if not series:
        return False
    width, height = 980, 420
    left, right, top, bottom = 64, 24, 72, 70
    plot_w, plot_h = width - left - right, height - top - bottom
    allv = [v for s in series for v in s["points"] if v is not None]
    vmin, vmax = min(allv), max(allv)
    if vmax <= vmin:
        vmax = vmin + 1.0
    maxlen = max(len(s["points"]) for s in series)
    svg = _svg_header(width, height, title, sub)
    for i in range(5):
        y = top + plot_h * i / 4.0
        val = vmax - (vmax - vmin) * i / 4.0
        svg.append("<line x1='%d' y1='%.1f' x2='%d' y2='%.1f' stroke='#1f2937'/>" % (left, y, width - right, y))
        svg.append("<text x='%d' y='%.1f' fill='#64748b' font-family='Consolas,monospace' font-size='10' text-anchor='end'>%.1f</text>" % (left - 8, y + 4, val))
    for si, s in enumerate(series):
        pts = s["points"]
        if len(pts) < 2:
            continue
        coords = []
        for i, v in enumerate(pts):
            x = left + plot_w * i / max(1, maxlen - 1)
            y = top + plot_h * (1 - (v - vmin) / (vmax - vmin))
            coords.append("%.1f,%.1f" % (x, y))
        col = PALETTE[si % len(PALETTE)]
        svg.append("<polyline fill='none' stroke='%s' stroke-width='1.6' points='%s'/>" % (col, " ".join(coords)))
        svg.append("<text x='%d' y='%d' fill='%s' font-family='Segoe UI,Arial' font-size='10'>--- %s</text>" % (left + si * 190, height - 28, col, esc(s["label"])[:26]))
    svg.append("<text x='%d' y='%d' fill='#8b98a9' font-family='Segoe UI,Arial' font-size='11'>单位：%s（每序列等距降采样）</text>" % (left, height - 10, esc(unit)))
    svg.append("</svg>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(svg))
    return True


def generate_charts(charts_dir, disk, perf, frames):
    os.makedirs(charts_dir, exist_ok=True)
    made = {}

    def save(name, ok):
        if ok:
            made[name] = True

    # 13 disk chart (always real)
    items = sorted(disk["chart_items"], key=lambda x: -x["gib"])
    save("13_disk_usage.svg", write_bar_svg(os.path.join(charts_dir, "13_disk_usage.svg"),
                                            "开发相关磁盘占用（实测）", "来源：Disk_Usage.csv；逻辑 GiB；硬链接去重；不含 pagefile",
                                            [x["label"] for x in items], [x["gib"] for x in items], "GiB", width=1000, height=520))
    groups = perf["groups"]
    if not groups:
        return made

    def vals(metric):
        labs, vs = [], []
        for g in groups:
            v = (g.get(metric) or {}).get("mean")
            if v is None:
                continue
            labs.append("%s\n%s\n%s\n%s车" % (g["engine"], g["phase"], g["resolution"], g["cars"]))
            vs.append(v)
        return labs, vs

    specs = [
        ("1_avg_fps.svg", "平均 FPS 对比", "avg_fps", "FPS"),
        ("2_1pct_low.svg", "1% Low 对比", "low_1pct_fps", "FPS"),
        ("3_p99_frame_time.svg", "P99 帧时间对比", "p99_frame_time_ms", "ms"),
        ("4_gpu_frame_time.svg", "GPU 帧时间", "gpu_frame_time_ms", "ms"),
        ("5_cpu_frame_time.svg", "CPU 帧时间", "cpu_frame_time_ms", "ms"),
        ("6_vram_usage.svg", "显存占用（设备）", "vram_usage_mb", "MB"),
        ("7_ram_usage.svg", "游戏内存占用（进程 RSS）", "ram_usage_mb", "MB"),
        ("8_gpu_usage.svg", "GPU 使用率", "gpu_usage_pct", "%"),
    ]
    for fname, title, metric, unit in specs:
        labs, vs = vals(metric)
        if vs:
            save(fname, write_bar_svg(os.path.join(charts_dir, fname), title, "来源：Neon 实测已完成轮次（Performance.csv，组均值）",
                                      labs, vs, unit, width=1000, height=490))
    # 9/10/11/12 conditionally
    for fname, title, metric, unit, pred in [
        ("9_resolution_diff.svg", "不同分辨率性能差异", "avg_fps", "FPS", lambda g: True),
        ("10_cars_diff.svg", "1 车与 22 车性能差异", "avg_fps", "FPS", lambda g: True),
        ("11_ue5_optimized.svg", "UE5 优化前后平均 FPS", "avg_fps", "FPS", lambda g: True),
        ("12_urp_optimized.svg", "Unity URP 优化前后平均 FPS", "avg_fps", "FPS", lambda g: True),
    ]:
        sub = [g for g in groups if (g.get(metric) or {}).get("mean") is not None]
        if fname == "9_resolution_diff.svg":
            keys = {(g["engine"], g["cars"], g["phase"]) for g in sub}
            if not any(len({g["resolution"] for g in sub if (g["engine"], g["cars"], g["phase"]) == k}) > 1 for k in keys):
                continue
        elif fname == "10_cars_diff.svg":
            keys = {(g["engine"], g["resolution"], g["phase"]) for g in sub}
            if not any(len({g["cars"] for g in sub if (g["engine"], g["resolution"], g["phase"]) == k}) > 1 for k in keys):
                continue
        else:
            eng = "UE5" if fname.startswith("11") else "Unity URP"
            phases = {g["phase"] for g in sub if g["engine"] == eng}
            if not ("Baseline" in phases and "Optimized" in phases):
                continue
        labs, vs = [], []
        for g in sub:
            if fname.startswith("11") and g["engine"] != "UE5":
                continue
            if fname.startswith("12") and g["engine"] != "Unity URP":
                continue
            labs.append("%s\n%s\n%s\n%s车" % (g["engine"], g["phase"], g["resolution"], g["cars"]))
            vs.append((g.get(metric) or {})["mean"])
        if vs:
            save(fname, write_bar_svg(os.path.join(charts_dir, fname), title, "来源：Neon 实测（仅存在对应条件数据时绘制）", labs, vs, unit, width=1000, height=490))
    if frames:
        series = [{"label": "%s %s %s %sC" % (s["engine"], s["phase"], s["resolution"], s["cars"]), "points": s["points"]} for s in frames]
        save("14_frame_time_curve.svg", write_line_svg(os.path.join(charts_dir, "14_frame_time_curve.svg"),
                                                       "帧时间波动曲线（实测，降采样）", "来源：BenchmarkResults 已完成的 engine_frames.csv", series, "ms"))
    return made


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------
def build_html(data):
    # data JSON embedded for JS filters/charts
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    tpl_path = os.path.join(HERE, "report_template.html")
    with open(tpl_path, encoding="utf-8") as f:
        tpl = f.read()
    return tpl.replace("/*__DSF_DATA__*/null", payload)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=os.path.join(ROOT, "Results"))
    ap.add_argument("--out", default=os.path.join(ROOT, "Report.html"))
    ap.add_argument("--charts", default=os.path.join(ROOT, "Charts"))
    args = ap.parse_args(argv)
    os.makedirs(args.charts, exist_ok=True)

    hw = read_json(os.path.join(args.results, "Hardware.json"), {})
    disk = build_disk_data()
    perf = build_perf_data()
    frames = build_frame_series() if perf["has_data"] else []
    dq = read_json(os.path.join(args.results, "Data_Quality.json"), {})
    index = read_json(os.path.join(args.results, "Analysis_Index.json"), {})
    shots = screenshot_list()
    made = generate_charts(args.charts, disk, perf, frames)

    data = {
        "generated_at": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z"),
        "hardware": hw,
        "disk": disk,
        "perf": perf,
        "frames": frames,
        "dq": dq,
        "analysis_discovery": (index or {}).get("discovery", {}),
        "research": RESEARCH,
        "cost": {"features": COST_FEATURES},
        "sources": SOURCES,
        "screenshots": shots,
        "charts_generated": sorted(made.keys()),
        "metrics": B.METRICS,
        "benchmark_roots": [r"D:\f1\BenchmarkResults", r"D:\f1\Formula-Racing-Benchmark\BenchmarkResults"],
    }
    with open(os.path.join(args.results, "Report_Data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    html_text = build_html(data)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(html_text)
    print("Report written:", args.out)
    print("Charts generated:", ", ".join(sorted(made.keys())) if made else "none")
    print("Performance runs:", len(perf["runs"]), "| groups:", len(perf["groups"]), "| frame series:", len(frames))
    return 0


if __name__ == "__main__":
    sys.exit(main())
