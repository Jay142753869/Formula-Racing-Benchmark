#!/usr/bin/env python3
"""
Comprehensive unittest suite for Formula-Racing-Benchmark Analysis, Capture,
and Live Telemetry Pipeline.

All synthetic fixture tests run strictly inside tempfile.TemporaryDirectory()
so ZERO fake data is ever written into the repository's Results/ directory.
"""

from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "Tools" / "Analysis"))
sys.path.insert(0, str(REPO_ROOT / "Tools" / "Benchmark"))
sys.path.insert(0, str(REPO_ROOT / "Tools" / "Capture"))

import analyze_benchmarks as ab  # noqa: E402
import compose_comparisons as cc  # noqa: E402
import telemetry_sidecar as ts  # noqa: E402
from Benchmark import validate_capture as vc  # noqa: E402

BATCH = "20261230T1234560000000Z_" + "0" * 32
MATRIX = json.loads((REPO_ROOT / "Configs" / "benchmark_matrix.json").read_text(encoding="utf8"))
ABLATION = json.loads((REPO_ROOT / "Configs" / "ablation_matrix.json").read_text(encoding="utf8"))


def _write_presentmon_v1(path: Path, frame_times_ms: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    t = 0.0
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.writer(fp)
        writer.writerow([
            "Application", "ProcessID", "SwapChainAddress", "Runtime",
            "SyncInterval", "PresentFlags", "AllowsTearing", "PresentMode",
            "Dropped", "TimeInSeconds", "MsBetweenPresents", "MsBetweenDisplayChange",
            "MsInPresentAPI", "MsUntilRenderComplete", "MsUntilDisplayed",
        ])
        for ft in frame_times_ms:
            t += max(0.0, ft) / 1000.0
            writer.writerow([
                "FormulaBenchmarkURP.exe", 1234, "0x1", "DXGI",
                0, 0, 1, "Hardware: Independent Flip",
                0, f"{t:.6f}", f"{ft:.4f}", f"{ft:.4f}",
                "0.12", f"{ft * 0.72:.4f}", f"{ft * 0.85:.4f}",
            ])


def _write_presentmon_v2(path: Path, frame_times_ms: list[float], gpu_busy_ratio: float = 0.78) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    t = 0.0
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.writer(fp)
        writer.writerow([
            "Application", "ProcessID", "SwapChainAddress", "PresentRuntime",
            "SyncInterval", "PresentFlags", "PresentMode", "TimeInSeconds",
            "FrameTime", "CPUBusy", "CPUWait", "GPULatency", "GPUTime", "GPUBusy", "GPUWait",
        ])
        for ft in frame_times_ms:
            t += max(0.0, ft) / 1000.0
            writer.writerow([
                "FormulaBenchmarkUE5.exe", 5678, "0x2", "DXGI",
                0, 0, "Hardware: Independent Flip", f"{t:.6f}",
                f"{ft:.4f}", f"{ft * 0.45:.4f}", f"{ft * 0.55:.4f}",
                "1.20", f"{ft * gpu_busy_ratio:.4f}", f"{ft * gpu_busy_ratio:.4f}", "0.10",
            ])


def _write_engine_frames(
    path: Path,
    frame_times_ms: list[float],
    gpu_ms: float,
    draw_calls: int,
    triangles: int,
    ram_mb: float,
    vram_mb: float,
    scenario: str,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.writer(fp)
        writer.writerow([
            "frame_idx", "sim_time_s", "track_dist_m", "speed_kmh",
            "frame_time_ms", "cpu_time_ms", "gpu_time_ms", "render_thread_ms",
            "draw_calls", "triangles", "ram_mb", "vram_mb",
        ])
        replay = vc.ReplayReference(scenario)
        sim_t = 0.0
        for i, ft in enumerate(frame_times_ms):
            sim_t += ft / 1000.0
            distance, speed = replay.sample(sim_t)
            writer.writerow([
                i, f"{sim_t:.4f}", f"{distance:.2f}", f"{speed:.2f}",
                f"{ft:.4f}", f"{ft * 0.42:.4f}", f"{gpu_ms:.4f}", f"{ft * 0.35:.4f}",
                draw_calls, triangles, f"{ram_mb:.1f}", f"{vram_mb:.1f}",
            ])


def _write_batch(root: Path, entries: list[dict]) -> None:
    batch = root / BATCH
    batch.mkdir(exist_ok=True, parents=True)
    for meta in entries:
        meta.setdefault("exe_sha256", "a" * 64)
        meta.setdefault("pm_sha256", "b" * 64)
        (Path(meta["output_dir"]) / "run_meta.json").write_text(json.dumps(meta), encoding="utf8")
    provenance = dict(configs={p.name: vc.digest(p) for p in (REPO_ROOT / "Configs").glob("*.json")})
    provenance["circuit_sha256"] = vc.digest(REPO_ROOT / "SharedAssets/Tracks/circuit_data.json")
    ledger = dict(batch_id=BATCH, runs=entries, provenance=provenance)
    (batch / "ledger.json").write_text(json.dumps(ledger), encoding="utf8")


def _fixture(root: Path, engine: str, test: str, repeat: int = 1) -> dict:
    directory = root / BATCH / engine / test / f"run_{repeat}"
    directory.mkdir(parents=True)
    case = next((c for c in MATRIX["core_matrix"] if c["id"] == test), None)
    if case:
        suite = "core"
        config = dict(case, ablation="none")
    else:
        suite = "ablation"
        plan = ABLATION[engine]
        flag = next(c["flag"] for c in plan["cases"] if c["id"] == test)
        config = dict(ABLATION["baseline_context"], ablation=flag, id=test, repeats=1,
                      experiment="Ablation", weather=plan["weather_default"], quality=plan["baseline_tier"])
    size = config.pop("resolution")
    config.update(width=size[0], height=size[1], suite=suite, cpu_sim_load=config.get("cpu_sim_load", 0),
                  scenario={1: "single_tt", 5: "pack_5", 10: "pack_10", 22: "grid_22"}[config["cars"]],
                  capture_shots=0)
    rules = MATRIX["rules"]
    meta = dict(batch_id=BATCH, run_id=f"{engine}-{test}-{repeat}", engine=engine, test_id=test,
                experiment=config["experiment"], suite=suite, repeat=repeat, status="COMPLETED",
                exit_code=0, pm_exit_code=0, sidecar_exit_code=0, source="PresentMon", config=config,
                seed=rules["fixed_seed"], warmup_seconds=30, duration_seconds=60, pid=22,
                qpc_hz=1000, launch_qpc=0, exit_qpc=92000, output_dir=str(directory))
    summary = dict(engine=vc.ENGINES[engine], render_pid=22, presentation="FullScreenWindow",
                   is_development_build=False, ready_qpc=1000, start_qpc=31000, end_qpc=91000,
                   renderer_state=dict(screen_percentage=100, dynamic_resolution=0, vsync=False,
                                       fps_cap=0, lumen_hwrt_enabled=False),
                   config=dict(config, seed=meta["seed"], warmup_s=30, duration_s=60, vsync=0, fps_cap=-1,
                               actual_width=size[0], actual_height=size[1]))
    if suite == "ablation":
        summary["ablation_evidence"] = dict(verified=True, flag=config["ablation"],
            effective_features={"vol_clouds": config["ablation"] == "none"}, changed_features=["vol_clouds"])
    (directory / "run_summary.json").write_text(json.dumps(summary), encoding="utf8")
    _write_engine_frames(directory / "engine_frames.csv", [100.] * 600, 3.0, 200, 2000, 500, 600, config["scenario"])
    with (directory / "presentmon.csv").open("w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["ProcessID", "SwapChainAddress", "QPCTime", "MsBetweenPresents"])
        for qpc in range(31000, 91001, 50):
            w.writerow([22, "0x12", qpc, 50])
    with (directory / "system_telemetry.csv").open("w", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(["pid", "qpc", "proc_alive", "proc_ram_rss_mb", "vram_used_mb", "vram_total_mb"])
        for qpc in range(31000, 91001, 1000):
            w.writerow([22, qpc, 1, 1234, 2345, 8192])
    vc.inspect_capture(directory, meta, seal=True)
    return meta


class TestPresentMonAndMetrics(unittest.TestCase):
    def test_presentmon_v1_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "pm_v1.csv"
            # Include one invalid 0.0 frame time to verify filtering
            _write_presentmon_v1(p, [10.0, 10.0, 0.0, 12.0, 8.0])
            parsed = ab.parse_presentmon_csv(p)
            self.assertEqual(parsed["format"], "presentmon_v1")
            self.assertEqual(parsed["sample_count"], 4)
            np.testing.assert_allclose(parsed["frame_times_ms"], [10.0, 10.0, 12.0, 8.0])

    def test_presentmon_v2_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "pm_v2.csv"
            _write_presentmon_v2(p, [8.0, 8.5, 9.0, 10.0], gpu_busy_ratio=0.75)
            parsed = ab.parse_presentmon_csv(p)
            self.assertEqual(parsed["format"], "presentmon_v2")
            self.assertEqual(parsed["sample_count"], 4)
            self.assertIsNotNone(parsed["gpu_busy_ms"])
            self.assertIsNotNone(parsed["cpu_busy_ms"])
            np.testing.assert_allclose(parsed["frame_times_ms"], [8.0, 8.5, 9.0, 10.0])

    def test_exact_frame_metrics_math(self) -> None:
        # 1000 frames: 988 frames @ 8.0ms, 10 frames @ 12.0ms, 1 frame @ 20.0ms (> 2*median=16ms), 1 frame @ 40.0ms (>33.33ms)
        ft = np.array([8.0] * 988 + [12.0] * 10 + [20.0, 40.0], dtype=np.float64)
        metrics = ab.compute_frame_metrics(ft, stutter_threshold_ms=33.33, stutter_spike_factor=2.0)

        expected_mean = float(np.mean(ft))
        expected_median = 8.0
        expected_p95 = float(np.percentile(ft, 95.0))
        expected_p99 = float(np.percentile(ft, 99.0))
        expected_p999 = float(np.percentile(ft, 99.9))

        self.assertEqual(metrics["frame_count"], 1000)
        self.assertAlmostEqual(metrics["avg_frame_time_ms"], expected_mean, places=6)
        self.assertAlmostEqual(metrics["median_frame_time_ms"], expected_median, places=6)
        self.assertAlmostEqual(metrics["p95_frame_time_ms"], expected_p95, places=6)
        self.assertAlmostEqual(metrics["p99_frame_time_ms"], expected_p99, places=6)
        self.assertAlmostEqual(metrics["avg_fps"], 1000.0 / expected_mean, places=6)
        self.assertAlmostEqual(metrics["fps_1pct_low"], 1000.0 / expected_p99, places=6)
        self.assertAlmostEqual(metrics["fps_01pct_low"], 1000.0 / expected_p999, places=6)
        # Exactly 2 stutters: 20.0ms (> 2*8.0) and 40.0ms (> 33.33ms and > 16.0ms)
        self.assertEqual(metrics["stutter_count"], 2)
        self.assertAlmostEqual(metrics["stutter_pct"], 0.2, places=6)

    def test_three_run_aggregation_mean_sd_cv(self) -> None:
        runs = [
            {"avg_fps": 100.0, "fps_1pct_low": 80.0, "frame_time_source": "presentmon_v2"},
            {"avg_fps": 102.0, "fps_1pct_low": 82.0, "frame_time_source": "presentmon_v2"},
            {"avg_fps": 104.0, "fps_1pct_low": 84.0, "frame_time_source": "presentmon_v2"},
        ]
        agg = ab.aggregate_repeats(runs)
        self.assertEqual(agg["n_runs"], 3)
        self.assertAlmostEqual(agg["avg_fps_mean"], 102.0, places=6)
        self.assertAlmostEqual(agg["avg_fps_std"], 2.0, places=6)
        self.assertAlmostEqual(agg["avg_fps_cv_pct"], 100.0 * 2.0 / 102.0, places=6)
        self.assertAlmostEqual(agg["fps_1pct_low_mean"], 82.0, places=6)
        self.assertAlmostEqual(agg["fps_1pct_low_std"], 2.0, places=6)

    def test_ablation_delta_math_and_coupling(self) -> None:
        ab_cfg = json.loads((REPO_ROOT / "Configs" / "ablation_matrix.json").read_text(encoding="utf-8"))
        lookup = {
            ("ue5", "ue5_baseline"): {
                "status": "COMPLETED",
                "avg_fps_mean": 62.5,
                "fps_1pct_low_mean": 50.0,
                "gpu_time_ms_mean": 14.2,
                "avg_frame_time_ms_mean": 16.0,
                "vram_peak_mb_mean": 6200.0,
            },
            ("ue5", "ue5_no_lumen_gi"): {
                "status": "COMPLETED",
                "avg_fps_mean": 80.0,
                "fps_1pct_low_mean": 66.0,
                "gpu_time_ms_mean": 10.7,
                "avg_frame_time_ms_mean": 12.5,
                "vram_peak_mb_mean": 5400.0,
            },
            ("ue5", "ue5_no_nanite_vsm"): {
                "status": "COMPLETED",
                "avg_fps_mean": 75.0,
                "fps_1pct_low_mean": 61.0,
                "gpu_time_ms_mean": 11.4,
                "avg_frame_time_ms_mean": 13.33,
                "vram_peak_mb_mean": 5100.0,
            },
        }
        lookup["ue5", "ue5_baseline"]["_evidence"] = {"flag": "none", "verified": True, "effective_features": {"nanite": True, "vsm": True}}
        lookup["ue5", "ue5_no_nanite_vsm"]["_evidence"] = {
            "flag": "no_nanite_vsm", "verified": True, "effective_features": {"nanite": False, "vsm": False}, "changed_features": ["nanite", "vsm"]}
        deltas = ab.compute_ablation_deltas(lookup, ab_cfg)
        no_gi = next(d for d in deltas if d["case_id"] == "ue5_no_lumen_gi")
        self.assertEqual(no_gi["status"], "NOT_TESTED")
        self.assertIsNone(no_gi["delta_fps"])

        coupled_case = next(d for d in deltas if d["case_id"] == "ue5_no_nanite_vsm")
        self.assertTrue(coupled_case["coupled"])
        self.assertAlmostEqual(coupled_case["delta_gpu_ms"], -2.8, places=4)
        self.assertAlmostEqual(coupled_case["delta_fps"], 12.5, places=4)
        self.assertAlmostEqual(coupled_case["delta_1pct_low"], 11.0, places=4)
        self.assertAlmostEqual(coupled_case["delta_vram_mb"], -1100.0, places=4)

        missing_case = next(d for d in deltas if d["case_id"] == "ue5_hwrt_on")
        self.assertEqual(missing_case["status"], "NOT_TESTED")
        self.assertIsNone(missing_case["delta_gpu_ms"])


class TestEndToEndTempPipeline(unittest.TestCase):
    def test_end_to_end_analysis_and_charts_in_tempdir(self) -> None:
        real_csv_dir = REPO_ROOT / "Results" / "CSV"
        before_real_files = set(p.name for p in real_csv_dir.glob("*")) if real_csv_dir.exists() else set()

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            raw_dir = tmp_path / "RawData"
            res_dir = tmp_path / "Results"

            fixtures = [
                ("unity_urp", "EXP_A_BASE_1CAR", 3),
                ("unity_urp", "EXP_SCALE_5CAR", 1),
                ("unity_urp", "EXP_B_PERF_1CAR", 3),
                ("unity_hdrp", "EXP_A_BASE_1CAR", 3),
                ("ue5", "ue5_baseline", 1),
                ("ue5", "ue5_no_vol_clouds", 1),
            ]
            entries = [_fixture(raw_dir, eng, tid, r) for eng, tid, reps in fixtures for r in range(1, reps + 1)]
            _write_batch(raw_dir, entries)

            summary = ab.run_analysis(
                repo_root=REPO_ROOT,
                configs_dir=REPO_ROOT / "Configs",
                raw_dir=raw_dir,
                results_dir=res_dir,
                generate_plots=True,
            )

            self.assertEqual(summary["completed_cells"], len(fixtures))
            self.assertGreater(summary["not_tested_cells"], 0)
            self.assertTrue(Path(summary["master_csv"]).is_file())
            self.assertTrue(Path(summary["ablation_csv"]).is_file())
            self.assertTrue(Path(summary["summary_md"]).is_file())

            # Validate charts generated and non-empty valid PNGs
            chart_names = {Path(p).name for p in summary["charts"]}
            self.assertIn("fps_comparison_core.png", chart_names)
            self.assertIn("vram_ram_comparison.png", chart_names)
            self.assertIn("car_scaling_curves.png", chart_names)
            self.assertEqual([n for n in chart_names if n.startswith("quality_tier_comparison")],
                             ["quality_tier_comparison_sunny_noon_1_tcam_1920x1200_0.png"])
            with Path(summary["master_csv"]).open(encoding="utf8") as fp:
                rows = list(csv.DictReader(fp))
            scaling = next(r for r in rows if r["engine"] == "unity_urp" and r["test_id"] == "EXP_SCALE_5CAR")
            self.assertEqual(scaling["avg_fps_std"], "")
            self.assertEqual(scaling["avg_fps_cv_pct"], "")
            self.assertEqual(scaling["batch_id"], BATCH)
            self.assertEqual(scaling["frame_time_source"], "PresentMon")
            self.assertEqual(float(scaling["avg_fps_mean"]), 20.0)
            self.assertEqual(float(scaling["vram_peak_mb_mean"]), 2345.0)
            self.assertEqual(float(scaling["engine_vram_peak_mb_mean"]), 600.0)
            self.assertIn("ablation_waterfall_ue5.png", chart_names)
            for cp in summary["charts"]:
                with Image.open(cp) as img:
                    self.assertGreater(img.width, 400)
                    self.assertGreater(img.height, 300)

            # Verify NOT_TESTED and Nanite semantics footnote appear in summary Markdown
            md_text = Path(summary["summary_md"]).read_text(encoding="utf-8")
            self.assertIn("NOT_TESTED", md_text)
            self.assertIn("Nanite", md_text)
            self.assertIn("PresentMon", md_text)

        # Verify ZERO fake data leaked into real Results/CSV
        after_real_files = set(p.name for p in real_csv_dir.glob("*")) if real_csv_dir.exists() else set()
        self.assertEqual(before_real_files, after_real_files)

    def test_ledger_rejects_stale_mixed_missing_failed_and_unverified_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = Path(tmp)
            raw = res / "RawData"
            def completed(entries):
                _write_batch(raw, entries)
                return ab.run_analysis(REPO_ROOT, results_dir=res, generate_plots=False)["completed_cells"]

            entries = [_fixture(raw, "ue5", "EXP_A_BASE_1CAR", r) for r in range(1, 4)]
            self.assertEqual(completed(entries), 1)
            self.assertEqual(completed(entries[:-1]), 0)
            self.assertEqual(completed(entries + [entries[1]]), 0)
            for field, value in [("run_id", entries[1]["run_id"]), ("source", "engine_internal"),
                                 ("exit_code", 1), ("status", "FAILED"), ("warmup_seconds", 1),
                                 ("pm_sha256", "e" * 64), ("exe_sha256", "e" * 64),
                                 ("pid", 23), ("seed", -2), ("batch_id", "other"),
                                 ("config", dict(entries[0]["config"], cars=5))]:
                with self.subTest(field=field):
                    self.assertEqual(completed([dict(entries[0], **{field: value}), *entries[1:]]), 0)
            first = Path(entries[0]["output_dir"])
            extra = first.parent / "run_4"
            extra.mkdir()
            self.assertEqual(completed(entries), 0)
            extra.rmdir()
            self.assertEqual(completed(entries), 1)
            (first / "presentmon.csv").unlink()
            self.assertEqual(completed(entries), 0)
            self.assertEqual(completed([_fixture(raw, "ue5", "EXP_CPU_SIM_22CAR")]), 0)
            self.assertEqual(completed([_fixture(raw, "ue5", "ue5_no_vol_clouds")]), 0)

    def test_latest_batch_never_falls_back_to_older_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = Path(tmp)
            raw = res / "RawData"
            _write_batch(raw, [_fixture(raw, "unity_urp", "EXP_SCALE_5CAR")])
            newest = raw / BATCH.replace("123456", "123457")
            newest.mkdir()
            with self.assertRaises(FileNotFoundError):
                ab.run_analysis(REPO_ROOT, results_dir=res, generate_plots=False)
            summary = ab.run_analysis(REPO_ROOT, results_dir=res, generate_plots=False, batch_id=BATCH)
            self.assertEqual(summary["completed_cells"], 1)
            with self.assertRaises(ValueError):
                ab.run_analysis(REPO_ROOT, results_dir=res, generate_plots=False, batch_id="../other")

    def test_compose_comparisons_with_partial_and_missing_shots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            shots_dir = tmp_path / "Screenshots"
            out_dir = tmp_path / "Comparisons"
            eng = shots_dir / BATCH / "unity_urp"
            urp_dir = eng / "screenshots"
            urp_dir.mkdir(parents=True, exist_ok=True)

            cfg = dict(id="SCREENSHOT_BATCH", suite="screenshots", capture_shots=1, scenario="showcase",
                       quality="quality", width=1920, height=1200, ablation="none", cpu_sim_load=0,
                       repeats=1, camera="tcam", weather="sunny_noon", cars=22)
            Image.new("RGB", (1920, 1200)).save(urp_dir / "10_high_speed_320_old.png")
            Image.new("RGB", (640, 400)).save(urp_dir / "02_sunny_tcam.png")
            # Create 2 synthetic PNG panels for Unity URP only; leave HDRP & UE5 missing (NOT_TESTED)
            for sid, color in [("01_sunny_cockpit", (40, 120, 210)), ("07_wet_track", (60, 90, 110))]:
                img = Image.new("RGB", (1920, 1200), color)
                img.save(urp_dir / f"{sid}.png", format="PNG")

            _write_batch(tmp_path / "RawData", [dict(batch_id=BATCH, run_id="shot", engine="unity_urp",
                test_id=cfg["id"], suite="screenshots", repeat=1, experiment="Visual",
                seed=MATRIX["rules"]["fixed_seed"], config=cfg, output_dir=str(eng),
                status="COMPLETED", exit_code=0, sha256={p.name: vc.digest(p) for p in urp_dir.glob("*.png")})])
            Image.new("RGB", (1920, 1200)).save(urp_dir / "10_high_speed_320.png")
            manifest = cc.run_compose(
                repo_root=REPO_ROOT,
                configs_dir=REPO_ROOT / "Configs",
                screenshots_dir=shots_dir,
                output_dir=out_dir,
                master_csv=None,
                panel_w=480,
                panel_h=300,
            )
            self.assertEqual(manifest["batch_id"], BATCH)
            self.assertEqual(manifest["comparisons"][0]["engines"]["unity_urp"]["run_id"], "shot")
            self.assertEqual(manifest["shots_total"], 10)
            self.assertEqual(manifest["panels_found"], 2)
            self.assertEqual(manifest["panels_not_tested"], 28)
            self.assertTrue(Path(manifest["contact_sheet"]).is_file())
            self.assertTrue((out_dir / "01_sunny_cockpit_comparison.png").is_file())
            self.assertTrue((out_dir / "10_high_speed_320_comparison.png").is_file())
            with Image.open(out_dir / "01_sunny_cockpit_comparison.png") as comp_im:
                self.assertGreater(comp_im.width, 1400)
                self.assertGreater(comp_im.height, 350)


class TestLiveTelemetrySidecarSmoke(unittest.TestCase):
    def test_live_2s_nvidia_smi_and_psutil_capture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_csv = Path(tmp) / "system_telemetry.csv"
            out_json = Path(tmp) / "telemetry_summary.json"
            summary = ts.run_telemetry_capture(
                output_csv=out_csv,
                duration_s=2.0,
                delay_s=0.0,
                interval_s=0.5,
                pid=os.getpid(),
                summary_json=out_json,
            )
            self.assertTrue(out_csv.is_file())
            self.assertTrue(out_json.is_file())
            self.assertGreaterEqual(summary["samples"], 3)

            with out_csv.open("r", encoding="utf-8") as fp:
                rows = list(csv.DictReader(fp))
            self.assertGreaterEqual(len(rows), 3)
            # System CPU & RAM + self process RSS must always be present
            for r in rows:
                self.assertTrue(float(r["sys_ram_total_mb"]) > 1000.0)
                self.assertTrue(float(r["proc_ram_rss_mb"]) > 1.0)
                self.assertEqual(r["proc_alive"], "1")
            # On RTX 4070 host with nvidia-smi installed, VRAM & GPU temp should be captured
            if summary["vram_used_peak_mb"] is not None:
                self.assertGreater(summary["vram_used_peak_mb"], 0.0)
                self.assertIsNotNone(summary["gpu_temp_peak_c"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
