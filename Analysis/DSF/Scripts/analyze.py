#!/usr/bin/env python3
"""Project Slipstream - analyze.py

Auto-discovers completed benchmark runs (Manifest.json + COMPLETE marker),
computes per-run metrics, then per-group mean/std/CV across repeats.

Usage:
  python analyze.py [--root DIR ...] [--out DIR]
If --root is omitted, checks:
  D:/f1/BenchmarkResults
  D:/f1/Formula-Racing-Benchmark/BenchmarkResults
  D:/f1/Analysis/DSF/Tests/Fixtures/BenchmarkResults   (NEVER auto-used; only for tests via --root)
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import dsf_bench as B  # noqa: E402

DEFAULT_ROOTS = [
    r"D:\f1\BenchmarkResults",
    r"D:\f1\Formula-Racing-Benchmark\BenchmarkResults",
]
EXCLUDE = r"D:\f1\Analysis\DSF"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", default=None, help="benchmark results root (repeatable)")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(HERE), "Results"))
    ap.add_argument("--exclude", default=EXCLUDE, help="prefix excluded from scanning (empty string disables)")
    args = ap.parse_args(argv)
    roots = args.root if args.root else DEFAULT_ROOTS
    os.makedirs(args.out, exist_ok=True)

    exclude = args.exclude
    disc = B.discover_runs(roots, exclude_dirs=[exclude] if exclude else [])
    parsed = [B.parse_run(r, exclude_prefix=exclude or None) for r in disc["runs"]]
    # keep only runs whose core frame data parsed; unparseable runs stay in index with reason
    analyzable = [p for p in parsed if p["frame_series_hash"]]
    run_rows, group_rows = B.aggregate_runs(analyzable)

    runs_path = os.path.join(args.out, "Performance_Runs.csv")
    if run_rows:
        fields = list(run_rows[0].keys())
        with open(runs_path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for r in run_rows:
                w.writerow({k: B.fmt_csv(v) for k, v in r.items()})
    else:
        # stable header even with zero runs
        fields = ["run_id", "run_dir", "engine", "resolution", "render_resolution", "cars", "scenario", "phase",
                  "repeat", "process_name", "frame_file", "frame_time_column", "unit", "unit_source", "rows_total",
                  "valid_frames", "invalid_values"] + [m for m, _ in B.METRICS]
        with open(runs_path, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerow(fields)

    agg_path = os.path.join(args.out, "Performance.csv")
    if group_rows:
        fields = list(group_rows[0].keys())
        with open(agg_path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for r in group_rows:
                w.writerow({k: B.fmt_csv(v) for k, v in r.items()})
    else:
        fields = ["engine", "resolution", "cars", "scenario", "phase", "repeats", "run_ids"]
        for m, _ in B.METRICS:
            fields += [m + "_mean", m + "_std", m + "_cv_pct", m + "_n"]
        with open(agg_path, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerow(fields)

    index = {
        "schema": "dsf.analysis_index.v1",
        "generated_at": B.now_iso(),
        "roots_scanned": roots,
        "excluded": exclude,
        "discovery": {
            "complete_runs": len(disc["runs"]),
            "analyzable_runs": len(analyzable),
            "incomplete_dirs": [{"dir": r["run_dir"], "reason": r.get("reason")} for r in disc["incomplete"]],
            "missing_manifest": disc["missing_manifest"],
            "errors": disc["errors"],
        },
        "metric_definitions": {
            "avg_fps": "1000 * N_valid / sum(frame_time_ms); i.e. valid frames / valid capture time",
            "low_1pct_fps": "1000 * k / sum(slowest k frame times), k = max(1, floor(0.01*N))",
            "low_0_1pct_fps": "1000 * k / sum(slowest k frame times), k = max(1, floor(0.001*N))",
            "p95_frame_time_ms": "linear-interpolated 95th percentile of frame times",
            "p99_frame_time_ms": "linear-interpolated 99th percentile of frame times",
            "frame_time_stddev_ms": "sample standard deviation (N-1); N/A when N<2",
            "avg_frame_time_ms": "arithmetic mean of valid frame times",
            "aux_metrics": "CPU/GPU frame time, GPU usage/temp/power, RAM/VRAM are means over valid telemetry samples; peaks are maxima",
            "na_policy": "metrics without raw source data are N/A; never imputed",
            "repeats": "each run computed independently, then group mean and sample std/CV across runs",
        },
        "runs": [
            {
                "run_id": p["run"]["run_id"], "run_dir": p["run"]["run_dir"], "engine": p["run"]["engine"],
                "resolution": p["run"]["resolution"], "render_resolution": p["run"].get("render_resolution"),
                "cars": p["run"]["cars"], "scenario": p["run"]["scenario"], "phase": p["run"]["phase"],
                "repeat": p["run"]["repeat"], "process_name": p["run"].get("process_name"),
                "frame_file": p.get("frame_file"), "telemetry_files": p.get("telemetry_files"),
                "frame_time_column": p.get("frame_time_column"), "unit": p.get("unit"),
                "unit_source": p.get("unit_source"), "rows_total": p.get("rows_total"),
                "valid_frames": p.get("valid_frames"), "invalid_values": p.get("invalid_values"),
                "frame_series_hash": p.get("frame_series_hash"),
                "metrics": p.get("summary"), "timestamp_info": p.get("timestamps"),
                "declared": p.get("declared"), "issues": p.get("issues"),
            } for p in parsed
        ],
    }
    with open(os.path.join(args.out, "Analysis_Index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)

    print("roots:", ", ".join(roots))
    print("complete runs: %d | analyzable: %d | incomplete: %d | errors: %d" % (
        len(disc["runs"]), len(analyzable), len(disc["incomplete"]), len(disc["errors"])))
    print("written:", runs_path)
    print("written:", agg_path)
    print("written:", os.path.join(args.out, "Analysis_Index.json"))
    if not analyzable:
        print("NO COMPLETE BENCHMARK DATA FOUND - Performance.csv/Performance_Runs.csv contain headers only.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
