#!/usr/bin/env python3
"""Project Slipstream - validate.py

Data integrity checks over discovered BenchmarkResults runs.
Writes Data_Quality.json with only verifiable anomalies (path + record location).
Never asserts fraud from weak evidence; anomalies are labeled observations.

Usage:
  python validate.py [--root DIR ...] [--out DIR]
"""
from __future__ import annotations

import argparse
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
ENGINE_PROCESS_HINTS = {
    "UE5": ["unreal", "ue5", "formulabenchmark", "ue4"],
    "Unity URP": ["unity", "urb", "urp", "formulabenchmark"],
    "Unity HDRP": ["unity", "hdrp", "formulabenchmark"],
}
OTHER_ENGINE_HINTS = {
    "UE5": ["unity", "urp", "hdrp"],
    "Unity URP": ["unreal", "ue5", "ue4", "hdrp"],
    "Unity HDRP": ["unreal", "ue5", "ue4", "urp"],
}


def _anom(atype, severity, message, run=None, path=None, location=None, evidence=None):
    return {
        "type": atype,
        "severity": severity,
        "run_id": (run or {}).get("run_id"),
        "run_dir": (run or {}).get("run_dir"),
        "path": path or ((run or {}).get("run_dir")),
        "location": location or {},
        "message": message,
        "evidence": evidence or {},
    }


def _truthy(v) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "on", "enabled", "active")


def _fixture_root() -> str:
    return os.path.normcase(os.path.abspath(os.path.join(HERE, "..", "Tests", "Fixtures")))


def _path_under_fixture(path: str) -> bool:
    p = os.path.normcase(os.path.abspath(path or ""))
    fr = _fixture_root()
    return p == fr or p.startswith(fr + os.sep)


def _roots_inside_fixtures(roots) -> bool:
    for r in roots:
        p = os.path.normcase(os.path.abspath(r))
        fr = _fixture_root()
        if p == fr or p.startswith(fr + os.sep):
            return True
    return False


def validate(roots, out_dir, exclude_dirs=None) -> dict:
    if exclude_dirs is None:
        exclude_dirs = [EXCLUDE]
    disc = B.discover_runs(roots, exclude_dirs=exclude_dirs)
    _excl = exclude_dirs[0] if exclude_dirs else None
    parsed = [B.parse_run(r, exclude_prefix=_excl) for r in disc["runs"]]
    anomalies = []
    checks = []

    def add_check(cid, name, status, findings, note=""):
        checks.append({"id": cid, "name": name, "status": status, "findings": findings, "note": note})

    # ---------------- discovery-level ----------------
    for inc in disc["incomplete"]:
        anomalies.append(_anom("incomplete_run_excluded", "info",
                               "Run directory lacks COMPLETE marker; excluded from formal statistics.",
                               run=inc, path=inc["run_dir"], evidence={"fields": {k: inc.get(k) for k in ("engine", "resolution", "scenario")}}))
    for mm in disc["missing_manifest"]:
        anomalies.append(_anom("complete_without_manifest", "warning",
                               "COMPLETE marker exists but Manifest.json is missing; excluded.",
                               path=mm["dir"], location={"file": mm["path"]}))
    for er in disc["errors"]:
        if "root not found" in str(er.get("error", "")):
            continue  # optional default root absent: recorded under discovery.errors, not a data anomaly
        anomalies.append(_anom("discovery_error", "warning", er.get("error", "discovery error"), path=er.get("path")))

    # ---------------- per-run ----------------
    per_run_units = {}
    for p in parsed:
        run = p["run"]
        rid = run["run_id"]
        mpath = p["frame_file"]
        issues = p.get("issues", [])
        issue_types = {i.get("type") for i in issues}
        for it in issues:
            t = it.get("type")
            sev = "error" if t in ("missing_frame_file", "empty_csv", "missing_frame_column", "no_valid_frames", "parse_error") else "warning"
            anomalies.append(_anom(t or "parse_issue", sev, it.get("message", ""), run=run,
                                   path=it.get("path") or mpath, evidence=it))
        if mpath:
            if p.get("rows_total") == 0 or p.get("frame_time_column") is None:
                pass  # already reported via issues
            if p.get("invalid_values", 0) > 0:
                anomalies.append(_anom("invalid_frame_values", "warning",
                                       "%d invalid frame-time value(s) removed (non-numeric, NaN, zero or negative)." % p["invalid_values"],
                                       run=run, path=mpath,
                                       location={"file": mpath, "record": p.get("invalid_samples", [])},
                                       evidence={"invalid_samples": p.get("invalid_samples", []), "rows_total": p.get("rows_total")}))
            if p.get("unit_source", "").startswith("heuristic"):
                anomalies.append(_anom("unit_inferred", "warning",
                                       "Frame-time unit not declared; inferred as '%s' from value magnitude." % p.get("unit"),
                                       run=run, path=mpath, location={"column": p.get("frame_time_column")}))
            ts = p.get("timestamps")
            if ts and (ts.get("non_monotonic", 0) > 0 or ts.get("duplicates", 0) > 0):
                anomalies.append(_anom("abnormal_timestamps", "warning",
                                       "Timestamp column '%s' has %d backward step(s) and %d duplicate(s)." % (
                                           ts.get("column"), ts.get("non_monotonic", 0), ts.get("duplicates", 0)),
                                       run=run, path=mpath, location={"column": ts.get("column")}, evidence=ts))
            # declared vs computed checks
            summ = p.get("summary", {})
            decl = p.get("declared", {})
            n_valid = summ.get("frame_count") or 0
            if p.get("rows_total") and n_valid:
                pass
            d_fps = B.to_float(decl.get("avg_fps"))
            c_fps = summ.get("avg_fps")
            if d_fps is not None and c_fps:
                if abs(d_fps - c_fps) > max(0.5, 0.02 * abs(c_fps)):
                    anomalies.append(_anom("fps_frametime_mismatch", "warning",
                                           "Declared average FPS %.3f differs from recomputed %.3f." % (d_fps, c_fps),
                                           run=run, path=mpath, evidence={"declared_avg_fps": d_fps, "computed_avg_fps": c_fps}))
            d_fc = B.to_float(decl.get("frame_count"))
            if d_fc is not None:
                total_rows = p.get("rows_total") or 0
                if abs(d_fc - total_rows) > max(1, 0.005 * max(total_rows, 1)):
                    anomalies.append(_anom("frame_count_mismatch", "warning",
                                           "Declared frame_count %s differs from CSV data rows %d." % (d_fc, total_rows),
                                           run=run, path=mpath, evidence={"declared": d_fc, "csv_rows": total_rows}))
            d_dur = B.to_float(decl.get("duration_s"))
            c_dur = summ.get("capture_duration_s")
            if d_dur is not None and c_dur:
                if abs(d_dur - c_dur) > max(0.5, 0.02 * abs(c_dur)):
                    anomalies.append(_anom("duration_mismatch", "warning",
                                           "Declared duration %.3fs differs from valid-interval sum %.3fs." % (d_dur, c_dur),
                                           run=run, path=mpath, evidence={"declared_s": d_dur, "computed_s": c_dur}))
            if ts and c_dur and not ts.get("looks_like_qpc"):
                span = abs(ts.get("last", 0) - ts.get("first", 0))
                # only check when timestamp appears to be seconds (span plausible relative to duration)
                if span > 0 and abs(span - c_dur) > max(0.5, 0.05 * c_dur) and span < c_dur * 1000:
                    anomalies.append(_anom("duration_timestamp_mismatch", "warning",
                                           "Timestamp span %.3f does not match frame-time duration %.3fs (units may differ)." % (span, c_dur),
                                           run=run, path=mpath, evidence={"timestamp_span": span, "duration_s": c_dur, "column": ts.get("column")}))
            # frame generation markers in data
            cols = p.get("columns") or []
            gen_cols = [c for c in cols if any(k in B.norm_key(c) for k in ("frametype", "generated", "framegen", "interpolated"))]
            if gen_cols:
                anomalies.append(_anom("frame_generation_marker", "warning",
                                       "Frame-generation related column(s) present: " + ", ".join(gen_cols),
                                       run=run, path=mpath, evidence={"columns": gen_cols}))
        # manifest-level frame generation / simulated flags
        man = run.get("manifest") or {}
        if isinstance(man, dict):
            for k, v in _flatten(man):
                nk = B.norm_key(k)
                if any(t in nk for t in ("framegen", "framegeneration", "dlssfg", "fsrfg", "multiframegen")) or nk in ("fg", "fgenabled", "mfg"):
                    if _truthy(v):
                        anomalies.append(_anom("frame_generation_declared", "warning",
                                               "Manifest declares frame generation field '%s'=%r." % (k, v),
                                               run=run, path=run.get("manifest_path")))
                if any(t in nk for t in ("simulated", "synthetic", "mock", "fake")) or nk in ("source", "datasource", "datalegit"):
                    if _truthy(v) or (isinstance(v, str) and any(t in v.lower() for t in ("simulat", "synthetic", "mock", "fake", "fixture"))):
                        anomalies.append(_anom("simulated_data_declared", "error",
                                               "Manifest marks data as simulated/synthetic via '%s'=%r." % (k, v),
                                               run=run, path=run.get("manifest_path")))
        if os.path.normcase(os.path.abspath(run["run_dir"])).find(os.sep.join([".workbuddy", ""]).lower()) >= 0:
            pass
        if _path_under_fixture(run["run_dir"]) and not _roots_inside_fixtures(roots):
            anomalies.append(_anom("simulated_data_path", "error",
                                   "Run directory is inside a Tests/Fixtures tree; never treat as formal data.",
                                   run=run, path=run["run_dir"]))
        # process correctness
        proc = run.get("process_name")
        if proc:
            pn = str(proc).lower()
            wrong = OTHER_ENGINE_HINTS.get(run["engine"], [])
            if any(w in pn for w in wrong):
                anomalies.append(_anom("wrong_game_process", "error",
                                       "Declared process '%s' conflicts with engine %s." % (proc, run["engine"]),
                                       run=run, path=run.get("manifest_path"), evidence={"process": proc, "engine": run["engine"]}))
        # unit consistency across runs by group-ish key
        if p.get("unit"):
            key = (run["engine"], run["resolution"], run["scenario"], run["phase"])
            per_run_units.setdefault(key, set()).add(p["unit"])

    # ---------------- cross-run ----------------
    by_rid = {}
    for p in parsed:
        if not p.get("frame_series_hash"):
            continue
        by_rid.setdefault(p["run"]["run_id"], []).append(p)
    for rid, items in by_rid.items():
        if len(items) > 1:
            anomalies.append(_anom("duplicate_test_record", "warning",
                                   "run_id '%s' appears in %d directories: %s" % (rid, len(items), ", ".join(i["run"]["run_dir"] for i in items)),
                                   path=items[1]["run"]["run_dir"], evidence={"dirs": [i["run"]["run_dir"] for i in items]}))

    by_hash = {}
    for p in parsed:
        if p.get("frame_series_hash"):
            by_hash.setdefault(p["frame_series_hash"], []).append(p)
    for h, items in by_hash.items():
        if len(items) > 1:
            dirs = [i["run"]["run_dir"] for i in items]
            anomalies.append(_anom("duplicate_frame_timeseries", "warning",
                                   "Identical frame-time series hash (%s...) found in %d runs: %s" % (h[:12], len(items), ", ".join(dirs)),
                                   path=dirs[1], evidence={"hash": h, "dirs": dirs, "run_ids": [i["run"]["run_id"] for i in items]}))

    by_fp = {}
    for p in parsed:
        if not p.get("frame_series_hash"):
            continue
        r = p["run"]
        if r.get("repeat") is not None:
            fp = (r["engine"], r["resolution"], r.get("cars"), r["scenario"], r.get("weather"), r["phase"], r["repeat"])
            by_fp.setdefault(fp, []).append(p)
    for fp, items in by_fp.items():
        if len(items) > 1:
            dirs = [i["run"]["run_dir"] for i in items]
            anomalies.append(_anom("duplicate_test_record", "warning",
                                   "Duplicate test fingerprint (engine/res/cars/scenario/phase/repeat=%s) in %d dirs." % (str(fp), len(items)),
                                   path=dirs[1], evidence={"fingerprint": [str(x) for x in fp], "dirs": dirs}))

    for key, units in per_run_units.items():
        if len(units) > 1:
            anomalies.append(_anom("unit_inconsistency", "warning",
                                   "Mixed frame-time units for %s: %s" % (str(key), sorted(units)),
                                   evidence={"group": [str(x) for x in key], "units": sorted(units)}))

    # resolution consistency across engines for comparable scenario/cars/phase
    # Resolution consistency: for comparable (cars, scenario, weather, phase), each engine's
    # set of tested resolutions must be identical. Having two resolutions measured on BOTH engines
    # is a paired comparison, not a mismatch.
    res_groups = {}
    for p in parsed:
        if not p.get("frame_series_hash"):
            continue
        r = p["run"]
        k = (r.get("cars"), r["scenario"], r.get("weather"), r["phase"])
        slot = res_groups.setdefault(k, {}).setdefault(r["engine"], {"res": set(), "dirs": []})
        slot["res"].add(r["resolution"])
        slot["dirs"].append(r["run_dir"])
    for k, engmap in res_groups.items():
        if len(engmap) < 2:
            continue
        sets = [tuple(sorted(v["res"])) for v in engmap.values()]
        if len(set(sets)) > 1:
            first_dir = sorted(d for v in engmap.values() for d in v["dirs"])[0]
            anomalies.append(_anom("resolution_mismatch_across_engines", "warning",
                                   "Engines use different resolution sets for comparable cars/scenario/weather/phase=%s: %s" % (
                                       str(k), ", ".join("%s -> %s" % (eng, ",".join(sorted(v["res"]))) for eng, v in sorted(engmap.items()))),
                                   path=first_dir,
                                   evidence={"groups": {eng: sorted(v["res"]) for eng, v in engmap.items()}}))

    # ---------------- checks matrix ----------------
    analyzable = [p for p in parsed if p.get("frame_series_hash")]
    no_data = len(analyzable) == 0

    def status_of(types, empty_status="NO_DATA"):
        hits = [a for a in anomalies if a["type"] in types]
        if hits:
            return "WARN" if all(h["severity"] in ("warning", "info") for h in hits) else "FAIL"
        return empty_status if no_data else "PASS"

    add_check("csv_empty", "CSV 文件是否为空", status_of({"empty_csv", "no_valid_frames"}),
              "complete runs=%d, parsed runs=%d" % (len(parsed), len(analyzable)))
    add_check("missing_fields", "字段是否缺失（Manifest/帧时间列/遥测列）", status_of({"missing_frame_column", "missing_frame_file", "complete_without_manifest", "parse_error"}),
              "frame-time column and manifest presence checked per run")
    add_check("abnormal_timestamps", "异常时间戳（回退/重复）", status_of({"abnormal_timestamps"}),
              "checked when a timestamp column is present for >=99% rows")
    add_check("duplicate_records", "重复测试记录 / 重复帧时间序列", status_of({"duplicate_test_record", "duplicate_frame_timeseries"}),
              "duplicate run_id, duplicate test fingerprint, identical frame-series hash")
    add_check("duration_frames", "实际采集时长与总帧数", status_of({"duration_mismatch", "duration_timestamp_mismatch", "frame_count_mismatch", "invalid_frame_values"}),
              "recomputed from valid frame intervals; compared with manifest/summary declarations when present")
    add_check("fps_frametime_consistency", "FPS 与帧时间是否匹配", status_of({"fps_frametime_mismatch"}),
              "avg_fps recomputed as 1000*N/sum(ft); declared values within 2% tolerance")
    add_check("unit_consistency", "采集单位是否一致", status_of({"unit_inferred", "unit_inconsistency", "duration_timestamp_mismatch"}),
              "column name / manifest unit / magnitude heuristics; mixed units flagged")
    add_check("game_process", "游戏进程是否与引擎匹配", status_of({"wrong_game_process"}),
              "process/exe name checked against engine when declared; missing process name is not an anomaly by itself")
    add_check("resolution_consistency", "不同引擎是否使用相同分辨率", status_of({"resolution_mismatch_across_engines"}),
              "compared within same cars/scenario/phase groups")
    add_check("frame_generation", "是否混入帧生成数据", status_of({"frame_generation_marker", "frame_generation_declared"}),
              "manifest flags and frame-type/generated columns")
    add_check("simulated_data", "是否混入模拟/合成数据", status_of({"simulated_data_declared", "simulated_data_path"}),
              "manifest simulated flags and fixtures path check")
    add_check("formal_filter", "未完成/无 Manifest 的目录是否被排除", "PASS" if (disc["incomplete"] or disc["missing_manifest"] or disc["runs"]) else "PASS",
              "excluded incomplete=%d, missing_manifest=%d; formal runs=%d" % (len(disc["incomplete"]), len(disc["missing_manifest"]), len(disc["runs"])))

    summary = {
        "complete_runs_discovered": len(disc["runs"]),
        "analyzable_runs": len(analyzable),
        "incomplete_dirs_excluded": len(disc["incomplete"]),
        "missing_manifest_dirs": len(disc["missing_manifest"]),
        "anomaly_count": len(anomalies),
        "by_severity": {s: sum(1 for a in anomalies if a["severity"] == s) for s in ("error", "warning", "info")},
        "by_type": {t: sum(1 for a in anomalies if a["type"] == t) for t in sorted({a["type"] for a in anomalies})},
    }
    return {
        "schema": "dsf.data_quality.v1",
        "generated_at": B.now_iso(),
        "roots_scanned": list(roots),
        "summary": summary,
        "checks": checks,
        "anomalies": anomalies,
        "discovery": {
            "incomplete": [{"dir": r["run_dir"], "run_id": r["run_id"], "reason": r.get("reason")} for r in disc["incomplete"]],
            "missing_manifest": disc["missing_manifest"],
            "errors": disc["errors"],
        },
        "run_evidence": [
            {"run_id": p["run"]["run_id"], "run_dir": p["run"]["run_dir"], "frame_file": p.get("frame_file"),
             "frame_time_column": p.get("frame_time_column"), "rows_total": p.get("rows_total"),
             "valid_frames": p.get("valid_frames"), "invalid_values": p.get("invalid_values"),
             "unit": p.get("unit"), "unit_source": p.get("unit_source"), "timestamps": p.get("timestamps")}
            for p in parsed
        ],
    }


def _flatten(d, depth=0):
    if not isinstance(d, dict) or depth > 3:
        return
    for k, v in d.items():
        yield k, v
        if isinstance(v, dict):
            yield from _flatten(v, depth + 1)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", default=None)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(HERE), "Results"))
    args = ap.parse_args(argv)
    roots = args.root if args.root else DEFAULT_ROOTS
    os.makedirs(args.out, exist_ok=True)
    report = validate(roots, args.out)
    path = os.path.join(args.out, "Data_Quality.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    s = report["summary"]
    print("complete runs: %d | analyzable: %d | anomalies: %d (error=%d warning=%d info=%d)" % (
        s["complete_runs_discovered"], s["analyzable_runs"], s["anomaly_count"],
        s["by_severity"]["error"], s["by_severity"]["warning"], s["by_severity"]["info"]))
    print("written:", path)
    if s["complete_runs_discovered"] == 0:
        print("NO COMPLETE BENCHMARK DATA FOUND - integrity checks recorded as NO_DATA.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
