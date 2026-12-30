#!/usr/bin/env python3
"""
Real-time 1Hz GPU & System Telemetry Sidecar for Formula-Racing-Benchmark.

Polls NVIDIA GPU metrics via `nvidia-smi` (GPU util %, VRAM MiB, GPU temp C, power W)
and CPU / RAM / target-process-tree metrics via `psutil`, writing structured CSV output
with per-row flushing and graceful SIGINT / SIGTERM / stop-file shutdown.
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import datetime
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import psutil

TELEMETRY_COLUMNS = [
    "timestamp_iso",
    "elapsed_s",
    "gpu_util_pct",
    "gpu_mem_util_pct",
    "vram_used_mb",
    "vram_total_mb",
    "vram_free_mb",
    "gpu_temp_c",
    "gpu_power_w",
    "sys_cpu_pct",
    "sys_ram_used_mb",
    "sys_ram_total_mb",
    "proc_cpu_pct",
    "proc_ram_rss_mb",
    "proc_ram_private_mb",
    "proc_alive",
    "pid", "qpc",
]


def _qpc():
    if os.name != "nt":
        return ""
    value = ctypes.c_longlong()
    if not ctypes.windll.kernel32.QueryPerformanceCounter(ctypes.byref(value)):
        raise OSError("QPC unavailable")
    return value.value


def _safe_float(raw: str) -> Optional[float]:
    if raw is None:
        return None
    text = raw.strip()
    if not text or "N/A" in text or "Not Supported" in text or text == "-":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def query_nvidia_smi(gpu_index: int = 0) -> Dict[str, Optional[float]]:
    """Query a single sample from nvidia-smi without raising on N/A fields."""
    empty: Dict[str, Optional[float]] = {
        "gpu_util_pct": None,
        "gpu_mem_util_pct": None,
        "vram_used_mb": None,
        "vram_total_mb": None,
        "vram_free_mb": None,
        "gpu_temp_c": None,
        "gpu_power_w": None,
    }
    cmd = [
        "nvidia-smi",
        f"--id={gpu_index}",
        "--query-gpu=utilization.gpu,utilization.memory,memory.used,memory.total,memory.free,temperature.gpu,power.draw",
        "--format=csv,noheader,nounits",
    ]
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
            creationflags=creationflags,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return empty
        line = proc.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 7:
            return empty
        return {
            "gpu_util_pct": _safe_float(parts[0]),
            "gpu_mem_util_pct": _safe_float(parts[1]),
            "vram_used_mb": _safe_float(parts[2]),
            "vram_total_mb": _safe_float(parts[3]),
            "vram_free_mb": _safe_float(parts[4]),
            "gpu_temp_c": _safe_float(parts[5]),
            "gpu_power_w": _safe_float(parts[6]),
        }
    except (OSError, subprocess.SubprocessError):
        return empty


class ProcessTreeTracker:
    """Tracks a target process (by PID or executable name) and all descendant processes."""

    def __init__(self, pid: Optional[int] = None, process_name: Optional[str] = None) -> None:
        self.target_pid = pid
        self.target_name = process_name.lower() if process_name else None
        self._proc_cache: Dict[int, psutil.Process] = {}
        self._cpu_count = max(1, psutil.cpu_count(logical=True) or 1)

    def _discover_roots(self) -> List[psutil.Process]:
        roots: List[psutil.Process] = []
        if self.target_pid is not None:
            try:
                p = self._proc_cache.get(self.target_pid)
                if p is None or not p.is_running():
                    p = psutil.Process(self.target_pid)
                    p.cpu_percent(interval=None)
                    self._proc_cache[self.target_pid] = p
                if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                    roots.append(p)
                    return roots
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                self._proc_cache.pop(self.target_pid, None)

        if self.target_name:
            for proc in psutil.process_iter(["pid", "name"]):
                try:
                    name = (proc.info.get("name") or "").lower()
                    if name == self.target_name or name == f"{self.target_name}.exe":
                        pid = proc.pid
                        cached = self._proc_cache.get(pid)
                        if cached is None or not cached.is_running():
                            cached = psutil.Process(pid)
                            cached.cpu_percent(interval=None)
                            self._proc_cache[pid] = cached
                        roots.append(cached)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        return roots

    def sample(self) -> Tuple[Optional[float], Optional[float], Optional[float], int]:
        """Returns (proc_cpu_pct, proc_ram_rss_mb, proc_ram_private_mb, proc_alive)."""
        if self.target_pid is None and not self.target_name:
            return None, None, None, 0

        roots = self._discover_roots()
        if not roots:
            return None, None, None, 0

        seen_pids = set()
        tree: List[psutil.Process] = []
        for root in roots:
            if root.pid not in seen_pids:
                seen_pids.add(root.pid)
                tree.append(root)
            try:
                for child in root.children(recursive=True):
                    if child.pid not in seen_pids:
                        seen_pids.add(child.pid)
                        cached = self._proc_cache.get(child.pid)
                        if cached is None:
                            cached = child
                            try:
                                cached.cpu_percent(interval=None)
                            except (psutil.NoSuchProcess, psutil.AccessDenied):
                                continue
                            self._proc_cache[child.pid] = cached
                        tree.append(cached)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        total_cpu_raw = 0.0
        total_rss = 0.0
        total_priv = 0.0
        alive_count = 0

        for proc in tree:
            try:
                if not proc.is_running():
                    continue
                total_cpu_raw += proc.cpu_percent(interval=None)
                mem = proc.memory_info()
                total_rss += mem.rss / (1024.0 * 1024.0)
                priv = getattr(mem, "private", None)
                if priv is not None:
                    total_priv += priv / (1024.0 * 1024.0)
                else:
                    total_priv += mem.rss / (1024.0 * 1024.0)
                alive_count += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                self._proc_cache.pop(proc.pid, None)
                continue

        if alive_count == 0:
            return None, None, None, 0

        # Normalize to 0..100% of total logical CPU capacity (matches Windows Task Manager)
        normalized_cpu = round(total_cpu_raw / self._cpu_count, 2)
        return normalized_cpu, round(total_rss, 2), round(total_priv, 2), 1


def _fmt(val: Optional[float], decimals: int = 2) -> str:
    if val is None:
        return ""
    return f"{val:.{decimals}f}"


def run_telemetry_capture(
    output_csv: Path,
    duration_s: float = 60.0,
    delay_s: float = 0.0,
    interval_s: float = 1.0,
    pid: Optional[int] = None,
    process_name: Optional[str] = None,
    gpu_index: int = 0,
    stop_file: Optional[Path] = None,
    stop_on_exit: bool = False,
    summary_json: Optional[Path] = None,
) -> Dict[str, object]:
    """Capture 1Hz GPU + system + target process telemetry into CSV."""
    stop_requested = False

    def _handle_signal(_signum: int, _frame: object) -> None:
        nonlocal stop_requested
        stop_requested = True

    old_sigint = signal.getsignal(signal.SIGINT)
    old_sigterm = signal.getsignal(signal.SIGTERM)
    try:
        signal.signal(signal.SIGINT, _handle_signal)
        signal.signal(signal.SIGTERM, _handle_signal)
    except ValueError:
        # Running outside main thread (e.g. unit test thread)
        pass

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    tracker = ProcessTreeTracker(pid=pid, process_name=process_name)

    # Prime psutil CPU counters
    psutil.cpu_percent(interval=None)
    tracker.sample()

    # Optional warmup delay before capture begins
    if delay_s > 0.0:
        warmup_end = time.monotonic() + delay_s
        while time.monotonic() < warmup_end and not stop_requested:
            if stop_file and stop_file.exists():
                stop_requested = True
                break
            if stop_on_exit and (pid is not None or process_name):
                _, _, _, alive = tracker.sample()
                if alive == 0:
                    stop_requested = True
                    break
            remaining = warmup_end - time.monotonic()
            if remaining > 0:
                time.sleep(min(0.25, remaining))

    rows_written = 0
    vram_samples: List[float] = []
    gpu_util_samples: List[float] = []
    temp_samples: List[float] = []
    proc_ram_samples: List[float] = []
    sys_ram_samples: List[float] = []

    capture_start = time.monotonic()
    next_tick = capture_start

    try:
        with output_csv.open("w", newline="", encoding="utf-8") as fp:
            writer = csv.writer(fp)
            writer.writerow(TELEMETRY_COLUMNS)
            fp.flush()

            while not stop_requested:
                now_mono = time.monotonic()
                elapsed = now_mono - capture_start
                if duration_s > 0.0 and elapsed > duration_s + 1e-6 and rows_written > 0:
                    break
                if stop_file and stop_file.exists():
                    break

                gpu = query_nvidia_smi(gpu_index=gpu_index)
                sys_cpu = psutil.cpu_percent(interval=None)
                vm = psutil.virtual_memory()
                sys_ram_used_mb = vm.used / (1024.0 * 1024.0)
                sys_ram_total_mb = vm.total / (1024.0 * 1024.0)
                proc_cpu, proc_rss_mb, proc_priv_mb, proc_alive = tracker.sample()

                ts_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
                row = [
                    ts_iso,
                    f"{elapsed:.3f}",
                    _fmt(gpu["gpu_util_pct"], 1),
                    _fmt(gpu["gpu_mem_util_pct"], 1),
                    _fmt(gpu["vram_used_mb"], 1),
                    _fmt(gpu["vram_total_mb"], 1),
                    _fmt(gpu["vram_free_mb"], 1),
                    _fmt(gpu["gpu_temp_c"], 2),
                    _fmt(gpu["gpu_power_w"], 2),
                    f"{sys_cpu:.2f}",
                    f"{sys_ram_used_mb:.2f}",
                    f"{sys_ram_total_mb:.2f}",
                    _fmt(proc_cpu, 2),
                    _fmt(proc_rss_mb, 2),
                    _fmt(proc_priv_mb, 2),
                    str(proc_alive),
                    pid, _qpc(),
                ]
                writer.writerow(row)
                fp.flush()
                rows_written += 1

                if gpu["vram_used_mb"] is not None:
                    vram_samples.append(gpu["vram_used_mb"])
                if gpu["gpu_util_pct"] is not None:
                    gpu_util_samples.append(gpu["gpu_util_pct"])
                if gpu["gpu_temp_c"] is not None:
                    temp_samples.append(gpu["gpu_temp_c"])
                if proc_rss_mb is not None:
                    proc_ram_samples.append(proc_rss_mb)
                sys_ram_samples.append(sys_ram_used_mb)

                if stop_on_exit and (pid is not None or process_name) and proc_alive == 0:
                    break

                next_tick += interval_s
                if duration_s > 0.0 and (next_tick - capture_start) > duration_s + 1e-6:
                    break

                while not stop_requested:
                    sleep_rem = next_tick - time.monotonic()
                    if sleep_rem <= 0.0:
                        break
                    if stop_file and stop_file.exists():
                        stop_requested = True
                        break
                    time.sleep(min(0.2, sleep_rem))
    finally:
        try:
            signal.signal(signal.SIGINT, old_sigint)
            signal.signal(signal.SIGTERM, old_sigterm)
        except ValueError:
            pass

    summary: Dict[str, object] = {
        "output_csv": str(output_csv),
        "samples": rows_written,
        "duration_actual_s": round(time.monotonic() - capture_start, 3),
        "vram_used_mean_mb": round(sum(vram_samples) / len(vram_samples), 2) if vram_samples else None,
        "vram_used_peak_mb": round(max(vram_samples), 2) if vram_samples else None,
        "gpu_util_mean_pct": round(sum(gpu_util_samples) / len(gpu_util_samples), 2) if gpu_util_samples else None,
        "gpu_temp_peak_c": round(max(temp_samples), 2) if temp_samples else None,
        "proc_ram_peak_mb": round(max(proc_ram_samples), 2) if proc_ram_samples else None,
        "sys_ram_peak_mb": round(max(sys_ram_samples), 2) if sys_ram_samples else None,
    }

    if summary_json is not None:
        summary_json.parent.mkdir(parents=True, exist_ok=True)
        summary_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    return summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="1Hz NVIDIA-SMI + psutil telemetry sidecar for Formula-Racing-Benchmark")
    parser.add_argument("--output", required=True, help="Output CSV path (e.g. system_telemetry.csv)")
    parser.add_argument("--pid", type=int, default=None, help="Target engine process PID")
    parser.add_argument("--process-name", default=None, help="Target engine executable name (e.g. FormulaBenchmarkURP.exe)")
    parser.add_argument("--delay", type=float, default=0.0, help="Warmup delay seconds before recording")
    parser.add_argument("--duration", type=float, default=60.0, help="Capture duration seconds (0 = until signal/exit)")
    parser.add_argument("--interval", type=float, default=1.0, help="Polling interval in seconds (default: 1.0)")
    parser.add_argument("--gpu-index", type=int, default=0, help="NVIDIA GPU index (default: 0)")
    parser.add_argument("--stop-file", default=None, help="Optional file path whose existence stops capture gracefully")
    parser.add_argument("--stop-on-exit", action="store_true", help="Stop automatically if target process exits")
    parser.add_argument("--summary-json", default=None, help="Optional path to save run telemetry summary JSON")

    args = parser.parse_args(argv)
    summary = run_telemetry_capture(
        output_csv=Path(args.output),
        duration_s=args.duration,
        delay_s=args.delay,
        interval_s=max(0.1, args.interval),
        pid=args.pid,
        process_name=args.process_name,
        gpu_index=args.gpu_index,
        stop_file=Path(args.stop_file) if args.stop_file else None,
        stop_on_exit=args.stop_on_exit,
        summary_json=Path(args.summary_json) if args.summary_json else None,
    )
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
