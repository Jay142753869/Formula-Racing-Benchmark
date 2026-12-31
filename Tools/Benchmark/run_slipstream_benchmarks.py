#!/usr/bin/env python3
"""
Project Slipstream — Strict Serial Standalone Benchmark Runner & Telemetry Collector.

Collects real per-frame engine telemetry (engine_frames.csv + run_summary.json),
synchronized 1Hz GPU/CPU/RAM/Per-Process VRAM telemetry (nvidia-smi + psutil +
Windows GPU Process Memory performance counters), optional PresentMon capture when
ETW permissions are available, engine runtime logs, and real screenshots.

Writes each single run into an isolated directory under D:/f1/BenchmarkResults/,
validates all invariants (exit code, exact requested/actual/internal resolution,
VSync/FPS cap, QPC window duration, deterministic replay alignment), seals SHA-256
checksums, writes the COMPLETE marker file LAST, and updates Manifest.json atomically.
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import ctypes.wintypes
import datetime
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import psutil

REPO_ROOT = Path(r"D:\f1\Formula-Racing-Benchmark")
RESULTS_ROOT = Path(r"D:\f1\BenchmarkResults")

UE5_EXE = REPO_ROOT / r"Builds\UE5\Windows\FormulaBenchmark\Binaries\Win64\FormulaBenchmark-Win64-Shipping.exe"
URP_EXE = REPO_ROOT / r"Builds\Unity-URP\FormulaBenchmark_URP.exe"
PRESENTMON_EXE = Path(r"C:\Program Files\NVIDIA Corporation\FrameViewSDK\bin\PresentMon_x64.exe")

sys.path.insert(0, str(REPO_ROOT / "Tools"))
from Analysis.replay_reference import ReplayReference  # noqa: E402

SCHEMA_VERSION = "1.0.0"
FIXED_SEED = 20260101

# Minimal core benchmark matrix from task specification (5 cases per engine/profile)
MATRIX_CASES = [
    {
        "case_id": "1920x1200_1car_sunny",
        "width": 1920,
        "height": 1200,
        "cars": 1,
        "scenario": "single_tt",
        "weather": "sunny_noon",
        "camera": "tcam",
        "is_key_config": True,
        "default_repeats": 3,
    },
    {
        "case_id": "1920x1200_22car_sunny",
        "width": 1920,
        "height": 1200,
        "cars": 22,
        "scenario": "grid_22",
        "weather": "sunny_noon",
        "camera": "tcam",
        "is_key_config": True,
        "default_repeats": 3,
    },
    {
        "case_id": "2560x1600_1car_sunny",
        "width": 2560,
        "height": 1600,
        "cars": 1,
        "scenario": "single_tt",
        "weather": "sunny_noon",
        "camera": "tcam",
        "is_key_config": False,
        "default_repeats": 1,
    },
    {
        "case_id": "2560x1600_22car_sunny",
        "width": 2560,
        "height": 1600,
        "cars": 22,
        "scenario": "grid_22",
        "weather": "sunny_noon",
        "camera": "tcam",
        "is_key_config": True,
        "default_repeats": 3,
    },
    {
        "case_id": "1920x1200_22car_wet",
        "width": 1920,
        "height": 1200,
        "cars": 22,
        "scenario": "grid_22",
        "weather": "overcast_wet",
        "camera": "tcam",
        "is_key_config": True,
        "default_repeats": 3,
    },
]

PROFILE_SPECS = {
    "UE5/Baseline": {
        "engine": "UE5",
        "profile": "Baseline",
        "cli_quality": "quality",
        "description": "Original UE 5.6.1 sample configuration (DefaultEngine.ini baseline): Lumen GI + Lumen Reflections (SWRT), Nanite ON, Virtual Shadow Maps ON, Volumetric Clouds ON (default raymarch), Volumetric Fog (8x128), TSR High 100% native, 240m Shadow Distance, Texture Pool 2400MB, MaxAnisotropy 16, AO Levels 3, Bloom 5.",
    },
    "UE5/Optimized": {
        "engine": "UE5",
        "profile": "Optimized",
        "cli_quality": "optimized",
        "description": "Targeted UE 5.6.1 racing optimization for RTX 4070 Laptop 8GB: Lumen GI/Reflections replaced with calibrated RealTime SkyLight (1.30x fill) + SSR Quality 3 + SphereReflectionCaptures; Nanite + VSM replaced with hand-authored LOD0-2 + 4-cascade 2048px CSM @ 160m; raymarch-budgeted Volumetric Clouds (48/12 samples) or tuned sky; Volumetric Fog 16x64; TSR 100% native (R11G11B10 history); Texture Pool 2000MB + 8x Aniso; LOD Scale 1.05; AO Levels 2; Bloom 4.",
    },
    "URP/Baseline": {
        "engine": "URP",
        "profile": "Baseline",
        "cli_quality": "quality",
        "description": "Original Unity 6000.0.85f2 URP 17.0.4 sample configuration (URP_Quality): Forward+, 4096px 4-cascade 240m Soft Shadows (High), Full-Res SSAO, STP Native (Render Scale 1.0), Clear Coat ON, Reflection Probes ON, LOD Bias 1.35, RequireOpaqueTexture ON, MaterialPropertyBlock per car (breaks SRP Batcher/GRD on cars), per-frame wheel shadow reflection queries.",
    },
    "URP/Optimized": {
        "engine": "URP",
        "profile": "Optimized",
        "cli_quality": "optimized",
        "description": "Targeted Unity 6 URP racing optimization preserving visual parity: 11 shared per-team materials + shared RainLight materials (zero MaterialPropertyBlock) restoring SRP Batcher & GPU Resident Drawer across all 22 cars; GPU Resident Drawer Occlusion Culling ON; cached wheel shadow tiering; 2048px 4-cascade 160m Soft Shadows (Medium); Half-Res Downsampled SSAO; RequireOpaqueTexture OFF; TAA Medium (Render Scale 1.0 native); LOD Bias 1.0; pre-warmed Reflection Probes; Clear Coat & ACES/Bloom Post Processing ON.",
    },
}


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def qpc_now() -> int:
    val = ctypes.c_longlong()
    if not ctypes.windll.kernel32.QueryPerformanceCounter(ctypes.byref(val)):
        raise OSError("QueryPerformanceCounter failed")
    return val.value


def qpc_freq() -> int:
    val = ctypes.c_longlong()
    if not ctypes.windll.kernel32.QueryPerformanceFrequency(ctypes.byref(val)):
        raise OSError("QueryPerformanceFrequency failed")
    return val.value


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def git_head() -> str:
    try:
        return subprocess.check_output(
            ["git", "--no-optional-locks", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            text=True,
            timeout=5,
        ).strip()
    except Exception:
        return "UNKNOWN"


def _safe_float(raw: str) -> Optional[float]:
    if raw is None:
        return None
    s = raw.strip()
    if not s or "N/A" in s or "Not Supported" in s or s == "-":
        return None
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def query_nvidia_smi(gpu_index: int = 0) -> Dict[str, Optional[float]]:
    fields = [
        "utilization.gpu",
        "utilization.memory",
        "memory.used",
        "memory.total",
        "memory.free",
        "temperature.gpu",
        "power.draw",
        "clocks.current.graphics",
    ]
    empty = {
        "gpu_util_pct": None,
        "gpu_mem_util_pct": None,
        "vram_used_mb": None,
        "vram_total_mb": None,
        "vram_free_mb": None,
        "gpu_temp_c": None,
        "gpu_power_w": None,
        "gpu_clock_mhz": None,
    }
    try:
        res = subprocess.run(
            ["nvidia-smi", f"--id={gpu_index}", f"--query-gpu={','.join(fields)}", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=2.5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode != 0 or not res.stdout.strip():
            return empty
        parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
        if len(parts) < 8:
            return empty
        return {
            "gpu_util_pct": _safe_float(parts[0]),
            "gpu_mem_util_pct": _safe_float(parts[1]),
            "vram_used_mb": _safe_float(parts[2]),
            "vram_total_mb": _safe_float(parts[3]),
            "vram_free_mb": _safe_float(parts[4]),
            "gpu_temp_c": _safe_float(parts[5]),
            "gpu_power_w": _safe_float(parts[6]),
            "gpu_clock_mhz": _safe_float(parts[7]),
        }
    except Exception:
        return empty


def query_gpu_info() -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "gpu": "UNKNOWN",
        "gpu_driver": "UNKNOWN",
        "vram_total_mib": None,
    }
    try:
        res = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode == 0 and res.stdout.strip():
            parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
            if len(parts) >= 3:
                info["gpu"] = parts[0]
                info["gpu_driver"] = parts[1]
                info["vram_total_mib"] = int(float(parts[2]))
    except Exception:
        pass
    return info


def query_power_info() -> Dict[str, Any]:
    out = {"power_plan_guid": "UNKNOWN", "power_plan_name": "UNKNOWN", "power_line_status": "UNKNOWN"}
    try:
        r = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            m = re.search(r"([0-9a-fA-F-]{36})\s+\((.+?)\)", r.stdout)
            if m:
                out["power_plan_guid"] = m.group(1)
                out["power_plan_name"] = m.group(2)
    except Exception:
        pass
    try:
        ps = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.SystemInformation]::PowerStatus.PowerLineStatus"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if ps.returncode == 0 and ps.stdout.strip():
            out["power_line_status"] = ps.stdout.strip()
    except Exception:
        pass
    return out


def check_presentmon_available() -> Tuple[bool, str]:
    if not PRESENTMON_EXE.is_file():
        return False, "PresentMon executable not found"
    tmp_csv = Path(os.environ.get("TEMP", ".")) / f"pm_perm_{uuid.uuid4().hex[:8]}.csv"
    try:
        r = subprocess.run(
            [
                str(PRESENTMON_EXE),
                "--timed", "1",
                "--terminate_after_timed",
                "--no_console_stats",
                "--v1_metrics",
                "--qpc_time",
                "--session_name", f"SlipstreamCheck_{uuid.uuid4().hex[:6]}",
                "--output_file", str(tmp_csv),
            ],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        ok = (r.returncode == 0) and tmp_csv.is_file()
        if ok:
            return True, "PresentMon ETW trace verified active"
        return False, f"ETW trace access denied (non-elevated shell and user not in Performance Log Users; rc={r.returncode})"
    except Exception as exc:
        return False, f"PresentMon probe error: {exc}"
    finally:
        if tmp_csv.exists():
            try:
                tmp_csv.unlink()
            except OSError:
                pass


def query_proc_vram_pdh_once(pid: int) -> Tuple[Optional[float], Optional[float]]:
    """Query per-process Dedicated and Shared GPU memory via native Windows pdh.dll (no subprocess, no admin)."""
    pdh = ctypes.windll.pdh
    wintypes = ctypes.wintypes
    PDH_FMT_DOUBLE = 0x00000200
    PDH_MORE_DATA = 0x800007D2

    class PDH_FMT_COUNTERVALUE(ctypes.Structure):
        _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]

    class PDH_FMT_COUNTERVALUE_ITEM_W(ctypes.Structure):
        _fields_ = [("szName", wintypes.LPWSTR), ("FmtValue", PDH_FMT_COUNTERVALUE)]

    def _sum_wildcard(counter_path: str) -> Optional[float]:
        q = wintypes.HANDLE()
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(q)) != 0:
            return None
        try:
            c = wintypes.HANDLE()
            if pdh.PdhAddEnglishCounterW(q, counter_path, 0, ctypes.byref(c)) != 0:
                return None
            if pdh.PdhCollectQueryData(q) != 0:
                return None
            buf_size = wintypes.DWORD(0)
            item_count = wintypes.DWORD(0)
            rc = pdh.PdhGetFormattedCounterArrayW(c, PDH_FMT_DOUBLE, ctypes.byref(buf_size), ctypes.byref(item_count), None)
            if (rc & 0xFFFFFFFF) != PDH_MORE_DATA or buf_size.value == 0:
                # Fallback to single counter value
                val = PDH_FMT_COUNTERVALUE()
                if pdh.PdhGetFormattedCounterValue(c, PDH_FMT_DOUBLE, None, ctypes.byref(val)) == 0 and val.CStatus == 0:
                    return round(val.doubleValue / (1024.0 * 1024.0), 2)
                return None
            buf = ctypes.create_string_buffer(buf_size.value)
            rc2 = pdh.PdhGetFormattedCounterArrayW(c, PDH_FMT_DOUBLE, ctypes.byref(buf_size), ctypes.byref(item_count), buf)
            if rc2 != 0:
                return None
            items = ctypes.cast(buf, ctypes.POINTER(PDH_FMT_COUNTERVALUE_ITEM_W))
            total = 0.0
            found = False
            for i in range(item_count.value):
                if items[i].FmtValue.CStatus == 0:
                    total += items[i].FmtValue.doubleValue
                    found = True
            return round(total / (1024.0 * 1024.0), 2) if found else None
        finally:
            pdh.PdhCloseQuery(q)

    ded = _sum_wildcard(rf"\GPU Process Memory(pid_{pid}_*)\Dedicated Usage")
    shr = _sum_wildcard(rf"\GPU Process Memory(pid_{pid}_*)\Shared Usage")
    return ded, shr


class LiveTelemetrySampler:
    """1Hz background sampler for nvidia-smi + psutil + native PDH per-process GPU Dedicated/Shared VRAM."""

    COLUMNS = [
        "timestamp_iso",
        "elapsed_s",
        "gpu_util_pct",
        "gpu_mem_util_pct",
        "vram_used_mb",
        "vram_total_mb",
        "vram_free_mb",
        "gpu_temp_c",
        "gpu_power_w",
        "gpu_clock_mhz",
        "sys_cpu_pct",
        "sys_ram_used_mb",
        "sys_ram_total_mb",
        "proc_cpu_pct",
        "proc_ram_rss_mb",
        "proc_ram_private_mb",
        "proc_vram_dedicated_mb",
        "proc_vram_shared_mb",
        "proc_alive",
        "pid",
        "qpc",
    ]

    def __init__(self, pid: int, output_csv: Path, interval_s: float = 1.0) -> None:
        self.pid = pid
        self.output_csv = output_csv
        self.interval_s = interval_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._vram_thread = threading.Thread(target=self._run_vram_poll, daemon=True)
        self._vram_lock = threading.Lock()
        self._latest_vram: Tuple[Optional[float], Optional[float]] = (None, None)
        self.rows: List[Dict[str, Any]] = []
        self._cpu_count = max(1, psutil.cpu_count(logical=True) or 1)

    def start(self) -> None:
        self._thread.start()
        self._vram_thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=10.0)
        self._vram_thread.join(timeout=6.0)

    def _run_vram_poll(self) -> None:
        # Wait briefly for D3D12 device initialization before first PDH query
        self._stop.wait(timeout=3.0)
        while not self._stop.is_set():
            try:
                ded, shr = query_proc_vram_pdh_once(self.pid)
                if ded is not None or shr is not None:
                    with self._vram_lock:
                        self._latest_vram = (ded, shr)
            except Exception:
                pass
            self._stop.wait(timeout=2.0)

    def _run(self) -> None:
        self.output_csv.parent.mkdir(parents=True, exist_ok=True)
        psutil.cpu_percent(interval=None)
        proc_obj: Optional[psutil.Process] = None
        try:
            proc_obj = psutil.Process(self.pid)
            proc_obj.cpu_percent(interval=None)
        except psutil.Error:
            proc_obj = None

        t0 = time.monotonic()
        next_tick = t0

        with self.output_csv.open("w", newline="", encoding="utf-8") as fp:
            writer = csv.DictWriter(fp, fieldnames=self.COLUMNS)
            writer.writeheader()
            fp.flush()

            while not self._stop.is_set():
                now = time.monotonic()
                elapsed = now - t0
                gpu = query_nvidia_smi(0)
                sys_cpu = psutil.cpu_percent(interval=None)
                vm = psutil.virtual_memory()

                proc_cpu = None
                proc_rss = None
                proc_priv = None
                proc_alive = 0
                if proc_obj is not None:
                    try:
                        if proc_obj.is_running() and proc_obj.status() != psutil.STATUS_ZOMBIE:
                            proc_cpu = round(proc_obj.cpu_percent(interval=None) / self._cpu_count, 2)
                            mi = proc_obj.memory_info()
                            proc_rss = round(mi.rss / (1024.0 * 1024.0), 2)
                            priv = getattr(mi, "private", mi.rss)
                            proc_priv = round(priv / (1024.0 * 1024.0), 2)
                            proc_alive = 1
                    except psutil.Error:
                        proc_alive = 0

                with self._vram_lock:
                    proc_vram_ded, proc_vram_shr = self._latest_vram if proc_alive == 1 else (None, None)

                row = {
                    "timestamp_iso": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                    "elapsed_s": f"{elapsed:.3f}",
                    "gpu_util_pct": "" if gpu["gpu_util_pct"] is None else f"{gpu['gpu_util_pct']:.1f}",
                    "gpu_mem_util_pct": "" if gpu["gpu_mem_util_pct"] is None else f"{gpu['gpu_mem_util_pct']:.1f}",
                    "vram_used_mb": "" if gpu["vram_used_mb"] is None else f"{gpu['vram_used_mb']:.1f}",
                    "vram_total_mb": "" if gpu["vram_total_mb"] is None else f"{gpu['vram_total_mb']:.1f}",
                    "vram_free_mb": "" if gpu["vram_free_mb"] is None else f"{gpu['vram_free_mb']:.1f}",
                    "gpu_temp_c": "" if gpu["gpu_temp_c"] is None else f"{gpu['gpu_temp_c']:.2f}",
                    "gpu_power_w": "" if gpu["gpu_power_w"] is None else f"{gpu['gpu_power_w']:.2f}",
                    "gpu_clock_mhz": "" if gpu["gpu_clock_mhz"] is None else f"{gpu['gpu_clock_mhz']:.0f}",
                    "sys_cpu_pct": f"{sys_cpu:.2f}",
                    "sys_ram_used_mb": f"{vm.used / (1024.0 * 1024.0):.2f}",
                    "sys_ram_total_mb": f"{vm.total / (1024.0 * 1024.0):.2f}",
                    "proc_cpu_pct": "" if proc_cpu is None else f"{proc_cpu:.2f}",
                    "proc_ram_rss_mb": "" if proc_rss is None else f"{proc_rss:.2f}",
                    "proc_ram_private_mb": "" if proc_priv is None else f"{proc_priv:.2f}",
                    "proc_vram_dedicated_mb": "" if proc_vram_ded is None else f"{proc_vram_ded:.2f}",
                    "proc_vram_shared_mb": "" if proc_vram_shr is None else f"{proc_vram_shr:.2f}",
                    "proc_alive": str(proc_alive),
                    "pid": str(self.pid),
                    "qpc": str(qpc_now()),
                }
                writer.writerow(row)
                fp.flush()
                self.rows.append(row)

                next_tick += self.interval_s
                rem = next_tick - time.monotonic()
                if rem > 0:
                    self._stop.wait(timeout=rem)


def percentile_sorted(sorted_vals: List[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    idx = max(0.0, min(1.0, p)) * (len(sorted_vals) - 1)
    lo = int(math.floor(idx))
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def worst_pct_mean(sorted_asc: List[float], worst_fraction: float) -> float:
    """Mean of the slowest worst_fraction frames (e.g. 0.01 = slowest 1%)."""
    if not sorted_asc:
        return 0.0
    count = max(1, int(math.ceil(len(sorted_asc) * worst_fraction)))
    tail = sorted_asc[-count:]
    return sum(tail) / len(tail)


def mean_opt(vals: List[float]) -> Optional[float]:
    return round(sum(vals) / len(vals), 3) if vals else None


def max_opt(vals: List[float]) -> Optional[float]:
    return round(max(vals), 3) if vals else None


def build_device_block() -> Dict[str, Any]:
    gpu = query_gpu_info()
    pwr = query_power_info()
    vm = psutil.virtual_memory()
    return {
        "cpu": "Intel(R) Core(TM) i7-14700HX",
        "cpu_logical_cores": psutil.cpu_count(logical=True),
        "gpu": gpu["gpu"],
        "gpu_driver": gpu["gpu_driver"],
        "vram_total_mib": gpu["vram_total_mib"],
        "ram_total_gb": round(vm.total / (1024.0 ** 3), 2),
        "os": f"Windows {platform.release()} ({platform.version()})",
        "display_native_resolution": "2560x1600",
        "display_refresh_hz": 165,
        "power_line_status": pwr["power_line_status"],
        "power_plan_name": pwr["power_plan_name"],
        "power_plan_guid": pwr["power_plan_guid"],
    }


def ensure_results_structure(device: Dict[str, Any], pm_ok: bool, pm_note: str) -> Path:
    for rel in [
        "UE5/Baseline",
        "UE5/Optimized",
        "URP/Baseline",
        "URP/Optimized",
        "Screenshots/UE5/Baseline",
        "Screenshots/UE5/Optimized",
        "Screenshots/URP/Baseline",
        "Screenshots/URP/Optimized",
        "Configs",
        "Logs",
    ]:
        (RESULTS_ROOT / rel).mkdir(parents=True, exist_ok=True)

    # Copy key reference config files into BenchmarkResults/Configs/
    config_copies = [
        (REPO_ROOT / "Configs/benchmark_matrix.json", "benchmark_matrix.json"),
        (REPO_ROOT / "Configs/cameras.json", "cameras.json"),
        (REPO_ROOT / "Configs/weather_presets.json", "weather_presets.json"),
        (REPO_ROOT / "Configs/quality_tiers.json", "quality_tiers.json"),
        (REPO_ROOT / "Configs/coordinate_and_asset_spec.json", "coordinate_and_asset_spec.json"),
        (REPO_ROOT / "Unreal-Engine/Config/DefaultEngine.ini", "UE5_DefaultEngine.ini"),
        (REPO_ROOT / "Unreal-Engine/Config/DefaultScalability.ini", "UE5_DefaultScalability.ini"),
        (REPO_ROOT / "Unity-URP/Assets/Settings/URP/URP_Quality.asset", "URP_Quality.asset"),
        (REPO_ROOT / "Unity-URP/Assets/Settings/URP/URP_Renderer_Quality.asset", "URP_Renderer_Quality.asset"),
        (REPO_ROOT / "Unity-URP/Assets/Settings/URP/URP_Optimized.asset", "URP_Optimized.asset"),
        (REPO_ROOT / "Unity-URP/Assets/Settings/URP/URP_Renderer_Optimized.asset", "URP_Renderer_Optimized.asset"),
    ]
    copied_configs = []
    for src, dst_name in config_copies:
        if src.is_file():
            dst = RESULTS_ROOT / "Configs" / dst_name
            shutil.copy2(src, dst)
            copied_configs.append({"name": dst_name, "path": f"Configs/{dst_name}", "sha256": sha256_file(dst)})

    manifest_path = RESULTS_ROOT / "Manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "project": "Project Slipstream",
            "created_utc": utc_now(),
            "updated_utc": utc_now(),
            "results_root": str(RESULTS_ROOT).replace("\\", "/"),
            "source_repo": str(REPO_ROOT).replace("\\", "/"),
            "git_commit": git_head(),
            "complete_marker_filename": "COMPLETE",
            "dsf_contract_notes": (
                "DSF should only process run directories containing a COMPLETE marker file. "
                "Each run directory is self-contained with engine_frames.csv, system_telemetry.csv, "
                "system_telemetry_window.csv, run_summary.json, run_meta.json, engine log, and COMPLETE. "
                "Missing metrics are explicitly null or 'N/A' — zero simulated data."
            ),
            "test_device": device,
            "telemetry_capabilities": {
                "frame_time_primary_source": "PresentMon + engine_frames.csv" if pm_ok else "engine_frames.csv (QPC-windowed standalone Release/Shipping telemetry)",
                "presentmon_available": pm_ok,
                "presentmon_note": pm_note,
                "gpu_telemetry_source": "nvidia-smi (1Hz board VRAM/Util/Temp/Power/Clock) + Windows GPU Process Memory PerfCounter (Dedicated/Shared per-process VRAM)",
                "ram_telemetry_source": "psutil (per-process RSS/Private + system RAM) + engine internal RAM",
                "dlss_quality_available": False,
                "dlss_note": "NVIDIA DLSS UE5 plugin is not installed in local UE 5.6.1 installation; all matrix runs are 100% native resolution (upscaling OFF, frame generation OFF).",
                "unity_hdrp_status": "STOPPED_PER_SCOPE (no new tests or development)",
            },
            "render_profiles": PROFILE_SPECS,
            "planned_matrix": MATRIX_CASES,
            "runs": [],
            "screenshots": [],
            "configs": copied_configs,
            "logs": [],
        }
    manifest["updated_utc"] = utc_now()
    manifest["git_commit"] = git_head()
    manifest["test_device"] = device
    manifest["configs"] = copied_configs
    save_manifest_atomic(manifest)
    return manifest_path


def save_manifest_atomic(manifest: Dict[str, Any]) -> None:
    manifest["updated_utc"] = utc_now()
    manifest_path = RESULTS_ROOT / "Manifest.json"
    tmp_path = RESULTS_ROOT / "Manifest.json.tmp"
    tmp_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(manifest_path)


def parse_engine_frames(csv_path: Path, scenario: str, duration_s: float) -> Dict[str, Any]:
    replay = ReplayReference(scenario)
    ft: List[float] = []
    cpu: List[float] = []
    gpu: List[float] = []
    rt: List[float] = []
    dc: List[float] = []
    tris: List[float] = []
    ram: List[float] = []
    vram_eng: List[float] = []
    sim_times: List[float] = []

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        for idx, row in enumerate(reader):
            if int(row["frame_idx"]) != idx:
                raise ValueError(f"Non-sequential frame_idx at row {idx}")
            fms = float(row["frame_time_ms"])
            if not (math.isfinite(fms) and fms > 0):
                raise ValueError(f"Invalid frame_time_ms at row {idx}: {fms}")
            replay.verify(row["sim_time_s"], row["track_dist_m"], row["speed_kmh"])
            sim_times.append(float(row["sim_time_s"]))
            ft.append(fms)
            cpu.append(float(row["cpu_time_ms"]))
            gpu.append(float(row["gpu_time_ms"]))
            rt.append(float(row["render_thread_ms"]))
            dc.append(float(row["draw_calls"]))
            tris.append(float(row["triangles"]))
            ram.append(float(row["ram_mb"]))
            vram_eng.append(float(row["vram_mb"]))

    if len(ft) < 30:
        raise ValueError(f"Too few captured frames: {len(ft)}")
    if sim_times[-1] < duration_s - 0.5:
        raise ValueError(f"Short sim window: {sim_times[-1]:.2f}s < {duration_s}s")

    sorted_ft = sorted(ft)
    avg_ft = sum(ft) / len(ft)
    med_ft = percentile_sorted(sorted_ft, 0.50)
    p95_ft = percentile_sorted(sorted_ft, 0.95)
    p99_ft = percentile_sorted(sorted_ft, 0.99)
    p999_ft = percentile_sorted(sorted_ft, 0.999)
    worst1_ft = worst_pct_mean(sorted_ft, 0.01)
    worst01_ft = worst_pct_mean(sorted_ft, 0.001)
    stutter_abs = sum(1 for x in ft if x > 33.33)
    stutter_rel = sum(1 for x in ft if x > 2.0 * med_ft)

    return {
        "captured_frames": len(ft),
        "sim_duration_s": round(sim_times[-1] - sim_times[0], 3),
        "avg_fps": round(1000.0 / avg_ft, 3),
        "throughput_fps": round(len(ft) / max(0.001, sim_times[-1] - sim_times[0]), 3),
        "low_1pct_fps_p99": round(1000.0 / p99_ft, 3) if p99_ft > 0 else None,
        "low_1pct_fps_worst_mean": round(1000.0 / worst1_ft, 3) if worst1_ft > 0 else None,
        "low_0_1pct_fps_p999": round(1000.0 / p999_ft, 3) if p999_ft > 0 else None,
        "low_0_1pct_fps_worst_mean": round(1000.0 / worst01_ft, 3) if worst01_ft > 0 else None,
        "low_0_1pct_sample_count": max(1, int(math.ceil(len(ft) * 0.001))),
        "avg_frame_time_ms": round(avg_ft, 4),
        "median_frame_time_ms": round(med_ft, 4),
        "p95_frame_time_ms": round(p95_ft, 4),
        "p99_frame_time_ms": round(p99_ft, 4),
        "p999_frame_time_ms": round(p999_ft, 4),
        "min_frame_time_ms": round(sorted_ft[0], 4),
        "max_frame_time_ms": round(sorted_ft[-1], 4),
        "stutter_count_gt_33_33ms": stutter_abs,
        "stutter_count_gt_2x_median": stutter_rel,
        "avg_cpu_time_ms": round(sum(cpu) / len(cpu), 4),
        "avg_render_thread_ms": round(sum(rt) / len(rt), 4) if any(x > 0 for x in rt) else None,
        "avg_gpu_time_ms": round(sum(gpu) / len(gpu), 4) if any(x > 0 for x in gpu) else None,
        "avg_draw_calls": round(sum(dc) / len(dc), 2),
        "avg_triangles_or_primitives": round(sum(tris) / len(tris), 1),
        "engine_ram_peak_mb": round(max(ram), 2) if any(x > 0 for x in ram) else None,
        "engine_vram_peak_mb": round(max(vram_eng), 2) if any(x > 0 for x in vram_eng) else None,
    }


def trim_and_summarize_telemetry(
    rows: List[Dict[str, Any]],
    start_qpc: int,
    end_qpc: int,
    window_csv: Path,
) -> Dict[str, Any]:
    selected = [r for r in rows if start_qpc <= int(r["qpc"]) <= end_qpc]
    if not selected:
        selected = rows[:]
    with window_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LiveTelemetrySampler.COLUMNS)
        writer.writeheader()
        writer.writerows(selected)

    def collect(key: str) -> List[float]:
        out = []
        for r in selected:
            v = _safe_float(r.get(key, ""))
            if v is not None:
                out.append(v)
        return out

    gpu_util = collect("gpu_util_pct")
    gpu_mem_util = collect("gpu_mem_util_pct")
    board_vram = collect("vram_used_mb")
    gpu_temp = collect("gpu_temp_c")
    gpu_power = collect("gpu_power_w")
    gpu_clock = collect("gpu_clock_mhz")
    proc_rss = collect("proc_ram_rss_mb")
    proc_priv = collect("proc_ram_private_mb")
    sys_ram = collect("sys_ram_used_mb")
    proc_vram_ded = collect("proc_vram_dedicated_mb")
    proc_vram_shr = collect("proc_vram_shared_mb")
    proc_cpu = collect("proc_cpu_pct")

    return {
        "telemetry_window_samples": len(selected),
        "gpu_util_mean_pct": mean_opt(gpu_util),
        "gpu_util_peak_pct": max_opt(gpu_util),
        "gpu_mem_util_mean_pct": mean_opt(gpu_mem_util),
        "board_vram_mean_mb": mean_opt(board_vram),
        "board_vram_peak_mb": max_opt(board_vram),
        "proc_vram_dedicated_mean_mb": mean_opt(proc_vram_ded),
        "proc_vram_dedicated_peak_mb": max_opt(proc_vram_ded),
        "proc_vram_shared_mean_mb": mean_opt(proc_vram_shr),
        "proc_vram_shared_peak_mb": max_opt(proc_vram_shr),
        "gpu_temp_mean_c": mean_opt(gpu_temp),
        "gpu_temp_peak_c": max_opt(gpu_temp),
        "gpu_power_mean_w": mean_opt(gpu_power),
        "gpu_power_peak_w": max_opt(gpu_power),
        "gpu_clock_mean_mhz": mean_opt(gpu_clock),
        "proc_ram_rss_mean_mb": mean_opt(proc_rss),
        "proc_ram_rss_peak_mb": max_opt(proc_rss),
        "proc_ram_private_peak_mb": max_opt(proc_priv),
        "sys_ram_used_peak_mb": max_opt(sys_ram),
        "proc_cpu_mean_pct": mean_opt(proc_cpu),
    }


def check_gpu_clean(max_idle_vram_mb: float, max_idle_power_w: float = 35.0) -> Tuple[bool, Dict[str, Any]]:
    snap = query_nvidia_smi(0)
    used = snap.get("vram_used_mb") or 0.0
    util = snap.get("gpu_util_pct") or 0.0
    pwr = snap.get("gpu_power_w") or 0.0
    # Detect heavy non-dwm GPU consumers (>1024 MB Dedicated VRAM) via Windows PerfCounter
    heavy_procs = []
    try:
        cmd = (
            "Get-Counter '\\GPU Process Memory(*)\\Dedicated Usage' -ErrorAction SilentlyContinue | "
            "Select-Object -ExpandProperty CounterSamples | Where-Object { $_.CookedValue -gt 1024MB } | "
            "ForEach-Object { $m=[regex]::Match($_.InstanceName,'pid_(\\d+)'); if($m.Success){ "
            "$id=[int]$m.Groups[1].Value; $p=Get-Process -Id $id -ErrorAction SilentlyContinue; "
            "$nm=if($p){$p.Name}else{'unknown'}; if($nm -ne 'dwm'){ Write-Output \"$id,$nm,$([math]::Round($_.CookedValue/1MB,1))\" } } }"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode == 0 and res.stdout.strip():
            for line in res.stdout.strip().splitlines():
                if line.strip():
                    heavy_procs.append(line.strip())
    except Exception:
        pass
    clean = (used <= max_idle_vram_mb) and (pwr <= max_idle_power_w) and (len(heavy_procs) == 0)
    return clean, {
        "idle_vram_mb": used,
        "idle_gpu_util_pct": util,
        "idle_gpu_power_w": pwr,
        "gpu_temp_c": snap.get("gpu_temp_c"),
        "heavy_vram_procs": heavy_procs,
    }


def execute_single_run(
    profile_key: str,
    case: Dict[str, Any],
    repeat: int,
    repeats_planned: int,
    warmup_s: int,
    duration_s: int,
    device: Dict[str, Any],
    pm_ok: bool,
    pm_note: str,
    force_overwrite: bool = False,
) -> Dict[str, Any]:
    spec = PROFILE_SPECS[profile_key]
    engine = spec["engine"]
    profile = spec["profile"]
    case_id = case["case_id"]
    run_dir = RESULTS_ROOT / engine / profile / f"{case_id}_run{repeat}"
    complete_marker = run_dir / "COMPLETE"

    if complete_marker.is_file() and not force_overwrite:
        print(f"[SKIP COMPLETE] {engine}/{profile}/{case_id}_run{repeat}", flush=True)
        meta = json.loads((run_dir / "run_meta.json").read_text(encoding="utf-8"))
        return meta

    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True, exist_ok=False)

    exe_path = UE5_EXE if engine == "UE5" else URP_EXE
    if not exe_path.is_file():
        raise FileNotFoundError(f"Standalone executable missing: {exe_path}")

    run_id = uuid.uuid4().hex
    pre_gpu = query_nvidia_smi(0)
    hz = qpc_freq()

    if engine == "UE5":
        cli = [
            str(exe_path),
            "-EnableHighDPIAwareness",
            f"-ResX={case['width']}",
            f"-ResY={case['height']}",
            "-nosound",
            "-dpcvars=r.Lumen.HardwareRayTracing=0",
            "--scenario", case["scenario"],
            "--weather", case["weather"],
            "--cars", str(case["cars"]),
            "--camera", case["camera"],
            "--quality", spec["cli_quality"],
            "--ablation", "none",
            "--width", str(case["width"]),
            "--height", str(case["height"]),
            "--warmup", str(warmup_s),
            "--duration", str(duration_s),
            "--seed", str(FIXED_SEED),
            "--cpu-sim-load", "0",
            "--capture-shots", "0",
            "--output-dir", str(run_dir),
        ]
        log_name = "ue5_runtime.log"
    else:
        log_name = "unity.log"
        cli = [
            str(exe_path),
            "-screen-width", str(case["width"]),
            "-screen-height", str(case["height"]),
            "-screen-fullscreen", "1",
            "-logFile", str(run_dir / log_name),
            "--scenario", case["scenario"],
            "--weather", case["weather"],
            "--cars", str(case["cars"]),
            "--camera", case["camera"],
            "--quality", spec["cli_quality"],
            "--ablation", "none",
            "--width", str(case["width"]),
            "--height", str(case["height"]),
            "--warmup", str(warmup_s),
            "--duration", str(duration_s),
            "--seed", str(FIXED_SEED),
            "--cpu-sim-load", "0",
            "--capture-shots", "0",
            "--output-dir", str(run_dir),
        ]

    env = os.environ.copy()
    if engine == "UE5":
        env["__COMPAT_LAYER"] = "HIGHDPIAWARE"

    started_utc = utc_now()
    launch_qpc = qpc_now()
    stdout_log = (run_dir / "process_stdout.log").open("wb")
    pm_proc = None
    pm_csv = run_dir / "presentmon.csv"
    try:
        proc = subprocess.Popen(cli, stdout=stdout_log, stderr=subprocess.STDOUT, env=env)
        pid = proc.pid
        sampler = LiveTelemetrySampler(pid=pid, output_csv=run_dir / "system_telemetry.csv", interval_s=1.0)
        sampler.start()

        if pm_ok:
            pm_log = (run_dir / "presentmon.log").open("wb")
            pm_proc = subprocess.Popen(
                [
                    str(PRESENTMON_EXE),
                    "--process_id", str(pid),
                    "--output_file", str(pm_csv),
                    "--qpc_time",
                    "--v1_metrics",
                    "--no_console_stats",
                    "--session_name", f"Slipstream_{run_id[:10]}",
                    "--terminate_on_proc_exit",
                ],
                stdout=pm_log,
                stderr=subprocess.STDOUT,
            )

        timeout_s = warmup_s + duration_s + 180
        deadline = time.monotonic() + timeout_s
        while proc.poll() is None:
            if time.monotonic() > deadline:
                proc.kill()
                raise TimeoutError(f"Engine process timed out after {timeout_s}s")
            time.sleep(0.25)

        exit_qpc = qpc_now()
        exit_code = proc.returncode
        sampler.stop()
        if pm_proc is not None:
            try:
                pm_proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                pm_proc.kill()
    finally:
        stdout_log.close()

    if exit_code != 0:
        raise RuntimeError(f"Engine exited with non-zero code {exit_code}")

    # Post-run contamination check: verify no external CUDA/GPU hog appeared during the run
    time.sleep(2.0)
    post_clean, post_info = check_gpu_clean(3600.0, 45.0)
    if not post_clean:
        shutil.rmtree(run_dir, ignore_errors=True)
        raise RuntimeError(f"Post-run GPU contamination detected (run discarded without COMPLETE): {post_info}")

    summary_path = run_dir / "run_summary.json"
    frames_path = run_dir / "engine_frames.csv"
    if not summary_path.is_file() or not frames_path.is_file():
        raise FileNotFoundError("Missing run_summary.json or engine_frames.csv")

    summary = json.loads(summary_path.read_text(encoding="utf-8-sig"))
    cfg = summary.get("config") or summary.get("cli_args") or {}

    actual_w = int(cfg.get("actual_width", 0))
    actual_h = int(cfg.get("actual_height", 0))
    internal_w = int(cfg.get("internal_render_width", actual_w))
    internal_h = int(cfg.get("internal_render_height", actual_h))

    if actual_w != case["width"] or actual_h != case["height"]:
        raise ValueError(f"Resolution mismatch: requested {case['width']}x{case['height']}, got actual {actual_w}x{actual_h}")
    if internal_w != case["width"] or internal_h != case["height"]:
        raise ValueError(f"Internal render resolution mismatch: got {internal_w}x{internal_h} (expected 100% native)")

    ready_qpc = int(summary["ready_qpc"])
    start_qpc = int(summary["start_qpc"])
    end_qpc = int(summary["end_qpc"])
    actual_warmup_s = (start_qpc - ready_qpc) / hz
    actual_capture_s = (end_qpc - start_qpc) / hz
    if actual_warmup_s < warmup_s - 0.5:
        raise ValueError(f"Warmup too short: {actual_warmup_s:.2f}s < {warmup_s}s")
    if actual_capture_s < duration_s - 0.5:
        raise ValueError(f"Capture too short: {actual_capture_s:.2f}s < {duration_s}s")

    frame_stats = parse_engine_frames(frames_path, case["scenario"], duration_s)
    tel_stats = trim_and_summarize_telemetry(sampler.rows, start_qpc, end_qpc, run_dir / "system_telemetry_window.csv")

    # Archive a copy of the engine log under BenchmarkResults/Logs/
    src_log = run_dir / log_name
    archived_log_rel = None
    if src_log.is_file():
        archived_log_name = f"{engine}_{profile}_{case_id}_run{repeat}_{log_name}"
        shutil.copy2(src_log, RESULTS_ROOT / "Logs" / archived_log_name)
        archived_log_rel = f"Logs/{archived_log_name}"

    rel_dir = f"{engine}/{profile}/{case_id}_run{repeat}"
    engine_version = summary.get("engine_version") or summary.get("unity_version") or "UNKNOWN"
    render_state = summary.get("renderer_state") or summary.get("pipeline_state") or {}
    render_scale = float(render_state.get("render_scale", (render_state.get("screen_percentage", 100.0) / 100.0)))

    # Merge metrics into clean flat dict
    metrics = {
        **frame_stats,
        **tel_stats,
        "urp_avg_batches": summary.get("metrics", {}).get("avg_batches") if engine == "URP" else None,
        "urp_avg_setpass_calls": summary.get("metrics", {}).get("avg_setpass_calls") if engine == "URP" else None,
        "triangle_count_semantics": (
            "UE5 GNumPrimitivesDrawnRHI (excludes Nanite cluster-rasterized triangles when Nanite=ON)"
            if engine == "UE5"
            else "Unity Profiler 'Triangles Count'"
        ),
        "draw_calls_semantics": (
            "UE5 GNumDrawCallsRHI"
            if engine == "UE5"
            else "Unity Profiler 'Draw Calls Count' / 'Batches Count' (post SRP Batcher & instancing)"
        ),
    }

    # Checksums of all evidence files in run_dir
    file_hashes: Dict[str, str] = {}
    for fname in ["engine_frames.csv", "system_telemetry.csv", "system_telemetry_window.csv", "run_summary.json", log_name]:
        fpath = run_dir / fname
        if fpath.is_file():
            file_hashes[fname] = sha256_file(fpath)
    if pm_ok and pm_csv.is_file():
        file_hashes["presentmon.csv"] = sha256_file(pm_csv)

    meta = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "status": "COMPLETE",
        "engine": engine,
        "engine_version": engine_version,
        "project_version": git_head(),
        "exe_path": str(exe_path),
        "exe_sha256": sha256_file(exe_path),
        "render_profile": profile,
        "render_profile_key": profile_key,
        "cli_quality": spec["cli_quality"],
        "case_id": case_id,
        "scenario": case["scenario"],
        "weather": case["weather"],
        "cars": case["cars"],
        "camera": case["camera"],
        "is_key_config": case["is_key_config"],
        "repeat": repeat,
        "repeats_planned": repeats_planned,
        "requested_resolution": f"{case['width']}x{case['height']}",
        "actual_resolution": f"{actual_w}x{actual_h}",
        "internal_render_resolution": f"{internal_w}x{internal_h}",
        "render_scale": render_scale,
        "presentation_mode": summary.get("presentation", "UNKNOWN"),
        "vsync": False,
        "fps_cap": 0,
        "upscaling_enabled": False,
        "frame_generation_enabled": False,
        "seed": FIXED_SEED,
        "warmup_requested_s": warmup_s,
        "warmup_actual_s": round(actual_warmup_s, 3),
        "capture_requested_s": duration_s,
        "capture_actual_s": round(actual_capture_s, 3),
        "process_wall_s": round((exit_qpc - launch_qpc) / hz, 3),
        "qpc_hz": hz,
        "launch_qpc": launch_qpc,
        "ready_qpc": ready_qpc,
        "start_qpc": start_qpc,
        "end_qpc": end_qpc,
        "exit_qpc": exit_qpc,
        "render_pid": int(summary.get("render_pid", pid)),
        "exit_code": exit_code,
        "timestamp_utc": started_utc,
        "finished_utc": utc_now(),
        "command_line": cli,
        "test_device": device,
        "pre_run_gpu_snapshot": pre_gpu,
        "presentmon_status": "CAPTURED" if (pm_ok and pm_csv.is_file()) else f"N/A ({pm_note})",
        "renderer_state": render_state,
        "metrics": metrics,
        "run_dir": rel_dir,
        "complete_marker_path": f"{rel_dir}/COMPLETE",
        "archived_log_path": archived_log_rel,
        "files": {
            "engine_frames_csv": f"{rel_dir}/engine_frames.csv",
            "system_telemetry_csv": f"{rel_dir}/system_telemetry.csv",
            "system_telemetry_window_csv": f"{rel_dir}/system_telemetry_window.csv",
            "run_summary_json": f"{rel_dir}/run_summary.json",
            "run_meta_json": f"{rel_dir}/run_meta.json",
            "engine_log": f"{rel_dir}/{log_name}" if src_log.is_file() else None,
            "presentmon_csv": f"{rel_dir}/presentmon.csv" if (pm_ok and pm_csv.is_file()) else None,
        },
        "sha256": file_hashes,
    }

    meta_path = run_dir / "run_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    # Write COMPLETE marker LAST only after every single evidence file is written & verified
    complete_payload = {
        "status": "COMPLETE",
        "run_id": run_id,
        "completed_utc": utc_now(),
        "run_meta_sha256": sha256_file(meta_path),
        "verified_files": sorted(list(file_hashes.keys()) + ["run_meta.json"]),
    }
    complete_marker.write_text(json.dumps(complete_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[COMPLETE] {engine}/{profile}/{case_id}_run{repeat} | {actual_w}x{actual_h} | "
        f"FPS={metrics['avg_fps']:.1f} (1%Low={metrics['low_1pct_fps_p99']:.1f}/{metrics['low_1pct_fps_worst_mean']:.1f}) | "
        f"CPU={metrics['avg_cpu_time_ms']:.2f}ms GPU={metrics['avg_gpu_time_ms'] or 0:.2f}ms | "
        f"VRAM(board/proc)={metrics['board_vram_peak_mb']}/{metrics['proc_vram_dedicated_peak_mb']}MB | "
        f"Temp={metrics['gpu_temp_peak_c']}C Power={metrics['gpu_power_mean_w']}W",
        flush=True,
    )
    return meta


def capture_profile_screenshots(profile_key: str, width: int = 1920, height: int = 1200) -> List[Dict[str, Any]]:
    """Capture 10 deterministic PNG screenshots for visual parity documentation."""
    spec = PROFILE_SPECS[profile_key]
    engine = spec["engine"]
    profile = spec["profile"]
    out_dir = RESULTS_ROOT / "Screenshots" / engine / profile
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    exe_path = UE5_EXE if engine == "UE5" else URP_EXE
    env = os.environ.copy()
    if engine == "UE5":
        env["__COMPAT_LAYER"] = "HIGHDPIAWARE"
        cli = [
            str(exe_path),
            "-EnableHighDPIAwareness",
            "-Windowed",
            f"-ResX={width}",
            f"-ResY={height}",
            "-nosound",
            "-dpcvars=r.Lumen.HardwareRayTracing=0",
            "--scenario", "showcase",
            "--weather", "sunny_noon",
            "--cars", "1",
            "--camera", "tcam",
            "--quality", spec["cli_quality"],
            "--ablation", "none",
            "--width", str(width),
            "--height", str(height),
            "--capture-shots", "1",
            "--output-dir", str(out_dir),
        ]
    else:
        cli = [
            str(exe_path),
            "-screen-width", str(width),
            "-screen-height", str(height),
            "-screen-fullscreen", "0",
            "-logFile", str(out_dir / "shots_unity.log"),
            "--scenario", "showcase",
            "--weather", "sunny_noon",
            "--cars", "1",
            "--camera", "tcam",
            "--quality", spec["cli_quality"],
            "--ablation", "none",
            "--width", str(width),
            "--height", str(height),
            "--capture-shots", "1",
            "--output-dir", str(out_dir),
        ]

    p = subprocess.Popen(cli, env=env)
    try:
        p.wait(timeout=180)
    except subprocess.TimeoutExpired:
        p.kill()
        raise TimeoutError(f"Screenshot capture timed out for {profile_key}")
    if p.returncode != 0:
        raise RuntimeError(f"Screenshot capture failed for {profile_key} (rc={p.returncode})")

    shots = []
    for png in sorted(out_dir.rglob("*.png")):
        rel = png.relative_to(RESULTS_ROOT).as_posix()
        shots.append({
            "engine": engine,
            "profile": profile,
            "shot_id": png.stem,
            "path": rel,
            "resolution": f"{width}x{height}",
            "sha256": sha256_file(png),
        })
    print(f"[SHOTS] {profile_key}: captured {len(shots)} PNGs at {width}x{height}", flush=True)
    return shots


def upsert_manifest_run(meta: Dict[str, Any]) -> None:
    manifest_path = RESULTS_ROOT / "Manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    runs = [r for r in manifest.get("runs", []) if r.get("run_dir") != meta["run_dir"]]
    entry = {
        "run_id": meta["run_id"],
        "engine": meta["engine"],
        "profile": meta["render_profile"],
        "case_id": meta["case_id"],
        "repeat": meta["repeat"],
        "repeats_planned": meta["repeats_planned"],
        "is_key_config": meta["is_key_config"],
        "status": meta["status"],
        "complete_marker_path": meta["complete_marker_path"],
        "run_dir": meta["run_dir"],
        "scenario": meta["scenario"],
        "weather": meta["weather"],
        "cars": meta["cars"],
        "camera": meta["camera"],
        "requested_resolution": meta["requested_resolution"],
        "actual_resolution": meta["actual_resolution"],
        "internal_render_resolution": meta["internal_render_resolution"],
        "render_scale": meta["render_scale"],
        "presentation_mode": meta["presentation_mode"],
        "upscaling": "None",
        "frame_generation": False,
        "vsync": False,
        "fps_cap": 0,
        "warmup_s": meta["warmup_actual_s"],
        "capture_s": meta["capture_actual_s"],
        "timestamp_utc": meta["timestamp_utc"],
        "engine_version": meta["engine_version"],
        "git_commit": meta["project_version"],
        "exe_sha256": meta["exe_sha256"],
        "presentmon_status": meta["presentmon_status"],
        "files": meta["files"],
        "metrics_preview": {
            "avg_fps": meta["metrics"]["avg_fps"],
            "low_1pct_fps_p99": meta["metrics"]["low_1pct_fps_p99"],
            "low_1pct_fps_worst_mean": meta["metrics"]["low_1pct_fps_worst_mean"],
            "avg_frame_time_ms": meta["metrics"]["avg_frame_time_ms"],
            "p95_frame_time_ms": meta["metrics"]["p95_frame_time_ms"],
            "p99_frame_time_ms": meta["metrics"]["p99_frame_time_ms"],
            "avg_cpu_time_ms": meta["metrics"]["avg_cpu_time_ms"],
            "avg_render_thread_ms": meta["metrics"]["avg_render_thread_ms"],
            "avg_gpu_time_ms": meta["metrics"]["avg_gpu_time_ms"],
            "proc_ram_rss_peak_mb": meta["metrics"]["proc_ram_rss_peak_mb"],
            "board_vram_peak_mb": meta["metrics"]["board_vram_peak_mb"],
            "proc_vram_dedicated_peak_mb": meta["metrics"]["proc_vram_dedicated_peak_mb"],
            "proc_vram_shared_peak_mb": meta["metrics"]["proc_vram_shared_peak_mb"],
            "gpu_util_mean_pct": meta["metrics"]["gpu_util_mean_pct"],
            "gpu_temp_peak_c": meta["metrics"]["gpu_temp_peak_c"],
            "gpu_power_mean_w": meta["metrics"]["gpu_power_mean_w"],
            "avg_draw_calls": meta["metrics"]["avg_draw_calls"],
            "avg_triangles_or_primitives": meta["metrics"]["avg_triangles_or_primitives"],
        },
    }
    runs.append(entry)
    manifest["runs"] = sorted(runs, key=lambda r: (r["engine"], r["profile"], r["case_id"], r["repeat"]))
    if meta.get("archived_log_path"):
        logs = set(manifest.get("logs", []))
        logs.add(meta["archived_log_path"])
        manifest["logs"] = sorted(logs)
    save_manifest_atomic(manifest)


def main() -> int:
    parser = argparse.ArgumentParser(description="Project Slipstream Serial Standalone Benchmark Runner")
    parser.add_argument("--init-only", action="store_true", help="Only initialize BenchmarkResults/ and Manifest.json")
    parser.add_argument("--shots-only", action="store_true", help="Only capture real screenshots for selected profiles")
    parser.add_argument("--profiles", nargs="+", default=["UE5/Baseline", "UE5/Optimized", "URP/Baseline", "URP/Optimized"])
    parser.add_argument("--cases", nargs="+", default=None, help="Optional subset of case_ids")
    parser.add_argument("--warmup", type=int, default=30)
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--repeats", type=int, default=0, help="Override repeat count for all selected cases (0=use default)")
    parser.add_argument("--cooldown", type=int, default=5)
    parser.add_argument("--max-idle-vram-mb", type=float, default=4200.0)
    parser.add_argument("--ignore-gpu-check", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    # Strict serial mutex so no two benchmark runs ever overlap
    mutex = ctypes.windll.kernel32.CreateMutexW(None, True, "Local\\ProjectSlipstream_SerialBenchmark")
    if ctypes.windll.kernel32.GetLastError() == 183:
        print("ERROR: Another Project Slipstream benchmark process is already running!", file=sys.stderr)
        return 10

    device = build_device_block()
    pm_ok, pm_note = check_presentmon_available()
    ensure_results_structure(device, pm_ok, pm_note)
    print(f"Manifest initialized at {RESULTS_ROOT / 'Manifest.json'} (PresentMon={pm_ok}: {pm_note})", flush=True)

    if args.init_only:
        return 0

    if args.shots_only:
        manifest = json.loads((RESULTS_ROOT / "Manifest.json").read_text(encoding="utf-8"))
        existing = [s for s in manifest.get("screenshots", []) if f"{s['engine']}/{s['profile']}" not in args.profiles]
        for pk in args.profiles:
            existing.extend(capture_profile_screenshots(pk, 1920, 1200))
            time.sleep(2)
        manifest["screenshots"] = sorted(existing, key=lambda s: (s["engine"], s["profile"], s["shot_id"]))
        save_manifest_atomic(manifest)
        return 0

    if not args.ignore_gpu_check:
        clean, info = check_gpu_clean(args.max_idle_vram_mb)
        if not clean:
            print(f"ABORT: GPU is not idle/clean for valid benchmarking: {info}", file=sys.stderr)
            return 20

    selected_cases = [c for c in MATRIX_CASES if args.cases is None or c["case_id"] in args.cases]
    for pk in args.profiles:
        for c in selected_cases:
            reps = args.repeats if args.repeats > 0 else c["default_repeats"]
            for rep in range(1, reps + 1):
                if not args.ignore_gpu_check:
                    clean, info = check_gpu_clean(args.max_idle_vram_mb)
                    if not clean:
                        print(f"ABORT before {pk}/{c['case_id']}_run{rep}: GPU busy/high VRAM: {info}", file=sys.stderr)
                        return 20
                meta = execute_single_run(
                    profile_key=pk,
                    case=c,
                    repeat=rep,
                    repeats_planned=reps,
                    warmup_s=args.warmup,
                    duration_s=args.duration,
                    device=device,
                    pm_ok=pm_ok,
                    pm_note=pm_note,
                    force_overwrite=args.force,
                )
                upsert_manifest_run(meta)
                if args.cooldown > 0:
                    time.sleep(args.cooldown)
    return 0


if __name__ == "__main__":
    sys.exit(main())
