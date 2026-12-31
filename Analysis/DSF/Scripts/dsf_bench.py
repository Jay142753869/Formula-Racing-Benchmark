#!/usr/bin/env python3
"""Project Slipstream - shared benchmark discovery / parsing / statistics module.

Stdlib only. Read-only with respect to benchmark data.

Formal result rule
------------------
A directory is a formal benchmark run only when it contains BOTH:
  * Manifest.json (case-insensitive)
  * COMPLETE marker file
Anything else is reported as incomplete/invalid and excluded from formal statistics.

The manifest schema is intentionally flexible because Neon's generator may add fields.
All key lookups are case-insensitive and searched recursively (shallow first).
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import statistics
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Metric definitions (keep in sync with README / Report)
# ---------------------------------------------------------------------------
METRICS: List[Tuple[str, str]] = [
    ("avg_fps", "fps"),
    ("low_1pct_fps", "fps"),
    ("low_0_1pct_fps", "fps"),
    ("avg_frame_time_ms", "ms"),
    ("p95_frame_time_ms", "ms"),
    ("p99_frame_time_ms", "ms"),
    ("frame_time_stddev_ms", "ms"),
    ("cpu_frame_time_ms", "ms"),
    ("gpu_frame_time_ms", "ms"),
    ("gpu_usage_pct", "pct"),
    ("gpu_temp_c", "celsius"),
    ("gpu_temp_max_c", "celsius"),
    ("gpu_power_w", "watt"),
    ("ram_usage_mb", "mb"),
    ("ram_peak_mb", "mb"),
    ("vram_usage_mb", "mb"),
    ("vram_peak_mb", "mb"),
    ("proc_vram_mb", "mb"),
    ("capture_duration_s", "s"),
    ("frame_count", "count"),
]

NA = "N/A"

FRAME_COL_ALIASES = [
    "msbetweenpresents", "frametime", "frametimems", "frametimemilliseconds",
    "frame_time_ms", "frame_time_ms", "frametime_ms", "ftms", "ft_ms",
    "presentintervalms", "presentinterval", "frameintervalms", "frameinterval",
    "presenttime_ms",
]
# normalized aliases for auxiliary columns
CPU_FT_ALIASES = ["cpubusy", "cputimems", "cpuframetime", "cpuframetimems", "cpums", "cpu_ms", "cpu_time_ms", "cpuframetime_ms", "cpu_frame_time_ms"]
GPU_FT_ALIASES = ["gpubusy", "gputimems", "gpuframetime", "gpuframetimems", "gpums", "gpu_ms", "gpu_time_ms", "gpuframetime_ms", "gpu_frame_time_ms"]
GPU_USAGE_ALIASES = ["gpuusage", "gpuusagepct", "gpuusagepercent", "gpusage", "gpuutilization", "gpuutilizationpct",
                     "gpuutil", "gpuutilpct", "utilizationgpu", "gpuutilpercent", "gpu_util_pct"]
GPU_TEMP_ALIASES = ["gputemp", "gputempc", "gputemperature", "gputemperaturec", "temperaturegpu", "gputemperaturecelsius"]
GPU_POWER_ALIASES = ["gpupower", "gpupowerw", "powerdraw", "powerdraww", "gpupowerdraw", "gpu_power_w"]
RAM_ALIASES = ["procramrssmb", "procramprivatem b", "proc_ram_rss_mb", "proc_ram_private_mb", "ramusage", "ramusagegb", "ramusedmb",
               "ramusageMB", "rammb", "memoryusedmb", "memoryusagemb", "sysramusedmb", "systemmemoryusedmb",
               "ramusedgb", "ramgb", "ramusage_mb", "ram_used_mb"]
VRAM_ALIASES = ["vramusedmb", "vramusage", "vrammb", "vramusageMB", "dedicatedmemorymb", "gpumemoryusedmb",
                "vramusedgb", "vramusage_mb", "vram_used_mb", "vram_usage_mb"]
PROC_VRAM_ALIASES = ["procvramdedicatedmb", "proc_vram_dedicated_mb", "procdedicatedvrammb"]
PROC_RAM_ALIASES = ["procramrssmb", "proc_ram_rss_mb", "procramprivatem b"]
TIME_ALIASES = ["timeinseconds", "timeinsecond", "qpctime", "cputime", "cpustarttime", "timestamp", "times",
                "time_s", "time_ms", "time", "t"]


def norm_key(k: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


def pick(d: Any, aliases: Sequence[str], default: Any = None) -> Any:
    """Case-insensitive key lookup in a mapping (top level only)."""
    if not isinstance(d, dict):
        return default
    nm = {}
    for k, v in d.items():
        nm.setdefault(norm_key(k), v)
    for a in aliases:
        k = norm_key(a)
        if k in nm and nm[k] not in (None, ""):
            return nm[k]
    return default


def deep_find(obj: Any, aliases: Sequence[str], max_depth: int = 4) -> Any:
    """Find first value for aliases, breadth-first (shallow first), skipping lists of dicts."""
    targets = {norm_key(a) for a in aliases}
    queue = [(obj, 0)]
    while queue:
        cur, depth = queue.pop(0)
        if isinstance(cur, dict):
            for k, v in cur.items():
                if norm_key(k) in targets and v not in (None, ""):
                    return v
            if depth < max_depth:
                for v in cur.values():
                    if isinstance(v, dict):
                        queue.append((v, depth + 1))
    return None


def to_float(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return f if math.isfinite(f) else None
    s = str(v).strip().replace(",", "")
    if s == "" or s.lower() in ("na", "n/a", "nan", "null", "none"):
        return None
    try:
        f = float(s)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------
def _find_case_insensitive(dirpath: str, filename: str) -> Optional[str]:
    target = filename.lower()
    try:
        with os.scandir(dirpath) as it:
            for e in it:
                if e.is_file(follow_symlinks=False) and e.name.lower() == target:
                    return e.path
    except OSError:
        return None
    return None


def _load_json(path: str) -> Tuple[Optional[Any], Optional[str]]:
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f), None
    except Exception as e:  # noqa: BLE001
        return None, "%s: %s" % (type(e).__name__, e)


def _as_list(v: Any) -> List[Any]:
    if isinstance(v, list):
        return v
    return []


def normalize_engine(raw: Any) -> str:
    if raw is None:
        return "UNKNOWN"
    s = str(raw).strip()
    n = norm_key(s)
    if not n:
        return "UNKNOWN"
    if "hdrp" in n:
        return "Unity HDRP"
    if "urp" in n or n == "unity" or "universal" in n:
        return "Unity URP"
    if "ue5" in n or "unreal" in n or n in ("ue", "ue56", "ue57", "ue55"):
        return "UE5"
    return s


def _fmt_resolution(v: Any) -> Optional[str]:
    if v is None:
        return None
    if isinstance(v, dict):
        w = to_float(pick(v, ["width", "w"]))
        h = to_float(pick(v, ["height", "h"]))
        if w and h:
            return "%dx%d" % (int(w), int(h))
        return None
    s = str(v).strip()
    m = re.search(r"(\d{3,5})\s*[xX×*]\s*(\d{3,5})", s)
    if m:
        return "%sx%s" % (m.group(1), m.group(2))
    return s or None


def _normalize_phase(raw: Any) -> str:
    if raw is None:
        return "Baseline"
    s = str(raw).strip()
    n = norm_key(s)
    if n in ("quality", "baseline", "default", "before", "original", "q"):
        return "Baseline"
    if n in ("optimized", "optimised", "after", "opt"):
        return "Optimized"
    return s or "Baseline"


def parse_run_fields(manifest: Dict[str, Any], run_dir: str, fallback_name: str = "") -> Dict[str, Any]:
    engine_raw = deep_find(manifest, ["engine", "engine_name", "renderer", "pipeline", "platform", "backend"])
    engine = normalize_engine(engine_raw)

    res_raw = deep_find(manifest, ["resolution", "output_resolution", "viewport", "window_size", "screen_resolution",
                                   "actual_resolution"])
    resolution = _fmt_resolution(res_raw)
    if not resolution or resolution == "UNKNOWN":
        w = to_float(deep_find(manifest, ["actual_width", "width", "screen_width", "render_width", "render_width_px"]))
        h = to_float(deep_find(manifest, ["actual_height", "height", "screen_height", "render_height", "render_height_px"]))
        if w and h:
            resolution = "%dx%d" % (int(w), int(h))
    render_res = _fmt_resolution(deep_find(manifest, ["internal_render_resolution", "render_resolution", "internal_resolution", "render_scale_resolution"]))
    if not render_res:
        rw = to_float(deep_find(manifest, ["internal_render_width", "internal_width"]))
        rh = to_float(deep_find(manifest, ["internal_render_height", "internal_height"]))
        if rw and rh:
            render_res = "%dx%d" % (int(rw), int(rh))

    cars_raw = deep_find(manifest, ["cars", "car_count", "vehicle_count", "vehicles", "num_cars", "grid_size"])
    cars = None
    if cars_raw is not None:
        f = to_float(cars_raw)
        if f is not None:
            cars = int(f)
        else:
            m = re.search(r"(\d+)", str(cars_raw))
            if m:
                cars = int(m.group(1))
    test_id = deep_find(manifest, ["test_id", "test", "name", "test_name", "case_id", "scenario_id"])
    run_id = deep_find(manifest, ["run_id", "run_name", "id"])
    if cars is None:
        text = " ".join(str(x) for x in (test_id, run_id, fallback_name) if x)
        m = re.search(r"(\d+)\s*(?:car|cars|vehicle|vehicles)\b", text, re.I)
        if m:
            cars = int(m.group(1))
        if cars is None:
            m = re.search(r"(\d+)\s*(?:car|cars|vehicle|vehicles)", fallback_name, re.I)
            if m:
                cars = int(m.group(1))

    scenario_raw = deep_find(manifest, ["scenario", "scene", "test_case", "situation"])
    if scenario_raw is None:
        m = re.search(r"\d+x\d+[_\-](\d+car)[_\-]([a-z0-9]+)", fallback_name, re.I)
        if m and cars is None:
            cars = int(re.search(r"\d+", m.group(1)).group(0))
        scenario_raw = "UNKNOWN"
    weather_raw = deep_find(manifest, ["weather", "weather_preset", "track_condition", "condition"])
    if weather_raw is None:
        m = re.search(r"\d+x\d+[_\-]\d+car[_\-]([a-z0-9]+?)(?:_run\d+)?$", fallback_name, re.I)
        weather_raw = m.group(1) if m else "UNKNOWN"
    phase_raw = deep_find(manifest, ["optimization", "quality", "quality_tier", "preset_name", "phase", "variant", "ablation"])
    phase = _normalize_phase(phase_raw)
    ablation = deep_find(manifest, ["ablation", "ablation_name"])
    repeat = to_float(deep_find(manifest, ["repeat", "repeat_index", "iteration", "run_number", "run_index"]))
    if repeat is None:
        for text in (run_id, os.path.basename(os.path.normpath(run_dir))):
            m = re.search(r"(?:run|repeat|r)[_\- ]?(\d+)", str(text), re.I)
            if m:
                repeat = float(m.group(1))
                break
    process = deep_find(manifest, ["process_name", "exe_path", "process", "executable", "exe", "binary", "application", "game_exe"])

    if not run_id:
        run_id = os.path.basename(os.path.normpath(run_dir))
    return {
        "engine": engine,
        "engine_raw": str(engine_raw) if engine_raw is not None else "UNKNOWN",
        "resolution": resolution or "UNKNOWN",
        "render_resolution": render_res or None,
        "cars": cars,
        "scenario": str(scenario_raw),
        "weather": str(weather_raw),
        "phase": phase,
        "phase_raw": str(phase_raw) if phase_raw is not None else None,
        "ablation": str(ablation) if ablation is not None else None,
        "repeat": int(repeat) if repeat is not None else None,
        "process_name": str(process) if process is not None else None,
        "run_id": str(run_id),
        "test_id": str(test_id) if test_id is not None else None,
    }


def _expand_manifest_runs(manifest: Any) -> Optional[List[Dict[str, Any]]]:
    """If manifest is a batch manifest with a non-empty runs/tests list, return entries."""
    if not isinstance(manifest, dict):
        return None
    entries = pick(manifest, ["runs", "tests", "results", "records"])
    if isinstance(entries, list) and entries and all(isinstance(x, dict) for x in entries):
        return entries
    return None


def _looks_like_container(manifest: Dict[str, Any]) -> bool:
    if not isinstance(manifest, dict):
        return False
    keys = {norm_key(k) for k in manifest.keys()}
    if "plannedmatrix" in keys or "resultsroot" in keys or "renderprofiles" in keys:
        return True
    if "runs" in keys and "engine" not in keys and "config" not in keys:
        return True
    return False


def _candidate_run_dirs(run_dir: str, entry: Dict[str, Any]) -> List[str]:
    p = pick(entry, ["dir", "path", "run_dir", "directory", "folder", "output_dir"])
    if p:
        full = os.path.normpath(os.path.join(run_dir, str(p)))
        if not os.path.isabs(str(p)):
            return [full]
        return [str(p)]
    return []


def _merge_layers(*layers: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge manifest layers, earlier layers have higher priority and keep key order."""
    out: Dict[str, Any] = {}
    for layer in layers:
        if not isinstance(layer, dict):
            continue
        for k, v in layer.items():
            if k not in out:
                out[k] = v
    return out


def _load_aux_run_jsons(run_dir: str) -> Dict[str, Any]:
    """Load run_summary.json and run_meta.json (lowest-level per-run metadata)."""
    summary = {}
    meta = {}
    for fname, target in (("run_summary.json", summary), ("run_meta.json", meta)):
        p = _find_case_insensitive(run_dir, fname)
        if p:
            data, err = _load_json(p)
            if isinstance(data, dict):
                for k, v in data.items():
                    target[k] = v
    # summary: engine/config/metrics ; meta: run_id/process/command
    merged = _merge_layers(summary, meta)
    if summary:
        merged["_run_summary_path"] = _find_case_insensitive(run_dir, "run_summary.json")
    if meta:
        merged["_run_meta_path"] = _find_case_insensitive(run_dir, "run_meta.json")
    return merged


def discover_runs(roots: Sequence[str], exclude_dirs: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Walk roots and return completed/incomplete run records.

    Supports:
      A) self-contained run dirs: Manifest.json + COMPLETE
      B) batch layout: root/Manifest.json (container) + <Engine>/<Profile>/<case_runN>/COMPLETE
         with run_summary.json / run_meta.json inside each run dir.
      C) batch manifest with an explicit non-empty runs list pointing to run dirs.
    """
    excludes = [os.path.normcase(os.path.abspath(x)) for x in (exclude_dirs or [])]
    records: List[Dict[str, Any]] = []
    incomplete: List[Dict[str, Any]] = []
    missing_manifest: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    seen_dirs = set()

    def excluded(path: str) -> bool:
        p = os.path.normcase(os.path.abspath(path))
        for ex in excludes:
            if p == ex or p.startswith(ex + os.sep):
                return True
        return False

    def add_run(run_dir: str, manifest_path: str, manifest: Dict[str, Any], complete: bool,
                scope: str = "local") -> None:
        key = os.path.normcase(os.path.abspath(run_dir))
        if key in seen_dirs:
            errors.append({"path": run_dir, "error": "duplicate directory reached twice"})
            return
        seen_dirs.add(key)
        fields = parse_run_fields(manifest, run_dir, fallback_name=os.path.basename(run_dir.rstrip("\\/")))
        manifest_complete = pick(manifest, ["complete", "completed", "is_complete"])
        rec = {
            "run_dir": run_dir,
            "manifest_path": manifest_path,
            "manifest_scope": scope,
            "manifest": manifest,
            "complete_marker": bool(complete),
            "manifest_complete_flag": bool(manifest_complete) if isinstance(manifest_complete, bool) else None,
            **fields,
        }
        if complete:
            records.append(rec)
        else:
            rec["reason"] = "COMPLETE marker missing (excluded from formal statistics)"
            incomplete.append(rec)

    def add_run_with_aux(run_dir: str, manifest_path: str, base_manifest: Optional[Dict[str, Any]],
                         local_manifest: Optional[Dict[str, Any]], complete: bool, scope: str) -> None:
        aux = _load_aux_run_jsons(run_dir)
        merged = _merge_layers(aux, local_manifest, base_manifest)
        # if the per-run files carried no engine, fall back to directory hints
        add_run(run_dir, manifest_path, merged, complete, scope)

    def is_screenshot_capture(run_dir: str) -> bool:
        if "screenshots" in os.path.normcase(run_dir).split(os.sep):
            return True
        aux = _load_aux_run_jsons(run_dir)
        cfg = aux.get("config")
        if isinstance(cfg, dict) and (cfg.get("capture_shots") is True or cfg.get("screenshots_only") is True):
            return True
        return False

    def scan_dir(d: str, ctx_manifest: Optional[Dict[str, Any]] = None, ctx_path: Optional[str] = None) -> None:
        if excluded(d):
            return
        mpath = _find_case_insensitive(d, "Manifest.json")
        cpath = _find_case_insensitive(d, "COMPLETE")
        local_manifest: Optional[Dict[str, Any]] = None
        container = False
        if mpath:
            data, err = _load_json(mpath)
            if err or not isinstance(data, (dict, list)):
                errors.append({"path": mpath, "error": err or "manifest is not a JSON object"})
            else:
                if isinstance(data, list):
                    data = {"runs": data}
                local_manifest = data
                entries = _expand_manifest_runs(local_manifest)
                if entries is not None:
                    dirs_ok = all(bool(_candidate_run_dirs(d, e)) for e in entries)
                    if dirs_ok:
                        for entry in entries:
                            for rd in _candidate_run_dirs(d, entry):
                                if not os.path.isdir(rd):
                                    errors.append({"path": rd, "error": "run dir listed in Manifest.json not found"})
                                    continue
                                ep = _find_case_insensitive(rd, "Manifest.json")
                                child_local = None
                                if ep:
                                    cm, cerr = _load_json(ep)
                                    if isinstance(cm, dict):
                                        child_local = cm
                                entry_complete = _find_case_insensitive(rd, "COMPLETE") is not None
                                add_run_with_aux(rd, ep or mpath, _merge_layers(entry, local_manifest), child_local,
                                                 entry_complete, "manifest_list")
                        return
                if _looks_like_container(local_manifest):
                    container = True
                    ctx_manifest = _merge_layers(ctx_manifest, local_manifest)
                    ctx_path = mpath
                elif cpath is not None:
                    add_run_with_aux(d, mpath, ctx_manifest, local_manifest, True,
                                     "local" if ctx_manifest is None else "local+batch")
                    return  # completed run dir: do not descend
                elif _looks_like_container(local_manifest):
                    pass
                else:
                    add_run_with_aux(d, mpath, ctx_manifest, local_manifest, False, "local")
                    # incomplete run dir: still allow nested complete dirs
        elif cpath is not None:
            aux = _load_aux_run_jsons(d)
            has_context = ctx_manifest is not None or bool(aux)
            if has_context:
                if is_screenshot_capture(d):
                    missing_manifest.append({"path": cpath, "dir": d,
                                             "reason": "screenshot capture directory, not a benchmark run"})
                else:
                    add_run_with_aux(d, ctx_path or aux.get("_run_summary_path") or cpath, ctx_manifest, None, True,
                                     "batch" if ctx_manifest is not None else "run_summary")
                    return
            else:
                missing_manifest.append({"path": cpath, "dir": d,
                                         "reason": "COMPLETE exists but no Manifest.json / run_summary.json context"})
        else:
            # no marker: detect in-progress benchmark run dirs by aux summary with engine+config
            aux = _load_aux_run_jsons(d)
            if aux and not container and not is_screenshot_capture(d):
                cfg = aux.get("config")
                if isinstance(cfg, dict) and (aux.get("engine") or cfg.get("scenario")):
                    add_run_with_aux(d, aux.get("_run_summary_path") or d, ctx_manifest, None, False,
                                     "in_progress")
                    return  # don't descend into a run dir's subfolders

        try:
            children = list(os.scandir(d))
        except OSError as e:
            if mpath or cpath:
                errors.append({"path": d, "error": str(e)})
            return
        for e in children:
            try:
                if e.is_dir(follow_symlinks=False) and not e.name.startswith("."):
                    if container or not (mpath and cpath is None and local_manifest and not _looks_like_container(local_manifest)):
                        scan_dir(e.path, ctx_manifest, ctx_path)
            except OSError:
                pass

    for root in roots:
        if os.path.isdir(root):
            scan_dir(os.path.abspath(root))
        else:
            errors.append({"path": root, "error": "root not found"})

    records.sort(key=lambda r: (r["engine"], r["resolution"], r["scenario"], r["weather"], r["phase"],
                                r["repeat"] or 0, r["run_id"]))
    return {"runs": records, "incomplete": incomplete, "missing_manifest": missing_manifest, "errors": errors,
            "roots": list(roots)}


# ---------------------------------------------------------------------------
# Frame / telemetry file parsing
# ---------------------------------------------------------------------------
def _find_ci(paths: Iterable[str], names: Sequence[str]) -> Optional[str]:
    pmap = {os.path.normcase(os.path.basename(p)).lower(): p for p in paths}
    for n in names:
        if n.lower() in pmap:
            return pmap[n.lower()]
    return None


def _list_run_files(run_dir: str) -> List[str]:
    files = []
    for base, dirs, names in os.walk(run_dir):
        rel_depth = os.path.relpath(base, run_dir).count(os.sep)
        if rel_depth > 2:
            dirs[:] = []
            continue
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in ("logs", "screenshots", "videos")]
        for n in names:
            files.append(os.path.join(base, n))
    return files


def _read_table(path: str) -> Tuple[Optional[List[str]], Optional[List[Dict[str, Any]]], Optional[str]]:
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".csv":
            with open(path, "r", encoding="utf-8-sig", newline="") as f:
                sample = f.read(4096)
                if not sample.strip():
                    return None, None, "empty file"
                f.seek(0)
                # delimiter sniff
                delim = ","
                first = sample.splitlines()[0]
                if "\t" in first and first.count("\t") > first.count(","):
                    delim = "\t"
                elif ";" in first and first.count(";") > first.count(","):
                    delim = ";"
                reader = csv.DictReader(f, delimiter=delim)
                cols = [c.strip() for c in (reader.fieldnames or []) if c is not None]
                rows = []
                for row in reader:
                    rows.append({(k.strip() if isinstance(k, str) else k): v for k, v in row.items() if k is not None})
                return cols, rows, None
        if ext in (".json", ".jsonl", ".ndjson"):
            if ext == ".jsonl" or ext == ".ndjson":
                rows = []
                with open(path, "r", encoding="utf-8-sig") as f:
                    for line in f:
                        line = line.strip()
                        if line:
                            rows.append(json.loads(line))
            else:
                with open(path, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    for k in ("frames", "data", "rows", "samples", "records", "values"):
                        if isinstance(data.get(k), list):
                            data = data[k]
                            break
                    else:
                        data = [data]
                rows = [r for r in data if isinstance(r, dict)]
            cols = []
            for r in rows[:50]:
                for k in r.keys():
                    if k not in cols:
                        cols.append(k)
            return cols, rows, None
    except Exception as e:  # noqa: BLE001
        return None, None, "%s: %s" % (type(e).__name__, e)
    return None, None, "unsupported file type: " + ext


def _unit_from_name(name: str) -> Optional[str]:
    n = norm_key(name)
    if n.endswith("microseconds") or n.endswith("us") or "usec" in n:
        return "us"
    if n.endswith("nanoseconds") or n.endswith("ns") or "nsec" in n:
        return "ns"
    if n.endswith("milliseconds") or n.endswith("ms") or "msec" in n:
        return "ms"
    if n.endswith("seconds") or n.endswith("sec") or n.endswith("s") and ("time" in n or "interval" in n):
        return "s"
    return None


UNIT_TO_MS = {"ms": 1.0, "s": 1000.0, "us": 0.001, "ns": 0.000001}


def convert_to_ms(values: Sequence[float], unit: str) -> List[float]:
    k = UNIT_TO_MS[unit]
    return [v * k for v in values]


def _detect_unit(col: str, manifest: Optional[Dict[str, Any]], values: Sequence[float], kind: str = "frame") -> Tuple[str, str]:
    """Return (unit, source)."""
    u = _unit_from_name(col)
    if u:
        return u, "column_name"
    hint = None
    if manifest:
        hint = deep_find(manifest, [f"{kind}_time_unit", f"{kind}_unit", "unit", "units"])
        if isinstance(hint, dict):
            hint = pick(hint, [kind, kind + "_time", "frame_time", "time"])
    if hint:
        hs = str(hint).strip().lower()
        if hs in ("ms", "millisecond", "milliseconds"):
            return "ms", "manifest"
        if hs in ("s", "sec", "second", "seconds"):
            return "s", "manifest"
        if hs in ("us", "microsecond", "microseconds"):
            return "us", "manifest"
        if hs in ("ns", "nanosecond", "nanoseconds"):
            return "ns", "manifest"
    # heuristic fallback, always flagged in quality report
    pos = [v for v in values if v > 0]
    if not pos:
        return "ms", "default_empty"
    pos_sorted = sorted(pos)
    med = pos_sorted[len(pos_sorted) // 2]
    if med < 0.5:
        return "s", "heuristic_median"
    if med > 20000:
        return "ns", "heuristic_median"
    if med > 1000:
        return "us", "heuristic_median"
    return "ms", "heuristic_median"


def _find_col(cols: Sequence[str], aliases: Sequence[str]) -> Optional[str]:
    cmap = {norm_key(c): c for c in cols}
    for a in aliases:
        if a in cmap:
            return cmap[a]
    # suffix / contains fallback for explicit columns
    return None


def _resolve_frame_file(run_dir: str, manifest: Dict[str, Any], files: List[str]) -> Optional[str]:
    # explicit
    for key in ("frame_file", "frames_file", "frame_times_file", "raw_frames", "presentmon_file", "capture_file", "frame_csv"):
        v = deep_find(manifest, [key])
        if isinstance(v, str):
            p = os.path.normpath(os.path.join(run_dir, v))
            if os.path.isfile(p):
                return p
    fv = deep_find(manifest, ["files"])
    if isinstance(fv, dict):
        for k in ("frames", "frame_times", "presentmon", "raw", "frame_data"):
            if isinstance(fv.get(k), str):
                p = os.path.normpath(os.path.join(run_dir, fv[k]))
                if os.path.isfile(p):
                    return p
    # auto-detect candidates: csv/json with a frame-time column, excluding telemetry
    best = None
    best_score = -1
    for p in files:
        ext = os.path.splitext(p)[1].lower()
        if ext not in (".csv", ".json", ".jsonl"):
            continue
        base = os.path.basename(p).lower()
        if "telemetry" in base or "system" in base or "sensor" in base or "summary" in base or "manifest" in base:
            continue
        score = 0
        if "presentmon" in base or "frametime" in base or "frame_time" in base or "frames" in base:
            score += 10
        # peek header for columns
        cols, rows, err = _read_table(p)
        if err or not cols:
            continue
        if _find_col(cols, FRAME_COL_ALIASES):
            score += 20
        if score <= 0:
            continue
        # prefer larger file among equally scored candidates
        if score > best_score or (score == best_score and p > (best or "")):
            best = p
            best_score = score
    return best


def _resolve_telemetry_files(run_dir: str, manifest: Dict[str, Any], files: List[str]) -> List[str]:
    out = []
    for key in ("telemetry_file", "telemetry_files", "telemetry", "system_telemetry", "sensors_file"):
        v = deep_find(manifest, [key])
        if isinstance(v, str):
            p = os.path.normpath(os.path.join(run_dir, v))
            if os.path.isfile(p):
                out.append(p)
        elif isinstance(v, list):
            for x in v:
                if isinstance(x, str):
                    p = os.path.normpath(os.path.join(run_dir, x))
                    if os.path.isfile(p):
                        out.append(p)
    for p in files:
        base = os.path.basename(p).lower()
        ext = os.path.splitext(p)[1].lower()
        if ext not in (".csv", ".json", ".jsonl"):
            continue
        if any(t in base for t in ("telemetry", "sensor", "gpuz", "gpu_log", "system_sample")):
            if p not in out:
                out.append(p)
    # Prefer the measurement-window telemetry over the full (warmup-included) file.
    window = [p for p in out if "window" in os.path.basename(p).lower()]
    if window:
        return window
    return out


def _aggregate_telemetry(files: Sequence[str], qpc_window: Optional[Tuple[float, float]] = None) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """Return normalized auxiliary measurements and parse issues.

    Keys: cpu_frame_time_ms, gpu_frame_time_ms, gpu_usage_pct, gpu_temp_c, gpu_power_w,
          ram_usage_mb, vram_usage_mb (each {mean, max, min, samples, column, source}).
    """
    raw_lists: Dict[str, List[float]] = {}
    meta: Dict[str, Dict[str, Any]] = {}
    issues: List[Dict[str, Any]] = []
    spec = {
        "cpu_frame_time_ms": (CPU_FT_ALIASES, "ms"),
        "gpu_frame_time_ms": (GPU_FT_ALIASES, "ms"),
        "gpu_usage_pct": (GPU_USAGE_ALIASES, "pct"),
        "gpu_temp_c": (GPU_TEMP_ALIASES, "celsius"),
        "gpu_power_w": (GPU_POWER_ALIASES, "watt"),
        "ram_usage_mb": (RAM_ALIASES, "mb"),
        "vram_usage_mb": (VRAM_ALIASES, "mb"),
        "proc_vram_mb": (PROC_VRAM_ALIASES, "mb"),
    }
    for path in files:
        cols, rows, err = _read_table(path)
        if err or not cols:
            issues.append({"path": path, "issue": err or "empty/unreadable telemetry"})
            continue
        if qpc_window and cols:
            qcol = _find_col(cols, ["qpc"])
            if qcol:
                lo, hi = qpc_window
                if lo is not None and hi is not None and hi > lo:
                    filtered = []
                    for r in rows:
                        q = to_float(r.get(qcol))
                        if q is not None and lo <= q <= hi:
                            filtered.append(r)
                    if filtered:
                        rows = filtered
        for key, (aliases, kind) in spec.items():
            col = _find_col(cols, aliases)
            if not col:
                continue
            vals = []
            for r in rows:
                f = to_float(r.get(col))
                if f is not None:
                    vals.append(f)
            if not vals:
                continue
            # unit normalization
            ncol = norm_key(col)
            if key in ("cpu_frame_time_ms", "gpu_frame_time_ms"):
                u = _unit_from_name(col) or "ms"
                vals = [v * UNIT_TO_MS[u] for v in vals]
            elif key in ("ram_usage_mb", "vram_usage_mb"):
                if "gb" in ncol:
                    vals = [v * 1024.0 for v in vals]
                elif ncol.endswith("bytes") or "bytes" in ncol:
                    vals = [v / (1024.0 * 1024.0) for v in vals]
            if key not in raw_lists:
                raw_lists[key] = []
                meta[key] = {"column": col, "sources": []}
            raw_lists[key].extend(vals)
            if path not in meta[key]["sources"]:
                meta[key]["sources"].append(path)
    out: Dict[str, Dict[str, Any]] = {}
    for key, vals in raw_lists.items():
        out[key] = {
            "mean": sum(vals) / len(vals),
            "max": max(vals),
            "min": min(vals),
            "samples": len(vals),
            "column": meta[key]["column"],
            "sources": meta[key]["sources"],
        }
    return out, issues


def _merge_summary_fallback(run_dir: str, manifest: Dict[str, Any], out: Dict[str, Dict[str, Any]]) -> List[str]:
    """Use run_summary.json only for auxiliary telemetry-like metrics, never for FPS-derived metrics."""
    used = []
    cands = [p for p in _list_run_files(run_dir) if os.path.basename(p).lower() in ("run_summary.json", "summary.json")]
    summaries = []
    for p in cands:
        data, err = _load_json(p)
        if isinstance(data, dict):
            summaries.append((p, data))
    if isinstance(manifest, dict) and isinstance(manifest.get("summary"), dict):
        summaries.append(("<manifest.summary>", manifest["summary"]))
    if not summaries:
        return used
    alias_map = {
        "cpu_frame_time_ms": ["cpu_frame_time_ms", "avg_cpu_frame_time_ms", "cpu_frame_ms", "cpu_ms"],
        "gpu_frame_time_ms": ["gpu_frame_time_ms", "avg_gpu_frame_time_ms", "gpu_frame_ms", "gpu_ms"],
        "gpu_usage_pct": ["gpu_usage_pct", "avg_gpu_usage_pct", "gpu_util_pct"],
        "gpu_temp_c": ["gpu_temp_c", "avg_gpu_temp_c"],
        "gpu_power_w": ["gpu_power_w", "avg_gpu_power_w"],
        "ram_usage_mb": ["ram_usage_mb", "avg_ram_usage_mb", "ram_used_mb"],
        "vram_usage_mb": ["vram_usage_mb", "avg_vram_usage_mb", "vram_used_mb"],
    }
    for name, (p, s) in zip(range(len(summaries)), summaries):
        for key, aliases in alias_map.items():
            if key in out:
                continue
            v = to_float(pick(s, aliases))
            if v is None:
                v = to_float(deep_find(s, aliases, max_depth=2))
            if v is not None:
                out[key] = {"mean": v, "max": None, "min": None, "samples": 1, "column": "summary", "sources": [p]}
                used.append(key)
    return used


def parse_run(run: Dict[str, Any], exclude_prefix: Optional[str] = None) -> Dict[str, Any]:
    """Parse one run directory. Returns parse result with metrics + diagnostics."""
    run_dir = run["run_dir"]
    manifest = run.get("manifest") or {}
    files = _list_run_files(run_dir)
    result: Dict[str, Any] = {
        "run": run,
        "frame_file": None,
        "telemetry_files": [],
        "columns": [],
        "rows_total": 0,
        "valid_frames": 0,
        "invalid_values": 0,
        "unit": None,
        "unit_source": None,
        "frame_time_column": None,
        "timestamps": None,
        "declared": {},
        "summary": {},
        "issues": [],
        "telemetry": {},
        "frame_series_hash": None,
        "frame_times_ms": None,
    }
    if exclude_prefix and os.path.normcase(os.path.abspath(run_dir)).startswith(os.path.normcase(os.path.abspath(exclude_prefix))):
        result["issues"].append({"type": "excluded_path", "message": "run dir is inside excluded prefix"})
        return result

    ff = _resolve_frame_file(run_dir, manifest, files)
    if not ff:
        result["issues"].append({"type": "missing_frame_file", "message": "no frame-time file found"})
        return result
    result["frame_file"] = ff
    cols, rows, err = _read_table(ff)
    if err or not cols:
        result["issues"].append({"type": "empty_csv" if err == "empty file" else "parse_error", "message": str(err)})
        return result
    result["columns"] = cols
    result["rows_total"] = len(rows)
    ft_col = None
    explicit_col = deep_find(manifest, ["frame_time_column", "frame_column", "fps_column"])
    if isinstance(explicit_col, str):
        ft_col = _find_col(cols, [norm_key(explicit_col)])
    if not ft_col:
        ft_col = _find_col(cols, FRAME_COL_ALIASES)
    if not ft_col:
        for c in cols:
            nk = norm_key(c)
            if nk.startswith("frametime") and not any(x in nk for x in ("gpu", "cpu", "render", "present")):
                ft_col = c
                break
    if not ft_col:
        result["issues"].append({"type": "missing_frame_column", "message": "no frame-time column; columns=" + ",".join(cols)})
        return result
    result["frame_time_column"] = ft_col

    # gather raw numeric values + invalid count
    raw_vals = []
    invalid = 0
    invalid_samples = []
    for idx, r in enumerate(rows, start=2):  # header is line 1
        cell = r.get(ft_col)
        f = to_float(cell)
        if f is None or f <= 0:
            invalid += 1
            if len(invalid_samples) < 5:
                invalid_samples.append({"record": idx, "value": cell})
            continue
        raw_vals.append(f)
    result["invalid_values"] = invalid
    result["invalid_samples"] = invalid_samples
    if not raw_vals:
        result["issues"].append({"type": "no_valid_frames", "message": "all frame-time values invalid or file empty"})
        return result

    unit, unit_src = _detect_unit(ft_col, manifest, raw_vals, kind="frame")
    result["unit"] = unit
    result["unit_source"] = unit_src
    if unit_src.startswith("heuristic"):
        result["issues"].append({"type": "unit_inferred", "message": "frame-time unit inferred from magnitude (" + unit + ")"})
    ft_ms = convert_to_ms(raw_vals, unit)
    result["frame_times_ms"] = ft_ms

    # optional timestamps / auxiliary columns inside the frame CSV
    tcol = _find_col(cols, TIME_ALIASES)
    ts_info = None
    if tcol:
        tvals = []
        for idx, r in enumerate(rows, start=2):
            f = to_float(r.get(tcol))
            if f is not None:
                tvals.append((idx, f))
        n_time = sum(1 for idx, r in enumerate(rows, start=2) if to_float(r.get(tcol)) is not None)
        if n_time >= len(rows) * 0.99 and n_time >= 2:
            tv = [v for _, v in tvals]
            dec = 0
            dup = 0
            max_back = 0.0
            for a, b in zip(tv, tv[1:]):
                if b < a:
                    dec += 1
                    max_back = max(max_back, a - b)
                elif b == a:
                    dup += 1
            ts_info = {"column": tcol, "samples": len(tv), "first": tv[0], "last": tv[-1],
                       "non_monotonic": dec, "duplicates": dup, "max_backstep": max_back,
                       "looks_like_qpc": ("qpc" in norm_key(tcol)) and (tv[-1] - tv[0] > 1e6)}
        result["timestamps"] = ts_info

    # direct telemetry columns in frame CSV
    direct: Dict[str, Dict[str, Any]] = {}
    direct_spec = {
        "cpu_frame_time_ms": CPU_FT_ALIASES,
        "gpu_frame_time_ms": GPU_FT_ALIASES,
        "gpu_usage_pct": GPU_USAGE_ALIASES,
        "gpu_temp_c": GPU_TEMP_ALIASES,
        "gpu_power_w": GPU_POWER_ALIASES,
        "ram_usage_mb": RAM_ALIASES,
        "vram_usage_mb": VRAM_ALIASES,
        "proc_vram_mb": PROC_VRAM_ALIASES,
    }
    for key, aliases in direct_spec.items():
        c = _find_col(cols, aliases)
        if not c:
            continue
        vals = []
        for r in rows:
            f = to_float(r.get(c))
            if f is not None:
                vals.append(f)
        if not vals:
            continue
        ncol = norm_key(c)
        if key in ("cpu_frame_time_ms", "gpu_frame_time_ms"):
            u = _unit_from_name(c) or "ms"
            vals = [v * UNIT_TO_MS[u] for v in vals]
        elif key in ("ram_usage_mb", "vram_usage_mb"):
            if "gb" in ncol:
                vals = [v * 1024.0 for v in vals]
        direct[key] = {"mean": sum(vals) / len(vals), "max": max(vals), "min": min(vals), "samples": len(vals),
                       "column": c, "sources": [ff]}

    tele_files = _resolve_telemetry_files(run_dir, manifest, files)
    result["telemetry_files"] = tele_files
    qpc_lo = to_float(deep_find(manifest, ["start_qpc"]))
    qpc_hi = to_float(deep_find(manifest, ["end_qpc"]))
    qpc_window = (qpc_lo, qpc_hi) if (qpc_lo and qpc_hi and qpc_hi > qpc_lo) else None
    tele, tele_issues = _aggregate_telemetry(tele_files, qpc_window)
    for it in tele_issues:
        result["issues"].append({"type": "telemetry_parse", "message": it.get("issue", ""), "path": it.get("path")})
    merged = dict(direct)
    merged.update(tele)  # window telemetry takes precedence for aux metrics; direct fills gaps
    _merge_summary_fallback(run_dir, manifest, merged)
    result["telemetry"] = merged

    # compute primary frame metrics
    fm = compute_frame_metrics(ft_ms)
    metrics: Dict[str, Optional[float]] = {}
    metrics.update(fm)
    metrics["cpu_frame_time_ms"] = merged.get("cpu_frame_time_ms", {}).get("mean")
    metrics["gpu_frame_time_ms"] = merged.get("gpu_frame_time_ms", {}).get("mean")
    metrics["gpu_usage_pct"] = merged.get("gpu_usage_pct", {}).get("mean")
    metrics["gpu_temp_c"] = merged.get("gpu_temp_c", {}).get("mean")
    metrics["gpu_temp_max_c"] = merged.get("gpu_temp_c", {}).get("max")
    metrics["gpu_power_w"] = merged.get("gpu_power_w", {}).get("mean")
    metrics["ram_usage_mb"] = merged.get("ram_usage_mb", {}).get("mean")
    metrics["ram_peak_mb"] = merged.get("ram_usage_mb", {}).get("max")
    metrics["vram_usage_mb"] = merged.get("vram_usage_mb", {}).get("mean")
    metrics["vram_peak_mb"] = merged.get("vram_usage_mb", {}).get("max")
    metrics["proc_vram_mb"] = merged.get("proc_vram_mb", {}).get("mean")
    metrics["capture_duration_s"] = fm["capture_duration_s"]
    metrics["frame_count"] = fm["frame_count"]
    result["summary"] = metrics
    result["valid_frames"] = len(raw_vals)

    # declared summary values (for consistency checks)
    declared = {
        "avg_fps": deep_find(manifest, ["avg_fps", "average_fps", "fps", "mean_fps"]),
        "frame_count": deep_find(manifest, ["total_captured_frames", "frame_count", "frames", "total_frames", "valid_frames"]),
        "duration_s": deep_find(manifest, ["duration_s", "duration_seconds", "duration", "capture_duration_s"]),
    }
    for p in files:
        if os.path.basename(p).lower() in ("run_summary.json", "summary.json"):
            data, err = _load_json(p)
            if isinstance(data, dict):
                for k, aliases in (("avg_fps", ["avg_fps", "average_fps", "fps", "mean_fps"]),
                                   ("frame_count", ["total_captured_frames", "frame_count", "frames", "total_frames", "valid_frames"]),
                                   ("duration_s", ["duration_s", "duration_seconds", "duration", "capture_duration_s"])):
                    if declared.get(k) in (None, ""):
                        declared[k] = pick(data, aliases) or deep_find(data, [k + "_value"], max_depth=1)
                declared.setdefault("_summary_path", p)
    result["declared"] = {k: v for k, v in declared.items() if v not in (None, "")}

    # series hash (rounded ms) for duplicate-series detection
    h = hashlib.sha256()
    for v in ft_ms:
        h.update(("%.6f," % v).encode("ascii"))
    result["frame_series_hash"] = h.hexdigest()
    return result


def percentile_linear(sorted_values: Sequence[float], p: float) -> float:
    """Linear-interpolation percentile on an ascending sorted list (same as numpy default)."""
    n = len(sorted_values)
    if n == 0:
        raise ValueError("empty sequence")
    if n == 1:
        return float(sorted_values[0])
    pos = (n - 1) * p
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_values[int(pos)])
    frac = pos - lo
    return float(sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * frac)


def compute_frame_metrics(ft_ms: Sequence[float]) -> Dict[str, Optional[float]]:
    """Compute frame-time metrics from a sequence of frame intervals in milliseconds.

    Definitions:
      avg_fps          = 1000 * N / sum(ft_ms)            (valid frames / valid capture time)
      capture_duration = sum(ft_ms) / 1000
      1% low (FPS)     = 1000 * k / sum(slowest k frame times), k = max(1, floor(0.01*N))
      0.1% low (FPS)   = same with k = max(1, floor(0.001*N))
      P95 / P99        = linear-interpolated percentiles of frame time
      stddev           = sample standard deviation (ddof=1); N/A when N<2
    """
    vals = [float(v) for v in ft_ms if v is not None and math.isfinite(float(v)) and float(v) > 0]
    n = len(vals)
    if n == 0:
        return {"avg_fps": None, "low_1pct_fps": None, "low_0_1pct_fps": None, "avg_frame_time_ms": None,
                "p95_frame_time_ms": None, "p99_frame_time_ms": None, "frame_time_stddev_ms": None,
                "capture_duration_s": None, "frame_count": 0}
    total = sum(vals)
    mean = total / n
    asc = sorted(vals)
    desc = asc[::-1]
    k1 = max(1, int(math.floor(n * 0.01)))
    k01 = max(1, int(math.floor(n * 0.001)))
    low1 = 1000.0 * k1 / sum(desc[:k1])
    low01 = 1000.0 * k01 / sum(desc[:k01])
    std = statistics.stdev(vals) if n >= 2 else None
    return {
        "avg_fps": 1000.0 * n / total,
        "low_1pct_fps": low1,
        "low_0_1pct_fps": low01,
        "avg_frame_time_ms": mean,
        "p95_frame_time_ms": percentile_linear(asc, 0.95),
        "p99_frame_time_ms": percentile_linear(asc, 0.99),
        "frame_time_stddev_ms": std,
        "capture_duration_s": total / 1000.0,
        "frame_count": n,
        "mean_frame_time_implied_fps": 1000.0 / mean,
        "slowest_1pct_count": k1,
        "slowest_0_1pct_count": k01,
    }


# ---------------------------------------------------------------------------
# Group aggregation
# ---------------------------------------------------------------------------
GROUP_FIELDS = ["engine", "resolution", "cars", "scenario", "weather", "phase"]


def group_key(run: Dict[str, Any]) -> Tuple[str, str, str, str, str, str]:
    cars = run.get("cars")
    return (run.get("engine", "UNKNOWN"), run.get("resolution", "UNKNOWN"),
            str(cars) if cars is not None else "UNKNOWN", run.get("scenario", "UNKNOWN"),
            run.get("weather", "UNKNOWN"), run.get("phase", "Baseline"))


def aggregate_runs(parsed: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Return (run_rows, group_rows). Runs first aggregated independently, then mean/std/cv per group."""
    run_rows = []
    for p in parsed:
        run = p["run"]
        row = {"run_id": run["run_id"], "run_dir": run["run_dir"], "engine": run["engine"],
               "resolution": run["resolution"], "render_resolution": run.get("render_resolution") or "",
               "cars": run["cars"] if run["cars"] is not None else NA, "scenario": run["scenario"],
               "weather": run.get("weather", "UNKNOWN"), "phase": run["phase"], "repeat": run["repeat"] if run["repeat"] is not None else NA,
               "process_name": run.get("process_name") or NA,
               "frame_file": p.get("frame_file") or NA, "frame_time_column": p.get("frame_time_column") or NA,
               "unit": p.get("unit") or NA, "unit_source": p.get("unit_source") or NA,
               "rows_total": p.get("rows_total", 0), "valid_frames": p.get("valid_frames", 0),
               "invalid_values": p.get("invalid_values", 0)}
        for m, _unit in METRICS:
            v = p.get("summary", {}).get(m)
            row[m] = v if v is not None else NA
        run_rows.append(row)

    groups: Dict[Tuple[str, str, str, str, str, str], List[Dict[str, Any]]] = {}
    for p in parsed:
        groups.setdefault(group_key(p["run"]), []).append(p)

    group_rows = []
    for gkey in sorted(groups.keys()):
        items = groups[gkey]
        row: Dict[str, Any] = {"engine": gkey[0], "resolution": gkey[1], "cars": gkey[2], "scenario": gkey[3],
                               "weather": gkey[4], "phase": gkey[5], "repeats": len(items),
                               "run_ids": ";".join(sorted(p["run"]["run_id"] for p in items))}
        for m, _unit in METRICS:
            vals = [float(p["summary"][m]) for p in items if p.get("summary", {}).get(m) is not None]
            row[m + "_mean"] = (sum(vals) / len(vals)) if vals else NA
            if len(vals) >= 2:
                sd = statistics.stdev(vals)
                row[m + "_std"] = sd
                row[m + "_cv_pct"] = (sd / abs(sum(vals) / len(vals)) * 100.0) if sum(vals) != 0 else NA
            else:
                row[m + "_std"] = NA
                row[m + "_cv_pct"] = NA
            row[m + "_n"] = len(vals)
        group_rows.append(row)
    return run_rows, group_rows


def fmt_csv(v: Any) -> Any:
    if v is None:
        return NA
    if isinstance(v, float):
        if not math.isfinite(v):
            return NA
        return ("%.4f" % v).rstrip("0").rstrip(".") if abs(v) < 1e6 else "%.2f" % v
    return v


def now_iso() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")
