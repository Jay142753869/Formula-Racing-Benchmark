#!/usr/bin/env python3
"""Project Slipstream - disk footprint scan core (stdlib only, read-only).

Counts logical and allocated bytes for targeted engine/project/toolchain/cache paths.
- Hard links de-duplicated globally by (st_dev, st_ino).
- Junctions/symlinks (reparse points) are skipped and counted, never traversed.
- Allocated bytes: cluster-rounded (4096) for normal files; GetCompressedFileSizeW for
  compressed/sparse files.
- Never deletes, moves, compresses or modifies anything.
"""
import argparse
import csv
import ctypes
import json
import os
import sys
import time
from datetime import datetime

CLUSTER = 4096
FILE_ATTRIBUTE_COMPRESSED = 0x800
FILE_ATTRIBUTE_SPARSE_FILE = 0x200
FILE_ATTRIBUTE_REPARSE_POINT = 0x400

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.GetCompressedFileSizeW.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_uint32)]
_kernel32.GetCompressedFileSizeW.restype = ctypes.c_uint32


def _allocated(path, size, file_attributes):
    if file_attributes & (FILE_ATTRIBUTE_COMPRESSED | FILE_ATTRIBUTE_SPARSE_FILE):
        hi = ctypes.c_uint32(0)
        lo = _kernel32.GetCompressedFileSizeW(path, ctypes.byref(hi))
        if not (lo == 0xFFFFFFFF and ctypes.get_last_error() != 0):
            return (hi.value << 32) | lo
    return ((size + CLUSTER - 1) // CLUSTER) * CLUSTER


def scan_path(root, seen, exclude_prefix):
    st = {
        "logical": 0, "allocated": 0, "files": 0,
        "dedup_logical": 0, "dedup_allocated": 0, "dedup_files": 0,
        "unique_logical": 0, "unique_allocated": 0, "unique_files": 0,
        "reparse_skipped": 0, "errors": 0, "error_sample": "",
    }
    if not root or not os.path.isdir(root):
        st["errors"] = 1
        st["error_sample"] = "path not found"
        return st
    ex = exclude_prefix.rstrip("\\/").lower() if exclude_prefix else ""
    stack = [root]
    while stack:
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError as e:
            st["errors"] += 1
            if not st["error_sample"]:
                st["error_sample"] = "%s :: %s" % (d, e)
            continue
        with it:
            for e in it:
                p = e.path
                if ex and p.lower().startswith(ex + os.sep):
                    continue
                try:
                    # DirEntry.is_dir / is_file with follow_symlinks=False use cached find data
                    if e.is_symlink() or (e.is_junction() if hasattr(e, "is_junction") else False):
                        st["reparse_skipped"] += 1
                        continue
                    if e.is_dir(follow_symlinks=False):
                        stack.append(p)
                        continue
                    if not e.is_file(follow_symlinks=False):
                        continue
                    s = e.stat(follow_symlinks=False)
                    if getattr(s, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT:
                        st["reparse_skipped"] += 1
                        continue
                except OSError:
                    st["errors"] += 1
                    continue
                size = s.st_size
                alloc = _allocated(p, size, getattr(s, "st_file_attributes", 0))
                st["logical"] += size
                st["allocated"] += alloc
                st["files"] += 1
                key = (getattr(s, "st_dev", 0), getattr(s, "st_ino", 0))
                if key[1] and key in seen:
                    st["dedup_files"] += 1
                    st["dedup_logical"] += size
                    st["dedup_allocated"] += alloc
                else:
                    if key[1]:
                        seen.add(key)
                    st["unique_files"] += 1
                    st["unique_logical"] += size
                    st["unique_allocated"] += alloc
    return st


def build_rows(la, appdata, proj, ue, skip_caches=False):
    rows = []

    def add(group, category, label, path, role, lifecycle, include, note=""):
        rows.append(dict(group=group, category=category, label=label, path=path, role=role,
                         lifecycle=lifecycle, include=include, note=note))

    # ---------------- UE5 engine install (partition of UE root) ----------------
    if os.path.isdir(ue):
        engine_map = {
            "Binaries": ("Engine binaries (compiled editor/tools)", "installed_engine", "necessary"),
            "Plugins": ("Engine plugins (MetaHuman/Experimental/VP etc.)", "installed_engine", "optional_part"),
            "Source": ("Engine C++ source", "installed_engine", "optional_source"),
            "Content": ("Engine content", "installed_engine", "necessary"),
            "DerivedDataCache": ("Engine shared DerivedDataCache (Compressed.ddp)", "cache_regenerable", "regenerable"),
            "Intermediate": ("Engine build intermediate", "cache_regenerable", "regenerable"),
            "Platforms": ("Engine platform extensions", "installed_engine", "necessary"),
            "Programs": ("Engine programs", "installed_engine", "necessary"),
            "Shaders": ("Engine shaders", "installed_engine", "necessary"),
            "Config": ("Engine config", "installed_engine", "necessary"),
            "Extras": ("Engine extras", "installed_engine", "optional_part"),
            "Documentation": ("Engine documentation", "installed_engine", "optional_part"),
            "Saved": ("Engine saved", "cache_regenerable", "regenerable"),
            "Build": ("Engine build scripts", "installed_engine", "necessary"),
        }
        engine_dir = os.path.join(ue, "Engine")
        for name in sorted(os.listdir(engine_dir)) if os.path.isdir(engine_dir) else []:
            full = os.path.join(engine_dir, name)
            if not os.path.isdir(full):
                continue
            if name in engine_map:
                role, life, kind = engine_map[name]
                add("UE5", "Installed_Engine", "UE5_Engine_" + name, full, role, life, True, kind)
            else:
                add("UE5", "Installed_Engine", "UE5_Engine_" + name, full, "Engine other component", "necessary", True, "")
        for name in sorted(os.listdir(ue)):
            full = os.path.join(ue, name)
            if name.lower() == "engine" or not os.path.isdir(full):
                continue
            if name in ("Templates", "Samples", "FeaturePacks"):
                add("UE5", "Installed_Engine", "UE5_" + name, full, "Engine " + name.lower(), "optional_part", True, "")
            else:
                add("UE5", "Installed_Engine", "UE5_Root_" + name, full, "Engine root metadata", "necessary", True, "")
        # plugin detail rows (detail only, not counted again)
        base = os.path.join(ue, "Engine", "Plugins")
        if os.path.isdir(base):
            for p in ["Experimental", "MetaHuman", "VirtualProduction", "FX", "Animation", "Media", "Runtime",
                      "Online", "PCG", "TextureGraph", "Enterprise", "Editor", "Bridge", "Developer", "MovieScene", "AI"]:
                pp = os.path.join(base, p)
                if os.path.isdir(pp):
                    add("UE5", "UE5_Plugin_Detail", "UE5_Plugins_" + p, pp, "Engine plugin group", "optional_part", False,
                        "Detail only; already counted in UE5_Engine_Plugins")

    # ---------------- Epic Launcher & UE user data ----------------
    add("UE5", "Launcher_And_UserData", "Epic_Launcher_ProgramFiles", r"C:\Program Files (x86)\Epic Games",
        "Epic Games Launcher install", "installed_launcher", True)
    add("UE5", "Launcher_And_UserData", "Epic_Launcher_ProgramData", r"C:\ProgramData\Epic",
        "Epic shared program data", "launcher_data", True)
    add("UE5", "Launcher_And_UserData", "Epic_Launcher_AppData", os.path.join(la, "EpicGamesLauncher"),
        "Epic launcher user cache", "launcher_data", True)
    add("UE5", "Launcher_And_UserData", "UE_User_AppData", os.path.join(la, "UnrealEngine"),
        "UE per-user saved/config (multiple old versions present)", "launcher_data", True)

    # ---------------- UE5 project ----------------
    uep = os.path.join(proj, "Unreal-Engine")
    add("UE5", "Project", "UE_Project_Content", os.path.join(uep, "Content"), "Project game content", "project_asset", True)
    add("UE5", "Project", "UE_Project_Source", os.path.join(uep, "Source"), "Project C++ source", "project_source", True)
    add("UE5", "Project", "UE_Project_Config", os.path.join(uep, "Config"), "Project config", "project_source", True)
    add("UE5", "Project", "UE_Project_Build", os.path.join(uep, "Build"), "Project build scripts", "project_source", True)
    add("UE5", "Project", "UE_Project_Binaries", os.path.join(uep, "Binaries"),
        "Compiled editor/game binaries in project", "project_binary", True)
    add("UE5", "Project", "UE_Project_Intermediate", os.path.join(uep, "Intermediate"),
        "Project build intermediate (UE5)", "regenerable", True)
    add("UE5", "Project", "UE_Project_Saved", os.path.join(uep, "Saved"),
        "Project saved/logs/cooked data", "regenerable", True)
    add("UE5", "Project", "UE_Project_DDC", os.path.join(uep, "DerivedDataCache"), "Project DDC", "regenerable", True)
    add("UE5", "Project", "UE_Project_Total_Reference", uep,
        "Whole UE project incl. caches (reference only)", "reference_total", False,
        "Reference: sums all UE project subfolders; not added to totals")
    add("UE5", "Standalone_Build", "UE5_Packaged_Build", os.path.join(proj, "Builds", "UE5"),
        "Packaged UE5 Shipping build", "standalone_build", True)

    # ---------------- Unity editors & hub ----------------
    u_old = r"D:\Unity\Hub\Editor\6000.0.85f2"
    u_new = r"C:\Program Files\Unity\Hub\Editor\6000.7.1f1"
    add("Unity", "Installed_Engine", "Unity_Editor_6000_0_85f2", u_old,
        "Active Unity 6 editor used by URP/HDRP projects", "installed_engine", True)
    for p in ["Editor\\Data\\PlaybackEngines", "Editor\\Data\\Resources", "Editor\\Data\\Tools", "Editor\\Data\\il2cpp",
              "Editor\\Data\\MonoBleedingEdge", "Editor\\Data\\Documentation"]:
        pp = os.path.join(u_old, p)
        if os.path.isdir(pp):
            add("Unity", "Unity_Editor_Detail", "Unity_6000_0_85f2_" + p.replace("Editor\\Data\\", "").replace("\\", "_"), pp,
                "Unity editor component", "optional_part", False,
                "Detail only; already counted in Unity_Editor_6000_0_85f2")
    add("Unity", "Installed_Engine", "Unity_Editor_6000_7_1f1", u_new,
        "Second Unity 6 editor not referenced by current projects", "installed_engine_optional", True,
        "ProjectVersion.txt of both projects is 6000.0.85f2")
    for p in ["Editor\\Data\\PlaybackEngines", "Editor\\Data\\Resources", "Editor\\Data\\Tools", "Editor\\Data\\il2cpp",
              "Editor\\Data\\MonoBleedingEdge", "Editor\\Data\\Documentation", "Editor\\Data\\DotNetSdk"]:
        pp = os.path.join(u_new, p)
        if os.path.isdir(pp):
            add("Unity", "Unity_Editor_Detail", "Unity_6000_7_1f1_" + p.replace("Editor\\Data\\", "").replace("\\", "_"), pp,
                "Unity editor component", "optional_part", False,
                "Detail only; already counted in Unity_Editor_6000_7_1f1")
    add("Unity", "Launcher_And_UserData", "Unity_Hub_App", r"D:\Unity Hub", "Unity Hub application", "installed_launcher", True)
    add("Unity", "Launcher_And_UserData", "Unity_Hub_AppData_Roaming", os.path.join(appdata, "UnityHub"),
        "Unity Hub roaming data", "launcher_data", True)
    add("Unity", "Launcher_And_UserData", "Unity_Hub_AppData_Local", os.path.join(la, "UnityHub"),
        "Unity Hub local cache", "launcher_data", True)
    add("Unity", "Launcher_And_UserData", "Unity_AppData_Local", os.path.join(la, "Unity"),
        "Unity editor local cache/UPM cache", "regenerable", True)
    add("Unity", "Launcher_And_UserData", "Unity_AppData_LocalLow_Caches",
        os.path.join(os.path.dirname(la), "LocalLow", "Unity", "Caches"), "Unity LocalLow caches", "regenerable", True,
        "Only the Caches subfolder; unrelated LocalLow game data excluded")
    add("Unity", "Launcher_And_UserData", "Unity_AppData_LocalLow_Editor",
        os.path.join(os.path.dirname(la), "LocalLow", "Unity", "Editor"), "Unity LocalLow editor data", "launcher_data", True)

    # ---------------- Unity projects ----------------
    def unity_project(prefix, group, d, build_dir, desc):
        add(group, "Project", prefix + "_Assets", os.path.join(d, "Assets"), "Project assets and scripts", "project_asset", True)
        add(group, "Project", prefix + "_Packages", os.path.join(d, "Packages"), "Project package manifest/lock", "project_source", True)
        add(group, "Project", prefix + "_ProjectSettings", os.path.join(d, "ProjectSettings"), "Project settings", "project_source", True)
        add(group, "Project", prefix + "_UserSettings", os.path.join(d, "UserSettings"), "Per-user editor settings", "project_source", True)
        add(group, "Project", prefix + "_Library", os.path.join(d, "Library"),
            "Unity import cache / package cache / shader cache", "cache_needed", True,
            "Regenerable by reimport but required for normal iteration speed")
        add(group, "Project", prefix + "_Logs", os.path.join(d, "Logs"), "Editor logs", "regenerable", True)
        add(group, "Project", prefix + "_Temp", os.path.join(d, "Temp"), "Editor temp", "regenerable", True)
        add(group, "Project", prefix + "_obj", os.path.join(d, "obj"), "Build intermediate (obj)", "regenerable", True)
        add(group, "Project", prefix + "_Total_Reference", d, "Whole Unity project incl. Library (reference only)",
            "reference_total", False, "Reference only; not added to totals")
        add(group, "Standalone_Build", prefix + "_Packaged_Build", build_dir, desc + " standalone build", "standalone_build", True)

    unity_project("URP", "Unity_URP", os.path.join(proj, "Unity-URP"), os.path.join(proj, "Builds", "Unity-URP"), "Unity URP")
    unity_project("HDRP", "Unity_HDRP", os.path.join(proj, "Unity-HDRP"), os.path.join(proj, "Builds", "Unity-HDRP"), "Unity HDRP")

    # ---------------- Shared project files ----------------
    for name in ["SharedAssets", "Tools", "Configs", "Docs", "Results", "Audit"]:
        add("Shared_Project", "Common", "Common_" + name, os.path.join(proj, name),
            "Shared project files (assets/tooling/docs/results/audit)", "project_common", True)

    # ---------------- Shared toolchains ----------------
    add("Toolchain", "Compiler_And_SDK", "VS2022_BuildTools", r"D:\DevTools\VS2022\BuildTools",
        "Visual Studio 2022 Build Tools + MSVC", "shared_dependency", True)
    add("Toolchain", "Compiler_And_SDK", "VS_Installer_Cache", r"D:\DevTools\Installers",
        "Downloaded VS/engine installers kept in DevTools", "installer_cache", True,
        "Optional once installation is complete")
    add("Toolchain", "Compiler_And_SDK", "Windows_SDK_10", r"C:\Program Files (x86)\Windows Kits\10",
        "Windows 10/11 SDK", "shared_dependency", True)
    add("Toolchain", "Compiler_And_SDK", "DotNet_Runtime", r"C:\Program Files\dotnet", ".NET runtime/SDK",
        "shared_dependency", True)
    add("Toolchain", "Compiler_And_SDK", "MinGW64", r"D:\mingw64",
        "MinGW-w64 toolchain (not used by UE5 MSVC or Unity)", "optional_dependency", True)
    add("Toolchain", "Compiler_And_SDK", "VS_Installer_ProgramFiles", r"C:\Program Files (x86)\Microsoft Visual Studio",
        "VS installer/shared components", "shared_dependency", True)

    # ---------------- Build temp ----------------
    add("Shared_Project", "Build_Temp", "Builds_Work", os.path.join(proj, "Builds", "_work"),
        "Build logs, scratch captures, pre-Neon backups", "regenerable", True)

    # ---------------- System caches ----------------
    if not skip_caches:
        add("System_Cache", "GPU_Shader_Cache", "D3DSCache", os.path.join(la, "D3DSCache"),
            "DirectX shader cache", "regenerable", True, "Recreated by OS/driver on demand")
        add("System_Cache", "GPU_Shader_Cache", "NVIDIA_User_Cache", os.path.join(la, "NVIDIA"),
            "NVIDIA user shader caches / downloads", "regenerable", True)
        add("System_Cache", "Driver_Data", "NVIDIA_ProgramData", r"C:\ProgramData\NVIDIA Corporation",
            "NVIDIA driver data / FrameViewSDK", "system_driver", True)
        add("System_Cache", "Driver_Data", "NVIDIA_ProgramFiles", r"C:\Program Files\NVIDIA Corporation",
            "NVIDIA driver components", "system_driver", True)
        add("System_Cache", "System_Temp", "User_Temp", os.path.join(la, "Temp"), "User temp files",
            "regenerable", True)
    add("System_Reserved", "PageFile", "Pagefile_D", r"D:\pagefile.sys",
        "System-managed pagefile on D:", "system_reserved", False,
        "Not a development footprint; listed for capacity accounting only")
    return rows


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(root, "Results"))
    ap.add_argument("--skip-caches", action="store_true")
    ap.add_argument("--proj", default=r"D:\f1\Formula-Racing-Benchmark")
    ap.add_argument("--ue", default=r"D:\DevTools\Epic Games\UE_5.6")
    ap.add_argument("--exclude", default=r"D:\f1\Analysis\DSF")
    args = ap.parse_args()

    la = os.environ.get("LOCALAPPDATA", r"C:\Users\Jay14\AppData\Local")
    appdata = os.environ.get("APPDATA", r"C:\Users\Jay14\AppData\Roaming")
    os.makedirs(args.out, exist_ok=True)

    rows = build_rows(la, appdata, args.proj, args.ue, args.skip_caches)
    seen = set()
    out_rows = []
    t0 = time.time()
    for i, r in enumerate(rows, 1):
        p = r["path"]
        exists = os.path.exists(p)
        is_file = os.path.isfile(p)
        if exists and not is_file:
            st = scan_path(p, seen, args.exclude)
        elif exists and is_file:
            try:
                s = os.stat(p)
                st = dict(logical=s.st_size, allocated=_allocated(p, s.st_size, getattr(s, "st_file_attributes", 0)),
                          files=1, dedup_logical=0, dedup_allocated=0, dedup_files=0,
                          unique_logical=s.st_size,
                          unique_allocated=_allocated(p, s.st_size, getattr(s, "st_file_attributes", 0)),
                          unique_files=1, reparse_skipped=0, errors=0, error_sample="")
            except OSError as e:
                st = dict(logical=0, allocated=0, files=0, dedup_logical=0, dedup_allocated=0, dedup_files=0,
                          unique_logical=0, unique_allocated=0, unique_files=0, reparse_skipped=0, errors=1,
                          error_sample=str(e))
        else:
            st = dict(logical=0, allocated=0, files=0, dedup_logical=0, dedup_allocated=0, dedup_files=0,
                      unique_logical=0, unique_allocated=0, unique_files=0, reparse_skipped=0, errors=1,
                      error_sample="path not found")
        row = {
            "group": r["group"], "category": r["category"], "label": r["label"], "path": p, "role": r["role"],
            "lifecycle": r["lifecycle"], "include_in_total": "true" if r["include"] else "false",
            "exists": "true" if exists else "false",
            "logical_bytes": st["logical"], "allocated_bytes": st["allocated"],
            "unique_logical_bytes": st["unique_logical"], "unique_allocated_bytes": st["unique_allocated"],
            "duplicate_logical_bytes": st["dedup_logical"], "duplicate_allocated_bytes": st["dedup_allocated"],
            "file_count": st["files"], "unique_file_count": st["unique_files"],
            "reparse_skipped": st["reparse_skipped"], "errors": st["errors"],
            "error_sample": st["error_sample"], "note": r["note"],
        }
        out_rows.append(row)
        print("[%d/%d] %s: %.2f GiB (alloc %.2f GiB, files %d%s)" % (
            i, len(rows), r["label"], st["unique_logical"] / 2**30, st["unique_allocated"] / 2**30,
            st["unique_files"], "" if exists else ", MISSING"), flush=True)

    csv_path = os.path.join(args.out, "Disk_Usage.csv")
    fields = list(out_rows[0].keys())
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)

    totals = {}
    for r in out_rows:
        if r["include_in_total"] != "true":
            continue
        g = totals.setdefault(r["group"], {"logical_bytes": 0, "allocated_bytes": 0, "files": 0})
        g["logical_bytes"] += r["unique_logical_bytes"]
        g["allocated_bytes"] += r["unique_allocated_bytes"]
        g["files"] += r["unique_file_count"]

    raw = {
        "schema": "dsf.disk_scan.v1",
        "scan_time": datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z"),
        "scan_seconds": round(time.time() - t0, 1),
        "excluded_prefix": args.exclude,
        "dedupe_method": "Hard links de-duplicated globally by (st_dev, st_ino); junctions/symlinks counted as reparse_skipped and not traversed.",
        "size_definitions": {
            "logical_bytes": "File logical length (st_size)",
            "allocated_bytes": "Cluster-rounded (4096) on-disk allocation; compressed/sparse files use GetCompressedFileSizeW",
            "unique_bytes": "Attributed once across all scanned items; used for totals",
        },
        "rows": out_rows,
        "group_totals_included": totals,
    }
    with open(os.path.join(args.out, "Disk_Scan_Raw.json"), "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
    print("CSV:  " + csv_path)
    print("JSON: " + os.path.join(args.out, "Disk_Scan_Raw.json"))
    print("Elapsed: %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    sys.exit(main())
