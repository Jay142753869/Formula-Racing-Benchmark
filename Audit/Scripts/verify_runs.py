"""Independent, read-only pre-screen of the Phase 0 layout. No import of game/tool code."""
import argparse
import csv
import hashlib
import json
import math
import statistics as stats
import struct
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENGINES = ("unity_urp", "unity_hdrp", "ue5")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        names = reader.fieldnames
        require(names and len(names) == len(set(names)), "missing/duplicate column")
        data = list(reader)
        require(data and all(None not in r and None not in r.values() for r in data), "empty/ragged CSV")
        return data


def values(data, key):
    vals = [float(r[key]) for r in data]
    require(all(math.isfinite(x) for x in vals), "nonfinite " + key)
    return vals


def ascending(series):
    return all(a < b for a, b in zip(series, series[1:]))


def metrics(ft):
    require(ft and all(math.isfinite(v) and v > 0 for v in ft), "bad frame interval")
    ordered = sorted(ft)
    n = len(ft)

    def percentile(q):
        x = q * (n - 1)
        i = int(x)
        return ordered[i] + (ordered[math.ceil(x)] - ordered[i]) * (x-i)

    def tail(part):
        return 1000 / stats.mean(ordered[-math.ceil(n*part):])

    seconds = math.fsum(ft) / 1000
    median = stats.median(ft)
    return dict(frame_count=n, seconds=seconds, avg_fps=n / seconds, avg_frame_time_ms=stats.mean(ft),
                median_frame_time_ms=median, p95_frame_time_ms=percentile(.95), p99_frame_time_ms=percentile(.99),
                p999_frame_time_ms=percentile(.999), fps_1pct_low=1000/percentile(.99),
                fps_01pct_low=1000/percentile(.999), slowest_1pct_fps=tail(.01), slowest_01pct_fps=tail(.001),
                stutter_count=sum(v > 33.33 or v > 2*median for v in ft),
                unique_intervals=len(set(ft)), sd_ms=stats.stdev(ft) if n>1 else None, range_ms=max(ft)-min(ft))


def present(data, pid, seconds):
    # Treat the column as the metric, never infer the binary version from its name.
    cols = [k for k in ("MsBetweenPresents", "FrameTime", "FrameTimeMs") if k in data[0]]
    require(len(cols) == 1, "ambiguous or missing timing column")
    require(pid and int(pid) > 0 and {int(r["ProcessID"]) for r in data} == {int(pid)}, "renderer PID mismatch")
    chains = {r["SwapChainAddress"].strip() for r in data}
    require(len(chains) == 1 and all(chains), "missing/multiple swapchains")
    ft = values(data, cols[0])
    result = metrics(ft)
    tolerance = max(.1, .01 * seconds)
    require(abs(result["seconds"]-seconds) <= tolerance, "duration vs frame intervals")
    if "TimeInSeconds" in data[0]:
        ts = values(data, "TimeInSeconds")
    elif "CPUStartQPCTime" in data[0]:
        ts = [t/1000 for t in values(data, "CPUStartQPCTime")]
    else:
        raise ValueError("explicit timestamp units required")
    require(ascending(ts) and abs(ts[-1]-ts[0]-seconds) <= tolerance+max(ft)/1000, "timestamp order/span")
    digest = hashlib.sha256(b"".join(struct.pack("<d", v) for v in ft)).hexdigest()
    return dict(result, series_sha256=digest, metric=cols[0], swapchain=next(iter(chains)))


def plan(configs):
    c = load_json(configs/"benchmark_matrix.json")
    a = load_json(configs/"ablation_matrix.json")
    for engine in ENGINES:
        for case in c["core_matrix"]:
            yield (engine, case["id"]), dict(case, ablation="none", cpu_sim_load=case.get("cpu_sim_load", 0))
        for case in a[engine]["cases"]:
            yield (engine, case["id"]), dict(a["baseline_context"], quality=a[engine]["baseline_tier"],
                                             weather=a[engine]["weather_default"], cpu_sim_load=0,
                                             repeats=1, ablation=case["flag"])


def inspect(path, key, case, cfg):
    meta = load_json(path/"run_meta.json")
    require(meta["status"] == "COMPLETED" and meta["exit_code"] == 0, "unsuccessful process")
    require((meta["engine"], meta["test_id"]) == key and path.name == "run_"+str(meta["repeat"]), "identity")
    summary = load_json(path/"run_summary.json")
    c = summary.get("cli_args", summary.get("config"))
    require(isinstance(c, dict), "missing engine settings")
    names = {"unity_urp": "Unity-URP", "unity_hdrp": "Unity-HDRP", "ue5": "UnrealEngine5"}
    require(summary["engine"] == names[key[0]], "summary engine mismatch")
    require(not summary.get("is_development_build"), "development build")
    h = summary.get("hardware", {})
    gpu = h.get("gpu_name", summary.get("gpu_adapter"))
    api = h.get("gpu_api", h.get("graphics_api", summary.get("rhi_name")))
    require(gpu and api and not any(s in (gpu+" "+api).lower() for s in
                                    ("null", "warp", "software", "unknown", "basic render")), "unverified graphics device")
    expected = {k: case[k] for k in ("cars", "camera", "weather", "quality", "cpu_sim_load", "ablation")}
    expected.update(width=case["resolution"][0], height=case["resolution"][1])
    for field, v in expected.items():
        require(meta["config"][field] == c[field] == v, "config mismatch " + field)
    require([c.get("actual_width", c["width"]), c.get("actual_height", c["height"])] == case["resolution"], "viewport")
    rules = cfg["rules"]
    seconds = rules["capture_seconds"]
    require((c["warmup_s"], c["duration_s"], c["seed"]) ==
            (rules["warmup_seconds"], seconds, rules["fixed_seed"]), "timing or seed")
    require(meta["elapsed_wall_s"] >= seconds + c["warmup_s"] - .2, "short wall time")
    engine = rows(path/"engine_frames.csv")
    require(list(engine[0]) == cfg["telemetry_csv_columns"], "schema")
    require([int(r["frame_idx"]) for r in engine] == list(range(len(engine))), "frame index gap")
    require(ascending(values(engine, "sim_time_s")), "simulation clock")
    internal = metrics(values(engine, "frame_time_ms"))
    require(abs(internal["seconds"]-seconds) <= max(.1, seconds*.01), "engine duration")
    require(math.isclose(internal["avg_fps"], float(summary["metrics"]["avg_fps"]), abs_tol=.02, rel_tol=.0001),
            "engine average FPS mismatch")
    tel = rows(path/"system_telemetry.csv")
    t = values(tel, "elapsed_s")
    require(ascending(t) and t[0] < 1.5 and abs(t[-1]-seconds) < 2 and
            all(b-a < 2 for a,b in zip(t,t[1:])) and all(r["proc_alive"] == "1" for r in tel), "sidecar coverage")
    peak = {k: max(values(tel, k)) for k in ("vram_used_mb", "proc_ram_rss_mb", "gpu_temp_c", "gpu_power_w")}
    # Original runner does not persist renderer_pid. Never pick a PID from a CSV and certify itself.
    pm = present(rows(path/"presentmon.csv"), meta.get("renderer_pid"), seconds)
    return dict(external=pm, internal=internal, gpu=gpu, api=api, sampled_peaks=peak)


def summarize(series):
    return {"mean": stats.mean(series), "median": stats.median(series), "range": max(series)-min(series),
            "sample_sd": stats.stdev(series) if len(series)>1 else None}


def scan(results, configs):
    cfg = load_json(configs/"benchmark_matrix.json")
    cells = dict(plan(configs))
    raw = results/"RawData"
    master_path = results/"CSV"/"benchmark_master_table.csv"
    master = rows(master_path) if master_path.exists() else []
    issues, records, groups, copies = [], {}, {}, defaultdict(list)
    missing = []
    for row in master:
        identity = (row["engine"], row["test_id"])
        if identity not in cells and row.get("status") == "COMPLETED":
            issues.append("/".join(identity) + ": unplanned master result")
    for filename in ("presentmon.csv", "engine_frames.csv", "run_meta.json"):
        for path in raw.rglob(filename):
            parts = path.relative_to(raw).parts
            if len(parts) == 3 and parts[1] == "COLD_START":
                continue
            if len(parts) != 4 or not parts[2].startswith("run_"):
                issues.append(str(path) + ": outside planned run layout")
    for key, case in cells.items():
        prefix = "/".join(key)
        folder = raw / prefix
        expected = {"run_"+str(i+1) for i in range(case["repeats"])}
        found = {p.name for p in folder.glob("run_*") if p.is_dir()}
        reports = [r for r in master if (r["engine"], r["test_id"]) == key]
        if not found:
            missing.append(prefix)
            if any(r["status"] == "COMPLETED" for r in reports):
                issues.append(prefix + ": report without raw runs")
            continue
        if found != expected:
            issues.append(prefix + ": repeat set differs " + str(sorted(found)))
        good = []
        for name in sorted(found):
            path = folder / name
            label = prefix + "/" + name
            try:
                r = inspect(path, key, case, cfg)
                records[label] = r
                copies[r["external"]["series_sha256"]].append(label)
                good.append(r)
            except (OSError, ValueError, KeyError, TypeError, csv.Error, OverflowError) as exc:
                issues.append(label + ": " + str(exc))
        if len(good) != len(found) or expected != found:
            continue
        if len({(r["gpu"], r["api"], r["external"]["metric"]) for r in good}) != 1:
            issues.append(prefix + ": mixed sources")
            continue
        keys = ("avg_fps", "fps_1pct_low", "fps_01pct_low", "avg_frame_time_ms", "median_frame_time_ms",
                "p95_frame_time_ms", "p99_frame_time_ms", "stutter_count")
        groups[prefix] = {k: summarize([r["external"][k] for r in good]) for k in keys}
        if len(reports) != 1:
            issues.append(prefix + ": no unique master row")
        else:
            row = reports[0]
            if (row.get("status") != "COMPLETED" or row.get("n_runs") != str(len(good))
                    or not row.get("frame_time_source", "").startswith("presentmon")):
                issues.append(prefix + ": invalid master status/count/source")
            for k in keys:
                try:
                    require(math.isclose(float(row[k+"_mean"]), groups[prefix][k]["mean"], abs_tol=.000051),
                            "metric mismatch")
                except (KeyError, ValueError, TypeError):
                    issues.append(prefix + ": master " + k)
    for path in raw.glob("*/*/run_*"):
        if (path.parent.parent.name, path.parent.name) not in cells:
            issues.append(str(path) + ": unknown run")
    for labels in copies.values():
        if len(labels)>1:
            issues.append("identical intervals, investigate: " + ", ".join(labels))
    return {"state": "REVIEW_REQUIRED" if issues else "DIAGNOSTIC_ONLY" if records else "NOT_TESTED",
            "planned_cells": len(cells), "screened_cells": len(groups), "absent_cells": missing, "issues": issues,
            "runs": records, "diagnostic_groups": groups}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, default=ROOT/"Results")
    parser.add_argument("--configs", type=Path, default=ROOT/"Configs")
    args = parser.parse_args()
    output = scan(args.results, args.configs)
    print(json.dumps(output, indent=2, allow_nan=False))
    raise SystemExit(2 if output["issues"] else 0)
