#!/usr/bin/env python3
"""
Publication-Grade Statistical Benchmark Analyzer & Chart Generator
for Formula-Racing-Benchmark (Unity 6 URP vs Unity 6 HDRP vs Unreal Engine 5).

Capabilities:
  - Parses PresentMon v1 (MsBetweenPresents) and PresentMon v2 (FrameTime/GPUBusy/CPUBusy) CSVs
  - Parses engine-internal engine_frames.csv (locked 12-column schema), system_telemetry.csv,
    and optional run_summary.json
  - Computes exact FPS / 1% Low / 0.1% Low / Median / P95 / P99 / Stutter Count metrics
  - Aggregates multi-repeat runs into mean +/- std and CV%
  - Computes per-engine ablation deltas (delta_gpu_ms, delta_fps, delta_1pct_low, delta_vram_mb)
  - Generates 300-DPI matplotlib charts whenever real completed runs exist
  - Emits Results/CSV/benchmark_master_table.csv, Results/CSV/ablation_deltas.csv,
    and Results/BENCHMARK_SUMMARY_AUTO.md with explicit metric-semantics footnotes
    and NOT_TESTED markers for every unexecuted matrix cell.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from Analysis.batch_evidence import Batch, require


ENGINES: List[Tuple[str, str, str]] = [
    ("unity_urp", "Unity 6 URP", "#0284c7"),
    ("unity_hdrp", "Unity 6 HDRP", "#7c3aed"),
    ("ue5", "Unreal Engine 5", "#d97706"),
]

ENGINE_LABELS: Dict[str, str] = {k: label for k, label, _ in ENGINES}
ENGINE_COLORS: Dict[str, str] = {k: color for k, _, color in ENGINES}

METRIC_SEMANTICS_NOTES: Dict[str, str] = {
    "unity_urp": (
        "FPS/FrameTime/Stutter from external PresentMon. "
        "Draw Calls = Unity Batches/SetPass Calls; Triangles = Unity Triangles Count; "
        "CPU/GPU internal times from ProfilerRecorder."
    ),
    "unity_hdrp": (
        "FPS/FrameTime/Stutter from external PresentMon. "
        "Draw Calls = Unity Batches/SetPass Calls; Triangles = Unity Triangles Count; "
        "CPU/GPU internal times from ProfilerRecorder."
    ),
    "ue5": (
        "FPS/FrameTime/Stutter from external PresentMon. "
        "Draw Calls = GNumDrawCallsRHI; Triangles = GNumPrimitivesDrawnRHI "
        "(CAUTION: when Nanite is enabled in Quality/Ultra tiers, RHI Primitives are NOT "
        "equivalent to traditional triangle counts and must NOT be compared 1:1 with Unity). "
        "CPU/GPU internal times from FApp/GRenderThreadTime/GGPUFrameTime."
    ),
}


def _to_float_series(df: pd.DataFrame, col_name: str) -> Optional[np.ndarray]:
    if col_name not in df.columns:
        return None
    s = pd.to_numeric(df[col_name], errors="coerce").dropna()
    if s.empty:
        return None
    return s.to_numpy(dtype=np.float64)


def _find_col(df: pd.DataFrame, candidates: Sequence[str]) -> Optional[str]:
    lower_map = {c.strip().lower(): c for c in df.columns}
    for cand in candidates:
        hit = lower_map.get(cand.lower())
        if hit is not None:
            return hit
    return None


def parse_presentmon_csv(csv_path: Path) -> Dict[str, Any]:
    """
    Parse PresentMon v1 or v2 CSV.
    - PresentMon v1: uses MsBetweenPresents (ms), optionally MsUntilRenderComplete, Dropped
    - PresentMon v2: uses FrameTime (ms), optionally CPUBusy, GPUBusy / GPUTime, DisplayLatency
    """
    df = pd.read_csv(csv_path, low_memory=False)
    df.columns = [str(c).strip() for c in df.columns]

    ft_col_v1 = _find_col(df, ["MsBetweenPresents", "msBetweenPresents"])
    ft_col_v2 = _find_col(df, ["FrameTime", "FrameTimeMs"])

    if ft_col_v2 is not None:
        fmt_version = "presentmon_v2"
        ft_col = ft_col_v2
    elif ft_col_v1 is not None:
        fmt_version = "presentmon_v1"
        ft_col = ft_col_v1
    else:
        raise ValueError(
            f"Unrecognized PresentMon CSV format in {csv_path}: "
            f"expected 'MsBetweenPresents' (v1) or 'FrameTime' (v2), found {list(df.columns)}"
        )

    ft_series = pd.to_numeric(df[ft_col], errors="coerce")
    valid_mask = ft_series.notna() & (ft_series > 0.0) & np.isfinite(ft_series)
    df_valid = df.loc[valid_mask].copy()
    frame_times = ft_series.loc[valid_mask].to_numpy(dtype=np.float64)

    time_col = _find_col(df_valid, ["TimeInSeconds", "CPUStartTime", "QPCTime"])
    timestamps = _to_float_series(df_valid, time_col) if time_col else None
    if timestamps is not None and len(timestamps) == len(frame_times):
        timestamps = timestamps - timestamps[0]
    else:
        timestamps = np.cumsum(frame_times) / 1000.0

    cpu_col = _find_col(df_valid, ["CPUBusy", "CPUFrameTime", "MsCPUBusy"])
    gpu_col = _find_col(df_valid, ["GPUBusy", "GPUTime", "MsGPUBusy", "MsUntilRenderComplete"])
    dropped_col = _find_col(df_valid, ["Dropped", "AllowsTearing"])

    cpu_ms = _to_float_series(df_valid, cpu_col) if cpu_col else None
    gpu_ms = _to_float_series(df_valid, gpu_col) if gpu_col else None

    dropped_count = 0
    if dropped_col and dropped_col.lower() == "dropped":
        dropped_vals = pd.to_numeric(df_valid[dropped_col], errors="coerce").fillna(0)
        dropped_count = int((dropped_vals != 0).sum())

    return {
        "format": fmt_version,
        "frame_times_ms": frame_times,
        "timestamps_s": timestamps,
        "cpu_busy_ms": cpu_ms,
        "gpu_busy_ms": gpu_ms,
        "dropped_frames": dropped_count,
        "sample_count": int(len(frame_times)),
    }


def parse_engine_frames_csv(csv_path: Path) -> Dict[str, Any]:
    """Parse locked 12-column engine_frames.csv defined in Configs/benchmark_matrix.json."""
    df = pd.read_csv(csv_path, low_memory=False)
    df.columns = [str(c).strip() for c in df.columns]

    ft = _to_float_series(df, "frame_time_ms")
    if ft is not None:
        ft = ft[(ft > 0.0) & np.isfinite(ft)]

    sim_t = _to_float_series(df, "sim_time_s")
    if sim_t is not None and len(sim_t) > 0:
        sim_t = sim_t - sim_t[0]

    return {
        "frame_times_ms": ft,
        "timestamps_s": sim_t,
        "cpu_time_ms": _to_float_series(df, "cpu_time_ms"),
        "gpu_time_ms": _to_float_series(df, "gpu_time_ms"),
        "render_thread_ms": _to_float_series(df, "render_thread_ms"),
        "draw_calls": _to_float_series(df, "draw_calls"),
        "triangles": _to_float_series(df, "triangles"),
        "ram_mb": _to_float_series(df, "ram_mb"),
        "vram_mb": _to_float_series(df, "vram_mb"),
        "speed_kmh": _to_float_series(df, "speed_kmh"),
    }


def parse_system_telemetry_csv(csv_path: Path) -> Dict[str, Optional[float]]:
    """Parse 1Hz nvidia-smi + psutil telemetry sidecar CSV."""
    df = pd.read_csv(csv_path, low_memory=False)
    df.columns = [str(c).strip() for c in df.columns]

    def _stats(col: str) -> Tuple[Optional[float], Optional[float]]:
        arr = _to_float_series(df, col)
        if arr is None or len(arr) != len(df) or not np.all(np.isfinite(arr) & (arr >= 0)):
            return None, None
        return float(np.mean(arr)), float(np.max(arr))

    vram_mean, vram_peak = _stats("vram_used_mb")
    proc_ram_mean, proc_ram_peak = _stats("proc_ram_rss_mb")
    sys_ram_mean, sys_ram_peak = _stats("sys_ram_used_mb")
    gpu_util_mean, gpu_util_peak = _stats("gpu_util_pct")
    gpu_temp_mean, gpu_temp_peak = _stats("gpu_temp_c")
    gpu_power_mean, gpu_power_peak = _stats("gpu_power_w")
    sys_cpu_mean, _ = _stats("sys_cpu_pct")
    proc_cpu_mean, _ = _stats("proc_cpu_pct")

    return {
        "vram_mean_mb": vram_mean,
        "vram_peak_mb": vram_peak,
        "ram_mean_mb": proc_ram_mean,
        "ram_peak_mb": proc_ram_peak,
        "sys_ram_mean_mb": sys_ram_mean,
        "sys_ram_peak_mb": sys_ram_peak,
        "gpu_util_mean_pct": gpu_util_mean,
        "gpu_util_peak_pct": gpu_util_peak,
        "gpu_temp_mean_c": gpu_temp_mean,
        "gpu_temp_peak_c": gpu_temp_peak,
        "gpu_power_mean_w": gpu_power_mean,
        "gpu_power_peak_w": gpu_power_peak,
        "sys_cpu_mean_pct": sys_cpu_mean,
        "proc_cpu_mean_pct": proc_cpu_mean,
    }


def compute_frame_metrics(
    frame_times_ms: Sequence[float] | np.ndarray,
    stutter_threshold_ms: float = 33.33,
    stutter_spike_factor: float = 2.0,
) -> Dict[str, float]:
    """
    Exact frame-time and FPS statistics per Formula-Racing-Benchmark protocol:
      - Average FPS     = 1000 / mean(ft)
      - 1% Low FPS      = 1000 / percentile(ft, 99)
      - 0.1% Low FPS    = 1000 / percentile(ft, 99.9)
      - Stutter Count   = count((ft > stutter_threshold_ms) | (ft > stutter_spike_factor * median_ft))
    """
    ft = np.asarray(frame_times_ms, dtype=np.float64)
    ft = ft[np.isfinite(ft) & (ft > 0.0)]
    if ft.size == 0:
        raise ValueError("Cannot compute frame metrics from empty frame_times_ms array.")

    mean_ft = float(np.mean(ft))
    median_ft = float(np.median(ft))
    p95_ft = float(np.percentile(ft, 95.0))
    p99_ft = float(np.percentile(ft, 99.0))
    p999_ft = float(np.percentile(ft, 99.9))
    std_ft = float(np.std(ft, ddof=1)) if ft.size > 1 else 0.0

    avg_fps = 1000.0 / mean_ft
    fps_1pct_low = 1000.0 / p99_ft
    fps_01pct_low = 1000.0 / p999_ft

    stutter_mask = (ft > stutter_threshold_ms) | (ft > (stutter_spike_factor * median_ft))
    stutter_count = int(np.sum(stutter_mask))
    stutter_pct = 100.0 * stutter_count / float(ft.size)

    return {
        "frame_count": int(ft.size),
        "avg_fps": avg_fps,
        "fps_1pct_low": fps_1pct_low,
        "fps_01pct_low": fps_01pct_low,
        "avg_frame_time_ms": mean_ft,
        "median_frame_time_ms": median_ft,
        "std_frame_time_ms": std_ft,
        "p95_frame_time_ms": p95_ft,
        "p99_frame_time_ms": p99_ft,
        "p999_frame_time_ms": p999_ft,
        "stutter_count": stutter_count,
        "stutter_pct": stutter_pct,
    }


def analyze_single_run_dir(
    run_dir: Path, meta: dict, stutter_threshold_ms: float, stutter_spike_factor: float,
) -> Dict[str, Any]:
    """Analyze validated, cropped PresentMon frames only. Engine counters are diagnostics."""
    from Benchmark.validate_capture import validate_capture

    ft = np.asarray(validate_capture(run_dir, meta), dtype=float)
    if ft.ndim != 1 or not len(ft) or not np.all(np.isfinite(ft) & (ft > 0)):
        raise ValueError("Invalid PresentMon window")
    metrics = compute_frame_metrics(ft, stutter_threshold_ms, stutter_spike_factor)
    eng = parse_engine_frames_csv(run_dir / "engine_frames.csv")
    tel = parse_system_telemetry_csv(run_dir / "system_telemetry_window.csv")

    def counter(name: str, reducer=np.mean) -> Optional[float]:
        values = eng[name]
        if (values is None or len(values) != len(eng["frame_times_ms"])
                or not np.all(np.isfinite(values) & (values > 0))):
            return None
        return float(reducer(values))

    metrics.update(tel)
    metrics.update({
        "run_dir": str(run_dir),
        "run_id": meta["run_id"],
        "frame_time_source": meta["source"],
        "cpu_time_ms": counter("cpu_time_ms"),
        "gpu_time_ms": counter("gpu_time_ms"),
        "render_thread_ms": counter("render_thread_ms"),
        "draw_calls_mean": counter("draw_calls"),
        "triangles_mean": counter("triangles"),
        "engine_vram_peak_mb": counter("vram_mb", np.max),
        "engine_ram_peak_mb": counter("ram_mb", np.max),
        "_series_ft_ms": ft,
        "_series_t_s": np.cumsum(ft) / 1000.0,
    })
    if meta["suite"] == "ablation":
        summary = json.loads((run_dir / "run_summary.json").read_text(encoding="utf-8-sig"))
        evidence = summary.get("ablation_evidence")
        if evidence is None:
            # A manual frame inspection may be recorded without touching sealed data.
            review_path = run_dir / "ablation_review.json"
            review = json.loads(review_path.read_text(encoding="utf-8-sig"))
            require(review, {"run_id": meta["run_id"], "summary_sha256": meta["sha256"]["run_summary.json"]})
            from Benchmark.validate_capture import digest
            artifact = run_dir / "feature_capture.png"
            if not review.get("reviewer") or digest(artifact) != review.get("capture_sha256"):
                raise ValueError("Unbound ablation review")
            from PIL import Image
            with Image.open(artifact) as frame:
                if frame.format != "PNG":
                    raise ValueError("Invalid feature capture")
                frame.verify()
            evidence = review["ablation_evidence"]
        require(evidence, {"verified": True, "flag": meta["config"]["ablation"]})
        actual = evidence["effective_features"]
        if not isinstance(actual, dict) or not actual or not all(type(v) is bool for v in actual.values()):
            raise ValueError("Missing effective feature states")
        metrics["_evidence"] = evidence
    return metrics


AGGREGATED_METRIC_KEYS = [
    "avg_fps",
    "fps_1pct_low",
    "fps_01pct_low",
    "avg_frame_time_ms",
    "median_frame_time_ms",
    "p95_frame_time_ms",
    "p99_frame_time_ms",
    "p999_frame_time_ms",
    "cpu_time_ms",
    "gpu_time_ms",
    "render_thread_ms",
    "stutter_count",
    "stutter_pct",
    "vram_peak_mb",
    "vram_mean_mb",
    "ram_peak_mb",
    "ram_mean_mb",
    "engine_vram_peak_mb",
    "engine_ram_peak_mb",
    "sys_ram_peak_mb",
    "gpu_temp_peak_c",
    "gpu_util_mean_pct",
    "gpu_power_mean_w",
    "draw_calls_mean",
    "triangles_mean",
]


def aggregate_repeats(run_metrics_list: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Aggregate 1..N repeated runs into mean, sample std (ddof=1), and CV%."""
    if not run_metrics_list:
        raise ValueError("run_metrics_list cannot be empty")

    if len({r.get("frame_time_source") for r in run_metrics_list}) != 1:
        raise ValueError("Mixed frame time sources")
    if any(r.get("_evidence") != run_metrics_list[0].get("_evidence") for r in run_metrics_list):
        raise ValueError("Different effective features across repeats")
    agg: Dict[str, Any] = {
        "_evidence": run_metrics_list[0].get("_evidence"),
        "run_ids": ",".join(r.get("run_id", "") for r in run_metrics_list),
        "n_runs": len(run_metrics_list),
        "frame_time_source": run_metrics_list[0].get("frame_time_source", "unknown"),
    }

    for key in AGGREGATED_METRIC_KEYS:
        vals = [
            float(r[key])
            for r in run_metrics_list
            if r.get(key) is not None and not (isinstance(r[key], float) and math.isnan(r[key]))
        ]
        if len(vals) != len(run_metrics_list):
            agg[f"{key}_mean"] = None
            agg[f"{key}_std"] = None
            agg[f"{key}_cv_pct"] = None
            continue
        arr = np.asarray(vals, dtype=np.float64)
        mean_v = float(np.mean(arr))
        std_v = float(np.std(arr, ddof=1)) if arr.size > 1 else None
        cv_v = (100.0 * std_v / abs(mean_v)) if std_v is not None and abs(mean_v) > 1e-12 else None
        agg[f"{key}_mean"] = mean_v
        agg[f"{key}_std"] = std_v
        agg[f"{key}_cv_pct"] = cv_v

    # Retain first run's time series for representative curve plotting
    agg["_series_ft_ms"] = run_metrics_list[0].get("_series_ft_ms")
    agg["_series_t_s"] = run_metrics_list[0].get("_series_t_s")
    return agg


def _valid_pair(rec: dict, base: dict, case: dict) -> bool:
    if not case.get("supported", True) or rec.get("batch_id") != base.get("batch_id"):
        return False
    flag = case["flag"]
    for row, expected in ((base, "none"), (rec, flag)):
        proof = row.get("_evidence") or {}
        if proof.get("verified") is not True or proof.get("flag") != expected:
            return False
    if flag == "none":
        return rec is base
    before = (base.get("_evidence") or {}).get("effective_features", {})
    evidence = rec.get("_evidence") or {}
    after = evidence.get("effective_features", {})
    changed = evidence.get("changed_features", [])
    if (not before or before.keys() != after.keys() or not isinstance(changed, list)
            or not changed or not all(isinstance(k, str) for k in changed)):
        return False
    actual = {k for k in before if before[k] != after[k]}
    # Names follow the CLI (no_ssao -> ssao). Composite flags have two targets.
    targets = {
        "no_nanite_vsm": {"nanite", "vsm"},
        "no_lumen_both": {"lumen_gi", "lumen_refl"},
        "hwrt_on": {"hwrt"},
    }.get(flag, {flag.removeprefix("no_")})
    if rec.get("engine") == "unity_hdrp" and flag == "no_probes":
        targets.add("planar_reflection")
    return (actual == set(changed) and len(actual) == len(changed)
            and targets.issubset(actual)
            and all(after[k] is (flag == "hwrt_on") for k in targets)
            and (case.get("coupled", False) or len(actual) == 1))


def compute_ablation_deltas(
    ablation_results_by_key: Dict[Tuple[str, str], Dict[str, Any]],
    ablation_config: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Compute ablation deltas relative to each engine's baseline (`flag == "none"`):
      - delta_gpu_ms   = case_gpu_ms - base_gpu_ms (negative means GPU time saved)
      - delta_ft_ms    = case_ft_ms  - base_ft_ms
      - delta_fps      = case_fps    - base_fps    (positive means FPS gained)
      - delta_1pct_low = case_1pct   - base_1pct
      - delta_vram_mb  = case_vram   - base_vram   (negative means VRAM saved)
    """
    rows: List[Dict[str, Any]] = []
    for engine_key, engine_label, _ in ENGINES:
        eng_cfg = ablation_config.get(engine_key)
        if not eng_cfg:
            continue
        cases = eng_cfg.get("cases", [])
        base_case = next((c for c in cases if c.get("flag") == "none"), None)
        base_rec = ablation_results_by_key.get((engine_key, base_case["id"])) if base_case else None
        base_ready = base_rec is not None and base_rec.get("status") == "COMPLETED"

        for case in cases:
            cid = str(case["id"])
            flag = str(case["flag"])
            coupled = bool(case.get("coupled", False))
            desc = str(case.get("description", ""))
            rec = ablation_results_by_key.get((engine_key, cid))
            case_ready = rec is not None and rec.get("status") == "COMPLETED"

            def _sub(a: Optional[float], b: Optional[float]) -> Optional[float]:
                if a is None or b is None:
                    return None
                return a - b

            if case_ready and base_ready and _valid_pair(rec, base_rec, case):
                c_gpu = rec.get("gpu_time_ms_mean")
                b_gpu = base_rec.get("gpu_time_ms_mean")
                c_ft = rec.get("avg_frame_time_ms_mean")
                b_ft = base_rec.get("avg_frame_time_ms_mean")
                c_fps = rec.get("avg_fps_mean")
                b_fps = base_rec.get("avg_fps_mean")
                c_1p = rec.get("fps_1pct_low_mean")
                b_1p = base_rec.get("fps_1pct_low_mean")
                c_vram = rec.get("vram_peak_mb_mean")
                b_vram = base_rec.get("vram_peak_mb_mean")

                rows.append({
                    "engine": engine_key,
                    "engine_label": engine_label,
                    "case_id": cid,
                    "batch_id": (rec or {}).get("batch_id"),
                    "flag": flag,
                    "coupled": coupled,
                    "status": "COMPLETED",
                    "description": desc,
                    "avg_fps": c_fps,
                    "fps_1pct_low": c_1p,
                    "gpu_time_ms": c_gpu,
                    "avg_frame_time_ms": c_ft,
                    "vram_peak_mb": c_vram,
                    "delta_gpu_ms": _sub(c_gpu, b_gpu),
                    "delta_ft_ms": _sub(c_ft, b_ft),
                    "delta_fps": _sub(c_fps, b_fps),
                    "delta_1pct_low": _sub(c_1p, b_1p),
                    "delta_vram_mb": _sub(c_vram, b_vram),
                })
            else:
                rows.append({
                    "engine": engine_key,
                    "engine_label": engine_label,
                    "case_id": cid,
                    "batch_id": (rec or {}).get("batch_id"),
                    "flag": flag,
                    "coupled": coupled,
                    "status": "NOT_TESTED",
                    "description": desc,
                    "avg_fps": None,
                    "fps_1pct_low": None,
                    "gpu_time_ms": None,
                    "avg_frame_time_ms": None,
                    "vram_peak_mb": None,
                    "delta_gpu_ms": None,
                    "delta_ft_ms": None,
                    "delta_fps": None,
                    "delta_1pct_low": None,
                    "delta_vram_mb": None,
                })
    return rows


def _read_cell(batch: Batch, row: dict, rules: dict, repeats: int,
               stutter_ms: float, stutter_factor: float) -> dict:
    engine, test_id = row["engine"], row["test_id"]
    entries = batch.entries(engine, test_id)
    if not entries:
        raise ValueError("No ledger entry")
    if any(e.get("status") != "COMPLETED" for e in entries):
        raise ValueError("At least one planned run did not complete, see batch ledger")
    if row["cpu_sim_load"]:
        raise ValueError("Synthetic load is engine-specific, retained for diagnostics only")
    directory = batch.root / engine / test_id
    expected = {f"run_{i}" for i in range(1, repeats + 1)}
    if (len(entries) != repeats or {e.get("repeat") for e in entries} != set(range(1, repeats + 1))
            or {p.name for p in directory.glob("run_*")} != expected):
        raise ValueError("Missing, extra or duplicate repeats")
    width, height = map(int, row["resolution"].split("x"))
    config = {k: row[k] for k in ("suite", "experiment", "weather", "cars", "camera",
                                   "quality", "ablation", "cpu_sim_load")}
    config.update(id=test_id, width=width, height=height, capture_shots=0, repeats=repeats,
                  scenario={1: "single_tt", 5: "pack_5", 10: "pack_10", 22: "grid_22"}[row["cars"]])
    parsed = []
    for i, entry in enumerate(sorted(entries, key=lambda e: e["repeat"]), 1):
        run_dir = directory / f"run_{i}"
        meta = batch.check(run_dir, entry, {
            "engine": engine, "test_id": test_id, "repeat": i, "suite": row["suite"],
            "experiment": row["experiment"], "seed": rules["fixed_seed"],
            "warmup_seconds": rules["warmup_seconds"], "duration_seconds": rules["capture_seconds"],
            "source": "PresentMon", "pm_exit_code": 0, "sidecar_exit_code": 0,
        }, config)
        parsed.append(analyze_single_run_dir(run_dir, meta, stutter_ms, stutter_factor))
    return aggregate_repeats(parsed)


def _fmt_mean_sd(mean_v: Optional[float], std_v: Optional[float], n_runs: int, decimals: int = 1) -> str:
    if mean_v is None:
        return "NOT_TESTED"
    if n_runs > 1 and std_v is not None:
        return f"{mean_v:.{decimals}f} ± {std_v:.{decimals}f}"
    return f"{mean_v:.{decimals}f}"


def _setup_mpl_style() -> None:
    plt.rcParams.update({
        "figure.facecolor": "#ffffff",
        "axes.facecolor": "#f8fafc",
        "axes.edgecolor": "#cbd5e1",
        "axes.grid": True,
        "grid.color": "#e2e8f0",
        "grid.linestyle": "--",
        "grid.alpha": 0.8,
        "font.size": 10,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.labelsize": 10,
        "legend.frameon": True,
        "legend.facecolor": "#ffffff",
        "legend.edgecolor": "#cbd5e1",
    })


def generate_charts(
    master_rows: List[Dict[str, Any]],
    ablation_deltas: List[Dict[str, Any]],
    charts_dir: Path,
) -> List[Path]:
    """Generate high-DPI (300 DPI) matplotlib charts for any completed datasets."""
    _setup_mpl_style()
    charts_dir.mkdir(parents=True, exist_ok=True)
    generated: List[Path] = []

    completed_core = [r for r in master_rows if r["suite"] == "core" and r["status"] == "COMPLETED"]
    if not completed_core and not any(a["status"] == "COMPLETED" for a in ablation_deltas):
        return generated

    # 1. Core FPS Comparison Bar Chart (with 60 / 90 / 120 FPS target lines)
    if completed_core:
        test_ids = []
        for r in completed_core:
            if r["test_id"] not in test_ids:
                test_ids.append(r["test_id"])

        fig, ax = plt.subplots(figsize=(max(10, 1.4 * len(test_ids)), 6))
        x = np.arange(len(test_ids))
        width = 0.25

        for idx, (ekey, elabel, ecolor) in enumerate(ENGINES):
            offset = (idx - 1) * width
            avgs = []
            sds = []
            low1s = []
            for tid in test_ids:
                match = next((r for r in completed_core if r["engine"] == ekey and r["test_id"] == tid), None)
                if match and match["avg_fps_mean"] is not None:
                    avgs.append(match["avg_fps_mean"])
                    sds.append(match["avg_fps_std"] if match["avg_fps_std"] is not None else np.nan)
                    low1s.append(match["fps_1pct_low_mean"] or np.nan)
                else:
                    avgs.append(np.nan)
                    sds.append(np.nan)
                    low1s.append(np.nan)
            if not np.any(np.isfinite(avgs)):
                continue
            bars = ax.bar(x + offset, avgs, width, label=f"{elabel} (Avg FPS)", color=ecolor, alpha=0.88)
            valid_sd = np.isfinite(sds)
            if valid_sd.any():
                ax.errorbar((x + offset)[valid_sd], np.asarray(avgs)[valid_sd],
                            yerr=np.asarray(sds)[valid_sd], fmt="none", ecolor="black", capsize=3)
            valid_low_x = [xi + offset for xi, lv in zip(x, low1s) if not np.isnan(lv)]
            valid_low_y = [lv for lv in low1s if not np.isnan(lv)]
            if valid_low_x:
                ax.scatter(valid_low_x, valid_low_y, color="#0f172a", marker="D", s=26, zorder=5,
                           label=f"{elabel} (1% Low)" if idx == 0 else None)
            for b, val in zip(bars, avgs):
                if val > 0:
                    ax.text(b.get_x() + b.get_width() / 2.0, val + 2.0, f"{val:.0f}", ha="center", va="bottom", fontsize=7.5)

        for target_fps, col in [(60, "#dc2626"), (90, "#ea580c"), (120, "#16a34a")]:
            ax.axhline(target_fps, linestyle="--", linewidth=1.2, color=col, alpha=0.85, label=f"{target_fps} FPS Target")

        ax.set_title("Core Benchmark Matrix — Average FPS & 1% Low FPS (Diamonds)")
        ax.set_ylabel("Frames Per Second (FPS)")
        ax.set_xticks(x)
        ax.set_xticklabels(test_ids, rotation=28, ha="right", fontsize=8.5)
        ax.legend(ncol=3, fontsize=8, loc="upper right")
        fig.tight_layout()
        out_p = charts_dir / "fps_comparison_core.png"
        fig.savefig(out_p, dpi=300)
        plt.close(fig)
        generated.append(out_p)

    # 2. Frame Time Curves for key completed core scenarios
    by_tid: Dict[str, List[Dict[str, Any]]] = {}
    for r in completed_core:
        if r.get("_series_ft_ms") is not None and len(r["_series_ft_ms"]) > 1:
            by_tid.setdefault(r["test_id"], []).append(r)

    for tid, recs in by_tid.items():
        fig, ax = plt.subplots(figsize=(11, 4.8))
        for r in recs:
            ekey = r["engine"]
            ft = r["_series_ft_ms"]
            t_s = r["_series_t_s"]
            if t_s is None or len(t_s) != len(ft):
                t_s = np.cumsum(ft) / 1000.0
            ax.plot(t_s, ft, label=f"{ENGINE_LABELS[ekey]} (run 1, {np.mean(ft):.2f} ms)",
                    color=ENGINE_COLORS[ekey], linewidth=1.0, alpha=0.88)

        for ms_val, lbl, col in [
            (8.33, "120 FPS (8.33 ms)", "#16a34a"),
            (11.11, "90 FPS (11.11 ms)", "#ea580c"),
            (16.67, "60 FPS (16.67 ms)", "#dc2626"),
            (33.33, "Stutter Threshold (33.33 ms)", "#991b1b"),
        ]:
            ax.axhline(ms_val, linestyle=":", linewidth=1.1, color=col, label=lbl)

        ax.set_title(f"Frame Time Curve — {tid}")
        ax.set_xlabel("Cumulative Present Interval (s)")
        ax.set_ylabel("Frame Time (ms)")
        ax.legend(ncol=3, fontsize=8, loc="upper right")
        fig.tight_layout()
        out_p = charts_dir / f"frametime_curves_{tid}.png"
        fig.savefig(out_p, dpi=300)
        plt.close(fig)
        generated.append(out_p)

    # 3. VRAM & RAM Budget Comparison Chart (6.5 GB / 8.0 GB VRAM & 8.0 GB RAM lines)
    mem_rows = [r for r in completed_core if r.get("vram_peak_mb_mean") is not None or r.get("ram_peak_mb_mean") is not None]
    if mem_rows:
        test_ids = []
        for r in mem_rows:
            if r["test_id"] not in test_ids:
                test_ids.append(r["test_id"])

        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(max(12, 1.8 * len(test_ids)), 5.4))
        x = np.arange(len(test_ids))
        width = 0.25

        for idx, (ekey, elabel, ecolor) in enumerate(ENGINES):
            offset = (idx - 1) * width
            vrams = []
            rams = []
            for tid in test_ids:
                match = next((r for r in mem_rows if r["engine"] == ekey and r["test_id"] == tid), None)
                vrams.append((match["vram_peak_mb_mean"] / 1024.0) if (match and match["vram_peak_mb_mean"] is not None) else np.nan)
                rams.append((match["ram_peak_mb_mean"] / 1024.0) if (match and match["ram_peak_mb_mean"] is not None) else np.nan)
            ax1.bar(x + offset, vrams, width, label=elabel, color=ecolor, alpha=0.88)
            ax2.bar(x + offset, rams, width, label=elabel, color=ecolor, alpha=0.88)

        ax1.axhline(6.5, linestyle="--", color="#ea580c", linewidth=1.3, label="Target Budget (6.5 GiB)")
        ax1.axhline(8.0, linestyle="-", color="#dc2626", linewidth=1.4, label="RTX 4070 Ceiling (8.0 GiB)")
        ax1.set_title("Device-wide VRAM peak per run (GiB, mean)")
        ax1.set_ylabel("VRAM (GiB)")
        ax1.set_xticks(x)
        ax1.set_xticklabels(test_ids, rotation=28, ha="right", fontsize=8)
        ax1.legend(fontsize=8)

        ax2.axhline(8.0, linestyle="--", color="#dc2626", linewidth=1.3, label="Process RAM Budget (8.0 GiB)")
        ax2.set_title("Process RSS peak per run (GiB, mean)")
        ax2.set_ylabel("RAM (GiB)")
        ax2.set_xticks(x)
        ax2.set_xticklabels(test_ids, rotation=28, ha="right", fontsize=8)
        ax2.legend(fontsize=8)

        fig.tight_layout()
        out_p = charts_dir / "vram_ram_comparison.png"
        fig.savefig(out_p, dpi=300)
        plt.close(fig)
        generated.append(out_p)

    # 4. Car Count Scaling Curves (1 / 5 / 10 / 22 cars, sunny_noon balanced 1920x1200)
    scaling_ids = {"EXP_A_BASE_1CAR": 1, "EXP_SCALE_5CAR": 5, "EXP_SCALE_10CAR": 10, "EXP_A_BASE_22CAR": 22}
    scaling_rows = [r for r in completed_core if r["test_id"] in scaling_ids]
    if scaling_rows:
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.8))
        for ekey, elabel, ecolor in ENGINES:
            pts = sorted(
                [(scaling_ids[r["test_id"]], r) for r in scaling_rows if r["engine"] == ekey],
                key=lambda item: item[0],
            )
            if not pts:
                continue
            xs = [p[0] for p in pts]
            fps_avg = [p[1]["avg_fps_mean"] for p in pts]
            fps_1p = [p[1]["fps_1pct_low_mean"] for p in pts]
            ft_avg = [p[1]["avg_frame_time_ms_mean"] for p in pts]
            ax1.plot(xs, fps_avg, marker="o", linewidth=2.0, color=ecolor, label=f"{elabel} Avg")
            ax1.plot(xs, fps_1p, marker="s", linestyle="--", linewidth=1.3, color=ecolor, alpha=0.75, label=f"{elabel} 1% Low")
            ax2.plot(xs, ft_avg, marker="o", linewidth=2.0, color=ecolor, label=elabel)

        for target_fps, col in [(60, "#dc2626"), (90, "#ea580c"), (120, "#16a34a")]:
            ax1.axhline(target_fps, linestyle=":", color=col, alpha=0.7)
        ax1.set_title("Multi-Car Scaling — FPS (1 / 5 / 10 / 22 Cars)")
        ax1.set_xlabel("Car Count")
        ax1.set_ylabel("FPS")
        ax1.set_xticks([1, 5, 10, 22])
        ax1.legend(fontsize=7.5, ncol=2)

        ax2.axhline(11.11, linestyle=":", color="#ea580c", label="90 FPS (11.11 ms)")
        ax2.axhline(16.67, linestyle=":", color="#dc2626", label="60 FPS (16.67 ms)")
        ax2.set_title("Multi-Car Scaling — Avg Frame Time (ms)")
        ax2.set_xlabel("Car Count")
        ax2.set_ylabel("Frame Time (ms)")
        ax2.set_xticks([1, 5, 10, 22])
        ax2.legend(fontsize=8)

        fig.tight_layout()
        out_p = charts_dir / "car_scaling_curves.png"
        fig.savefig(out_p, dpi=300)
        plt.close(fig)
        generated.append(out_p)

    # 5. Quality Tier Comparison (performance / balanced / quality / ultra)
    tiers_order = ["performance", "balanced", "quality", "ultra"]
    by_workload = {}
    for r in completed_core:
        key = tuple(r[k] for k in ("weather", "cars", "camera", "resolution", "cpu_sim_load"))
        by_workload.setdefault(key, []).append(r)
    for key, tier_rows in by_workload.items():
        present_tiers = [t for t in tiers_order if any(r["quality"] == t for r in tier_rows)]
        if not any(len({r["quality"] for r in tier_rows if r["engine"] == e}) >= 2 for e in ENGINE_LABELS):
            continue
        fig, ax = plt.subplots(figsize=(9.5, 5.0))
        x = np.arange(len(present_tiers))
        width = 0.25
        for idx, (ekey, elabel, ecolor) in enumerate(ENGINES):
            offset = (idx - 1) * width
            vals = []
            for t in present_tiers:
                t_recs = [r["avg_fps_mean"] for r in tier_rows if r["engine"] == ekey and r["quality"] == t and r["avg_fps_mean"]]
                vals.append(t_recs[0] if len(t_recs) == 1 else np.nan)
            ax.bar(x + offset, vals, width, label=elabel, color=ecolor, alpha=0.88)

        for target_fps, col in [(60, "#dc2626"), (90, "#ea580c"), (120, "#16a34a")]:
            ax.axhline(target_fps, linestyle="--", linewidth=1.1, color=col, alpha=0.8)
        weather, cars, camera, resolution, load = key
        ax.set_title(f"Quality tiers — {weather}, {cars} cars, {camera}, {resolution}, CPU load {load}")
        ax.set_ylabel("Average FPS")
        ax.set_xticks(x)
        ax.set_xticklabels([t.capitalize() for t in present_tiers])
        ax.legend(fontsize=8.5)
        fig.tight_layout()
        out_p = charts_dir / ("quality_tier_comparison_" + "_".join(map(str, key)) + ".png")
        fig.savefig(out_p, dpi=300)
        plt.close(fig)
        generated.append(out_p)

    # 6. Ablation Waterfall / Delta Charts per engine
    for ekey, elabel, _ in ENGINES:
        eng_ab = [
            a for a in ablation_deltas
            if a["engine"] == ekey and a["status"] == "COMPLETED" and a["flag"] != "none"
        ]
        if not eng_ab:
            continue

        labels = [
            f"{a['flag']} [COUPLED]" if a["coupled"] else a["flag"]
            for a in eng_ab
        ]
        # Never mix GPU time and external frame intervals on one axis.
        use_gpu = all(a["delta_gpu_ms"] is not None for a in eng_ab)
        deltas_ms = [a["delta_gpu_ms" if use_gpu else "delta_ft_ms"] for a in eng_ab]
        deltas_fps = [a["delta_fps"] for a in eng_ab]

        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, max(4.5, 0.6 * len(eng_ab) + 1.8)))
        y = np.arange(len(labels))
        colors_ms = ["#16a34a" if v < 0 else "#dc2626" for v in deltas_ms]
        colors_fps = ["#16a34a" if v > 0 else "#dc2626" for v in deltas_fps]

        ax1.barh(y, deltas_ms, color=colors_ms, alpha=0.88)
        ax1.axvline(0.0, color="#0f172a", linewidth=1.0)
        ax1.set_yticks(y)
        ax1.set_yticklabels(labels, fontsize=8.5)
        ax1.invert_yaxis()
        ax1.set_xlabel("Delta GPU Time (ms)" if use_gpu else "Delta Frame Time (ms)")
        ax1.set_title(f"{elabel} Ablation — Time Delta vs Baseline (Negative = Faster)")

        ax2.barh(y, deltas_fps, color=colors_fps, alpha=0.88)
        ax2.axvline(0.0, color="#0f172a", linewidth=1.0)
        ax2.set_yticks(y)
        ax2.set_yticklabels(labels, fontsize=8.5)
        ax2.invert_yaxis()
        ax2.set_xlabel("Delta Average FPS")
        ax2.set_title(f"{elabel} Ablation — FPS Delta vs Baseline (Positive = Faster)")

        fig.tight_layout()
        out_p = charts_dir / f"ablation_waterfall_{ekey}.png"
        fig.savefig(out_p, dpi=300)
        plt.close(fig)
        generated.append(out_p)

    return generated


MASTER_CSV_COLUMNS = [
    "batch_id",
    "run_ids",
    "reason",
    "expected_runs",
    "engine_vram_peak_mb_mean",
    "engine_ram_peak_mb_mean",
    "sys_ram_peak_mb_mean",
    "engine",
    "engine_label",
    "suite",
    "experiment",
    "test_id",
    "weather",
    "cars",
    "camera",
    "quality",
    "ablation",
    "resolution",
    "cpu_sim_load",
    "status",
    "n_runs",
    "frame_time_source",
    "avg_fps_mean",
    "avg_fps_std",
    "avg_fps_cv_pct",
    "fps_1pct_low_mean",
    "fps_1pct_low_std",
    "fps_01pct_low_mean",
    "fps_01pct_low_std",
    "avg_frame_time_ms_mean",
    "avg_frame_time_ms_std",
    "median_frame_time_ms_mean",
    "p95_frame_time_ms_mean",
    "p99_frame_time_ms_mean",
    "cpu_time_ms_mean",
    "gpu_time_ms_mean",
    "render_thread_ms_mean",
    "stutter_count_mean",
    "stutter_pct_mean",
    "vram_peak_mb_mean",
    "vram_mean_mb_mean",
    "ram_peak_mb_mean",
    "ram_mean_mb_mean",
    "gpu_temp_peak_c_mean",
    "gpu_util_mean_pct_mean",
    "draw_calls_mean_mean",
    "triangles_mean_mean",
    "metric_semantics_note",
]

ABLATION_CSV_COLUMNS = [
    "batch_id",
    "engine",
    "engine_label",
    "case_id",
    "flag",
    "coupled",
    "status",
    "description",
    "avg_fps",
    "fps_1pct_low",
    "gpu_time_ms",
    "avg_frame_time_ms",
    "vram_peak_mb",
    "delta_gpu_ms",
    "delta_ft_ms",
    "delta_fps",
    "delta_1pct_low",
    "delta_vram_mb",
]


def _csv_val(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return ""
        return f"{val:.4f}"
    return str(val)


def write_master_and_ablation_csvs(
    master_rows: List[Dict[str, Any]],
    ablation_deltas: List[Dict[str, Any]],
    csv_dir: Path,
) -> Tuple[Path, Path]:
    csv_dir.mkdir(parents=True, exist_ok=True)
    master_path = csv_dir / "benchmark_master_table.csv"
    ablation_path = csv_dir / "ablation_deltas.csv"

    with master_path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.writer(fp)
        writer.writerow(MASTER_CSV_COLUMNS)
        for r in master_rows:
            writer.writerow([_csv_val(r.get(col)) for col in MASTER_CSV_COLUMNS])

    with ablation_path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.writer(fp)
        writer.writerow(ABLATION_CSV_COLUMNS)
        for a in ablation_deltas:
            writer.writerow([_csv_val(a.get(col)) for col in ABLATION_CSV_COLUMNS])

    return master_path, ablation_path


def write_markdown_summary(
    master_rows: List[Dict[str, Any]],
    ablation_deltas: List[Dict[str, Any]],
    ablation_config: Dict[str, Any],
    charts: List[Path],
    results_dir: Path,
) -> Path:
    """Write Results/BENCHMARK_SUMMARY_AUTO.md with real data + explicit NOT_TESTED markers."""
    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    completed_count = sum(1 for r in master_rows if r["status"] == "COMPLETED")
    total_count = len(master_rows)

    lines: List[str] = [
        "# Formula-Racing-Benchmark — 自动统计汇总附录 (`BENCHMARK_SUMMARY_AUTO.md`)",
        "",
        f"> 数据批次 `{master_rows[0]['batch_id'] if master_rows else ''}`。每项纳入的 run_id 和排除原因见主表 CSV。",
        f"> 生成时间：`{now_utc}`  ",
        f"> 已实测完成矩阵单元：**{completed_count} / {total_count}**（所有未执行或引擎未安装的条目均严格标注为 `NOT_TESTED`，严禁填入估算值）",
        "",
    ]

    # Optional environment & build snapshot summaries if present
    env_snap_path = results_dir / "Logs" / "environment_snapshot.json"
    if env_snap_path.is_file():
        try:
            snap = json.loads(env_snap_path.read_text(encoding="utf-8"))
            hw = snap.get("hardware", {})
            rd = snap.get("readiness", {})
            lines.extend([
                "## 1. 当前环境快照（可能晚于测试批次）",
                "",
                f"- **CPU**: `{hw.get('cpu_name', 'N/A')}` ({hw.get('cpu_cores', '?')}C / {hw.get('cpu_logical_processors', '?')}T)",
                f"- **GPU**: `{hw.get('gpu_name', 'N/A')}` (Driver `{hw.get('gpu_driver', 'N/A')}`, VRAM `{hw.get('vram_total_mib', '?')} MiB`)",
                f"- **电源方案**: `{hw.get('power_plan', {}).get('name', 'Unknown')}`",
                f"- **就绪度**: Unity URP=`{rd.get('unity_urp_editor')}` | Unity HDRP=`{rd.get('unity_hdrp_editor')}` | UE5+MSVC=`{rd.get('ue5_editor_and_cpp')}` | PresentMon/NVML=`{rd.get('presentmon_nvml')}`",
                "",
            ])
        except (OSError, json.JSONDecodeError):
            pass

    lines.extend([
        "## 2. 核心基准测试矩阵汇总（Core Matrix）",
        "",
        "| Test ID | Weather / Cars / Quality / Res | Unity 6 URP (Avg / 1% Low / VRAM) | Unity 6 HDRP (Avg / 1% Low / VRAM) | Unreal Engine 5 (Avg / 1% Low / VRAM) |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ])

    core_rows = [r for r in master_rows if r["suite"] == "core"]
    seen_tids: List[str] = []
    for r in core_rows:
        if r["test_id"] not in seen_tids:
            seen_tids.append(r["test_id"])

    def _cell(rec: Optional[Dict[str, Any]]) -> str:
        if rec is None or rec["status"] != "COMPLETED":
            return "`NOT_TESTED`"
        avg_s = _fmt_mean_sd(rec["avg_fps_mean"], rec["avg_fps_std"], rec["n_runs"], 1)
        low_s = _fmt_mean_sd(rec["fps_1pct_low_mean"], rec["fps_1pct_low_std"], rec["n_runs"], 1)
        vram_s = f"{rec['vram_peak_mb_mean']:.0f} MiB" if rec["vram_peak_mb_mean"] is not None else "N/A"
        return f"{avg_s} FPS / {low_s} / {vram_s}"

    for tid in seen_tids:
        sample = next(r for r in core_rows if r["test_id"] == tid)
        meta_str = f"{sample['weather']} / {sample['cars']}c / {sample['quality']} / {sample['resolution']}"
        urp_r = next((r for r in core_rows if r["test_id"] == tid and r["engine"] == "unity_urp"), None)
        hdrp_r = next((r for r in core_rows if r["test_id"] == tid and r["engine"] == "unity_hdrp"), None)
        ue5_r = next((r for r in core_rows if r["test_id"] == tid and r["engine"] == "ue5"), None)
        lines.append(f"| `{tid}` | {meta_str} | {_cell(urp_r)} | {_cell(hdrp_r)} | {_cell(ue5_r)} |")

    lines.extend([
        "",
        "## 3. 图形特性消融实验增量表（Ablation Study Deltas）",
        "",
        f"> **UE5 耦合约束说明**：{ablation_config.get('ue5', {}).get('compatibility_notes', '')}",
        "",
        "| Engine | Case ID | Flag | Coupled | Status | Avg FPS | ΔGPU ms | ΔFPS | Δ1% Low | ΔVRAM MiB |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    def _fdelta(v: Optional[float], dec: int = 2) -> str:
        if v is None:
            return "`NOT_TESTED`"
        sign = "+" if v > 0 else ""
        return f"{sign}{v:.{dec}f}"

    for a in ablation_deltas:
        if a["status"] != "COMPLETED":
            lines.append(
                f"| {a['engine_label']} | `{a['case_id']}` | `{a['flag']}` | "
                f"{'YES' if a['coupled'] else 'NO'} | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` | `NOT_TESTED` |"
            )
        else:
            fps_s = f"{a['avg_fps']:.1f}" if a["avg_fps"] is not None else "N/A"
            lines.append(
                f"| {a['engine_label']} | `{a['case_id']}` | `{a['flag']}` | "
                f"{'YES' if a['coupled'] else 'NO'} | `COMPLETED` | {fps_s} | "
                f"{_fdelta(a['delta_gpu_ms'], 2)} | {_fdelta(a['delta_fps'], 1)} | "
                f"{_fdelta(a['delta_1pct_low'], 1)} | {_fdelta(a['delta_vram_mb'], 0)} |"
            )

    lines.extend([
        "",
        "## 4. 跨引擎指标口径差异脚注（Metric Semantics Footnotes）",
        "",
        "- 帧率、帧时间与卡顿仅统计经校验的 PresentMon 采样窗口。Avg FPS = 1000 / mean(ft)，1% Low = 1000 / P99(ft)，0.1% Low = 1000 / P99.9(ft)。卡顿阈值按 benchmark_matrix.json 执行。",
        "- VRAM 为整卡占用，RAM 为进程 RSS。引擎估计值和系统 RAM 单独列示。可选计数器缺失时留空，单轮不计算样本标准差和变异系数。",
        "- 合成 CPU 负载仅作诊断。消融缺少实际开关状态或有效基线时不计算增量。帧时间曲线只绘制第一轮。",
        f"- **Unity URP / HDRP 渲染统计**：{METRIC_SEMANTICS_NOTES['unity_urp']}",
        f"- **Unreal Engine 5 渲染统计**：{METRIC_SEMANTICS_NOTES['ue5']}",
        "",
        "## 5. 自动生成图表清单",
        "",
    ])
    if charts:
        for cp in charts:
            lines.append(f"- `{cp.relative_to(results_dir).as_posix()}`")
    else:
        lines.append("- 本次未输出图表。")

    out_md = results_dir / "BENCHMARK_SUMMARY_AUTO.md"
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_md


def run_analysis(
    repo_root: Path,
    configs_dir: Optional[Path] = None,
    raw_dir: Optional[Path] = None,
    results_dir: Optional[Path] = None,
    generate_plots: bool = True,
    batch_id: Optional[str] = None,
) -> Dict[str, Any]:
    cfg_dir = configs_dir if configs_dir is not None else (repo_root / "Configs")
    res_dir = results_dir if results_dir is not None else (repo_root / "Results")
    raw_root = raw_dir if raw_dir is not None else (res_dir / "RawData")

    batch = Batch(raw_root, batch_id, cfg_dir)
    bench_cfg = json.loads((cfg_dir / "benchmark_matrix.json").read_text(encoding="utf-8"))
    ablation_cfg = json.loads((cfg_dir / "ablation_matrix.json").read_text(encoding="utf-8"))

    stutter_ms = float(bench_cfg["rules"].get("stutter_threshold_ms", 33.33))
    stutter_factor = float(bench_cfg["rules"].get("stutter_spike_factor", 2.0))

    master_rows: List[Dict[str, Any]] = []
    ablation_lookup: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def _build_entry(
        engine_key: str,
        engine_label: str,
        suite: str,
        experiment: str,
        test_id: str,
        weather: str,
        cars: int,
        camera: str,
        quality: str,
        ablation: str,
        resolution_str: str,
        cpu_sim_load: int,
        repeats: int,
        supported: bool = True,
    ) -> Dict[str, Any]:
        row: Dict[str, Any] = {
            "batch_id": batch.id,
            "expected_runs": repeats,
            "engine": engine_key,
            "engine_label": engine_label,
            "suite": suite,
            "experiment": experiment,
            "test_id": test_id,
            "weather": weather,
            "cars": cars,
            "camera": camera,
            "quality": quality,
            "ablation": ablation,
            "resolution": resolution_str,
            "cpu_sim_load": cpu_sim_load,
            "metric_semantics_note": METRIC_SEMANTICS_NOTES[engine_key],
        }

        try:
            if not supported:
                raise ValueError("Unsupported experiment")
            rules = dict(bench_cfg["rules"])
            if suite == "ablation":
                rules.update(ablation_cfg["baseline_context"])
            row.update(_read_cell(batch, row, rules, repeats, stutter_ms, stutter_factor))
            row["status"] = "COMPLETED"
        except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
            row["reason"] = str(exc)
            row["status"] = "NOT_TESTED"
            row["n_runs"] = 0
            row["frame_time_source"] = ""
            for k in AGGREGATED_METRIC_KEYS:
                row[f"{k}_mean"] = None
                row[f"{k}_std"] = None
                row[f"{k}_cv_pct"] = None
            row["_series_ft_ms"] = None
            row["_series_t_s"] = None
        return row

    # 1. Core Matrix across all 3 engines
    for engine_key, engine_label, _ in ENGINES:
        for c in bench_cfg.get("core_matrix", []):
            res_w, res_h = c["resolution"][0], c["resolution"][1]
            row = _build_entry(
                engine_key=engine_key,
                engine_label=engine_label,
                suite="core",
                experiment=str(c.get("experiment", "")),
                test_id=str(c["id"]),
                weather=str(c["weather"]),
                cars=int(c["cars"]),
                camera=str(c["camera"]),
                quality=str(c["quality"]),
                ablation="none",
                resolution_str=f"{res_w}x{res_h}",
                cpu_sim_load=int(c.get("cpu_sim_load", 0)),
                repeats=int(c["repeats"]),
            )
            master_rows.append(row)

    # 2. Ablation Matrix per engine
    base_ctx = ablation_cfg.get("baseline_context", {})
    ab_w, ab_h = base_ctx.get("resolution", [1920, 1200])
    ab_cars = int(base_ctx.get("cars", 10))
    ab_cam = str(base_ctx.get("camera", "tcam"))

    for engine_key, engine_label, _ in ENGINES:
        eng_ab = ablation_cfg.get(engine_key)
        if not eng_ab:
            continue
        for ac in eng_ab.get("cases", []):
            row = _build_entry(
                engine_key=engine_key,
                engine_label=engine_label,
                suite="ablation",
                experiment="Ablation",
                test_id=str(ac["id"]),
                weather=str(eng_ab.get("weather_default", "overcast_wet")),
                cars=ab_cars,
                camera=ab_cam,
                quality=str(eng_ab.get("baseline_tier", "quality")),
                ablation=str(ac["flag"]),
                resolution_str=f"{ab_w}x{ab_h}",
                cpu_sim_load=0,
                repeats=int(ac.get("repeats", 1)),
                supported=ac.get("supported", True),
            )
            master_rows.append(row)
            ablation_lookup[(engine_key, str(ac["id"]))] = row

    # An observed variant cannot enter the formal table without a matching, verified baseline.
    for engine, _, _ in ENGINES:
        cases = ablation_cfg.get(engine, {}).get("cases", [])
        base = next((ablation_lookup[engine, c["id"]] for c in cases if c["flag"] == "none"), {})
        for case in cases:
            row = ablation_lookup[engine, case["id"]]
            if row["status"] == "COMPLETED" and not _valid_pair(row, base, case):
                row.update(status="NOT_TESTED", reason="Unverified ablation pair", n_runs=0,
                           frame_time_source="", run_ids="", _series_ft_ms=None, _series_t_s=None)
                for key in AGGREGATED_METRIC_KEYS:
                    for suffix in ("mean", "std", "cv_pct"):
                        row[f"{key}_{suffix}"] = None
    ablation_deltas = compute_ablation_deltas(ablation_lookup, ablation_cfg)
    master_csv, ablation_csv = write_master_and_ablation_csvs(master_rows, ablation_deltas, res_dir / "CSV")

    charts: List[Path] = []
    if generate_plots:
        charts = generate_charts(master_rows, ablation_deltas, res_dir / "Charts" / batch.id)

    summary_md = write_markdown_summary(master_rows, ablation_deltas, ablation_cfg, charts, res_dir)

    return {
        "batch_id": batch.id,
        "total_matrix_cells": len(master_rows),
        "completed_cells": sum(1 for r in master_rows if r["status"] == "COMPLETED"),
        "not_tested_cells": sum(1 for r in master_rows if r["status"] != "COMPLETED"),
        "master_csv": str(master_csv),
        "ablation_csv": str(ablation_csv),
        "summary_md": str(summary_md),
        "charts": [str(p) for p in charts],
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Statistical benchmark analyzer & chart generator")
    parser.add_argument("--repo-root", default=None, help="Repository root directory")
    parser.add_argument("--configs-dir", default=None, help="Override Configs/ directory")
    parser.add_argument("--batch-id", help="Select one benchmark batch (default latest)")
    parser.add_argument("--raw-dir", default=None, help="Override Results/RawData/ directory")
    parser.add_argument("--results-dir", default=None, help="Override Results/ output directory")
    parser.add_argument("--no-charts", action="store_true", help="Skip matplotlib chart generation")
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve() if args.repo_root else Path(__file__).resolve().parents[2]
    summary = run_analysis(
        repo_root=repo_root,
        configs_dir=Path(args.configs_dir) if args.configs_dir else None,
        raw_dir=Path(args.raw_dir) if args.raw_dir else None,
        results_dir=Path(args.results_dir) if args.results_dir else None,
        generate_plots=not args.no_charts,
        batch_id=args.batch_id,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
