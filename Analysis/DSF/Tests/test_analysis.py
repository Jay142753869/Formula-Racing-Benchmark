#!/usr/bin/env python3
"""Unit tests for DSF analysis/validation toolkit (stdlib unittest).

Synthetic fixtures live ONLY under Tests/Fixtures and are never mixed into Results.
Run:  python -B -m unittest discover -s Tests -v
"""
import csv
import json
import os
import shutil
import statistics
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "Scripts")
FIXTURES = os.path.join(HERE, "Fixtures")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)
import dsf_bench as B  # noqa: E402
import validate as V  # noqa: E402


def parse_frames_fixture(filename, manifest=None):
    """Parse a single frame fixture through parse_run (frame data is the only input)."""
    path = os.path.join(FIXTURES, filename)
    run = {
        "run_dir": FIXTURES, "engine": "UE5", "resolution": "1920x1200", "cars": 1,
        "scenario": "single_tt", "weather": "sunny_noon", "phase": "Baseline", "repeat": 1,
        "process_name": None, "run_id": "fixture", "manifest": dict(manifest or {}, frame_file=filename),
    }
    return B.parse_run(run)


class FrameMetricsTests(unittest.TestCase):
    def test_constant_10ms_is_100fps(self):
        p = parse_frames_fixture("frames_const_10ms.csv")
        m = p["summary"]
        self.assertEqual(p["unit"], "ms")
        self.assertEqual(m["frame_count"], 1000)
        self.assertAlmostEqual(m["avg_fps"], 100.0, places=6)
        self.assertAlmostEqual(m["avg_frame_time_ms"], 10.0, places=6)
        self.assertAlmostEqual(m["p95_frame_time_ms"], 10.0, places=6)
        self.assertAlmostEqual(m["p99_frame_time_ms"], 10.0, places=6)
        self.assertAlmostEqual(m["frame_time_stddev_ms"], 0.0, places=6)
        self.assertAlmostEqual(m["low_1pct_fps"], 100.0, places=6)
        self.assertAlmostEqual(m["low_0_1pct_fps"], 100.0, places=6)
        self.assertAlmostEqual(m["capture_duration_s"], 10.0, places=6)
        # Auxiliary metrics absent from fixture -> None -> CSV N/A, never imputed
        self.assertIsNone(m["cpu_frame_time_ms"])
        self.assertIsNone(m["gpu_frame_time_ms"])
        self.assertIsNone(m["gpu_usage_pct"])

    def test_constant_20ms_is_50fps(self):
        p = parse_frames_fixture("frames_const_20ms.csv")
        m = p["summary"]
        self.assertEqual(m["frame_count"], 500)
        self.assertAlmostEqual(m["avg_fps"], 50.0, places=6)
        self.assertAlmostEqual(m["avg_frame_time_ms"], 20.0, places=6)
        self.assertAlmostEqual(m["capture_duration_s"], 10.0, places=6)
        self.assertAlmostEqual(m["low_1pct_fps"], 50.0, places=6)

    def test_long_frames_series(self):
        p = parse_frames_fixture("frames_long.csv")
        m = p["summary"]
        vals = [10.0] * 98 + [50.0, 100.0]
        self.assertAlmostEqual(m["avg_frame_time_ms"], 11.3, places=9)
        self.assertAlmostEqual(m["avg_fps"], 100 * 1000.0 / 1130.0, places=9)
        # slowest 1% of 100 frames = 1 frame (100 ms) -> 10 fps
        self.assertAlmostEqual(m["low_1pct_fps"], 10.0, places=9)
        self.assertAlmostEqual(m["low_0_1pct_fps"], 10.0, places=9)
        self.assertAlmostEqual(m["p95_frame_time_ms"], 10.0, places=9)
        # pos = 0.99 * 99 = 98.01 -> 50 + 0.01*(100-50)
        self.assertAlmostEqual(m["p99_frame_time_ms"], 50.5, places=9)
        self.assertAlmostEqual(m["frame_time_stddev_ms"], statistics.stdev(vals), places=9)

    def test_unit_seconds_conversion(self):
        p = parse_frames_fixture("frames_seconds.csv")
        self.assertEqual(p["unit"], "s")
        self.assertEqual(p["unit_source"], "column_name")
        self.assertEqual(p["summary"]["frame_count"], 100)
        self.assertAlmostEqual(p["summary"]["avg_fps"], 100.0, places=9)
        self.assertAlmostEqual(p["summary"]["avg_frame_time_ms"], 10.0, places=9)

    def test_unit_microseconds_conversion(self):
        p = parse_frames_fixture("frames_microseconds.csv")
        self.assertEqual(p["unit"], "us")
        self.assertEqual(p["unit_source"], "column_name")
        self.assertAlmostEqual(p["summary"]["avg_fps"], 100.0, places=9)
        self.assertAlmostEqual(p["summary"]["avg_frame_time_ms"], 10.0, places=9)

    def test_unit_declared_in_manifest(self):
        # column "frame_time" has no unit suffix; manifest declares seconds
        path = os.path.join(FIXTURES, "frames_manifest_seconds.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["frame_time"])
            for _ in range(100):
                w.writerow(["0.01"])
        p = parse_frames_fixture("frames_manifest_seconds.csv", manifest={"frame_time_unit": "s"})
        self.assertEqual(p["unit"], "s")
        self.assertEqual(p["unit_source"], "manifest")
        self.assertAlmostEqual(p["summary"]["avg_fps"], 100.0, places=9)

    def test_unit_inferred_flagged(self):
        path = os.path.join(FIXTURES, "frames_unknown_unit.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["frame_time"])
            for _ in range(100):
                w.writerow(["0.01"])
        p = parse_frames_fixture("frames_unknown_unit.csv")
        self.assertEqual(p["unit"], "s")
        self.assertTrue(p["unit_source"].startswith("heuristic"))
        self.assertIn("unit_inferred", {i["type"] for i in p["issues"]})

    def test_empty_file(self):
        p = parse_frames_fixture("frames_empty.csv")
        self.assertEqual(p["rows_total"], 0)
        self.assertIn("empty_csv", {i["type"] for i in p["issues"]})
        self.assertIsNone(p["frame_times_ms"])
        self.assertEqual(p["summary"], {})

    def test_missing_field(self):
        p = parse_frames_fixture("frames_missing_field.csv")
        self.assertIn("missing_frame_column", {i["type"] for i in p["issues"]})
        self.assertIsNone(p["frame_series_hash"])
        self.assertEqual(p["summary"], {})

    def test_invalid_values_filtered(self):
        p = parse_frames_fixture("frames_invalid.csv")
        self.assertEqual(p["rows_total"], 10)
        self.assertEqual(p["valid_frames"], 5)
        self.assertEqual(p["invalid_values"], 5)
        self.assertAlmostEqual(p["summary"]["avg_fps"], 100.0, places=9)
        self.assertEqual(p["summary"]["frame_count"], 5)


class DiscoveryAndAggregationTests(unittest.TestCase):
    BATCH = os.path.join(FIXTURES, "BenchmarkResults", "batch")

    def test_complete_required(self):
        d = B.discover_runs([self.BATCH], exclude_dirs=[])
        # 3 UE5 baseline + 1 UR + 1 UE5 optimized + 2 dup + 1 sim = 8; 1 incomplete (no COMPLETE)
        self.assertEqual(len(d["runs"]), 8)
        self.assertEqual(len(d["incomplete"]), 1)
        self.assertEqual(d["incomplete"][0]["run_id"], "fx_ue5_incomplete")
        self.assertTrue(all(r["complete_marker"] for r in d["runs"]))
        # batch-layout metadata resolved from run_summary.json + run_meta.json
        r = [x for x in d["runs"] if x["run_id"] == "fx_ue5_b_r1"][0]
        self.assertEqual(r["engine"], "UE5")
        self.assertEqual(r["resolution"], "1920x1200")
        self.assertEqual(r["cars"], 1)
        self.assertEqual(r["scenario"], "single_tt")
        self.assertEqual(r["weather"], "sunny_noon")
        self.assertEqual(r["phase"], "Baseline")
        self.assertEqual(r["repeat"], 1)

    def test_self_contained_manifest_plus_complete(self):
        sc = os.path.join(FIXTURES, "BenchmarkResults", "selfcontained")
        d = B.discover_runs([sc], exclude_dirs=[])
        self.assertEqual(len(d["runs"]), 2)
        engines = sorted(r["engine"] for r in d["runs"])
        self.assertEqual(engines, ["UE5", "Unity URP"])

    def test_group_aggregation_mean_std(self):
        d = B.discover_runs([self.BATCH], exclude_dirs=[])
        parsed = [B.parse_run(r) for r in d["runs"] if r["run_id"] in ("fx_ue5_b_r1", "fx_ue5_b_r2", "fx_ue5_b_r3")]
        runs, groups = B.aggregate_runs(parsed)
        self.assertEqual(len(runs), 3)
        self.assertEqual(len(groups), 1)
        g = groups[0]
        fps = [100.0, 1000.0 / 11.0, 1000.0 / 12.0]
        self.assertEqual(g["repeats"], 3)
        self.assertAlmostEqual(g["avg_fps_mean"], sum(fps) / 3.0, places=6)
        self.assertAlmostEqual(g["avg_fps_std"], statistics.stdev(fps), places=6)
        self.assertAlmostEqual(g["avg_fps_cv_pct"], statistics.stdev(fps) / (sum(fps) / 3.0) * 100.0, places=6)
        # group has repeats=3, so _n == 3 for non-null metrics
        self.assertEqual(g["avg_fps_n"], 3)
        # telemetry from system_telemetry_window.csv
        self.assertAlmostEqual(runs[0]["gpu_usage_pct"], 92.0, places=6)
        self.assertAlmostEqual(runs[0]["cpu_frame_time_ms"], 2.0, places=6)
        self.assertAlmostEqual(runs[0]["gpu_frame_time_ms"], 8.0, places=6)


class ValidationTests(unittest.TestCase):
    BATCH = os.path.join(FIXTURES, "BenchmarkResults", "batch")

    def test_validation_flags_verifiable_anomalies(self):
        tmp = tempfile.mkdtemp(prefix="dsf_test_")
        try:
            rep = V.validate([self.BATCH], tmp, exclude_dirs=[])
            types = {a["type"] for a in rep["anomalies"]}
            self.assertIn("duplicate_frame_timeseries", types)
            self.assertIn("incomplete_run_excluded", types)
            self.assertIn("frame_generation_declared", types)
            # every anomaly carries a path
            for a in rep["anomalies"]:
                self.assertTrue(a.get("path"))
            # formal runs exclude the incomplete directory
            self.assertEqual(rep["summary"]["complete_runs_discovered"], 8)
            self.assertEqual(rep["summary"]["incomplete_dirs_excluded"], 1)
            checks = {c["id"]: c["status"] for c in rep["checks"]}
            self.assertEqual(checks["duplicate_records"], "WARN")
            self.assertEqual(checks["frame_generation"], "WARN")
            self.assertEqual(checks["simulated_data"], "PASS")
            self.assertEqual(checks["csv_empty"], "PASS")
        finally:
            shutil.rmtree(tmp)

    def test_weather_variants_and_paired_resolutions_not_flagged(self):
        pairs = os.path.join(FIXTURES, "BenchmarkResults", "pairs")
        tmp = tempfile.mkdtemp(prefix="dsf_test_")
        try:
            rep = V.validate([pairs], tmp, exclude_dirs=[])
            types = {a["type"] for a in rep["anomalies"]}
            self.assertEqual(rep["summary"]["complete_runs_discovered"], 6)
            # same engine/res/cars/scenario/phase/repeat but different weather is a distinct condition
            self.assertNotIn("duplicate_test_record", types)
            # both engines measured both resolutions -> paired comparison, not a mismatch
            self.assertNotIn("resolution_mismatch_across_engines", types)
        finally:
            shutil.rmtree(tmp)

    def test_validation_empty(self):
        tmp = tempfile.mkdtemp(prefix="dsf_test_")
        d = os.path.join(tmp, "empty_root")
        os.makedirs(d)
        try:
            rep = V.validate([d], tmp, exclude_dirs=[])
            self.assertEqual(rep["summary"]["complete_runs_discovered"], 0)
            self.assertTrue(all(c["status"] == "NO_DATA" for c in rep["checks"] if c["id"] != "formal_filter"))
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
