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
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.writer(fp)
        writer.writerow([
            "frame_idx", "sim_time_s", "track_dist_m", "speed_kmh",
            "frame_time_ms", "cpu_time_ms", "gpu_time_ms", "render_thread_ms",
            "draw_calls", "triangles", "ram_mb", "vram_mb",
        ])
        sim_t = 0.0
        for i, ft in enumerate(frame_times_ms):
            sim_t += ft / 1000.0
            writer.writerow([
                i, f"{sim_t:.4f}", f"{(sim_t * 60.0) % 2250.0:.2f}", "245.0",
                f"{ft:.4f}", f"{ft * 0.42:.4f}", f"{gpu_ms:.4f}", f"{ft * 0.35:.4f}",
                draw_calls, triangles, f"{ram_mb:.1f}", f"{vram_mb:.1f}",
            ])


def _write_telemetry_csv(path: Path, vram_mb: float, ram_mb: float, temp_c: float = 72.5) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.writer(fp)
        writer.writerow(ts.TELEMETRY_COLUMNS)
        for sec in range(5):
            writer.writerow([
                f"2026-12-30T07:00:0{sec}.000000Z", f"{sec:.3f}",
                "96.0", "64.0", f"{vram_mb + sec * 10.0:.1f}", "8188.0", "3200.0",
                f"{temp_c + sec * 0.2:.2f}", "115.40",
                "42.00", "9800.00", "16160.00",
                "18.50", f"{ram_mb + sec * 5.0:.2f}", f"{ram_mb:.2f}", "1",
            ])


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
        deltas = ab.compute_ablation_deltas(lookup, ab_cfg)
        no_gi = next(d for d in deltas if d["case_id"] == "ue5_no_lumen_gi")
        self.assertEqual(no_gi["status"], "COMPLETED")
        self.assertFalse(no_gi["coupled"])
        self.assertAlmostEqual(no_gi["delta_gpu_ms"], -3.5, places=4)
        self.assertAlmostEqual(no_gi["delta_fps"], 17.5, places=4)
        self.assertAlmostEqual(no_gi["delta_1pct_low"], 16.0, places=4)
        self.assertAlmostEqual(no_gi["delta_vram_mb"], -800.0, places=4)

        coupled_case = next(d for d in deltas if d["case_id"] == "ue5_no_nanite_vsm")
        self.assertTrue(coupled_case["coupled"])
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

            # Populate synthetic unit-test fixtures across 3 engines for scaling + tiers + ablation
            fixtures = [
                ("unity_urp", "EXP_A_BASE_1CAR", 3, 7.2, 5.8, 3100.0, 2900.0),
                ("unity_urp", "EXP_SCALE_5CAR", 1, 7.9, 6.4, 3300.0, 3050.0),
                ("unity_urp", "EXP_SCALE_10CAR", 1, 8.6, 7.0, 3550.0, 3200.0),
                ("unity_urp", "EXP_A_BASE_22CAR", 3, 10.2, 8.4, 3950.0, 3600.0),
                ("unity_urp", "EXP_B_PERF_1CAR", 1, 5.8, 4.5, 2700.0, 2600.0),
                ("unity_urp", "EXP_B_QUAL_22CAR_WET", 1, 13.5, 11.4, 4600.0, 4100.0),
                ("unity_hdrp", "EXP_A_BASE_1CAR", 3, 9.8, 8.2, 4600.0, 4100.0),
                ("unity_hdrp", "EXP_A_BASE_22CAR", 3, 13.4, 11.5, 5600.0, 4900.0),
                ("ue5", "EXP_A_BASE_1CAR", 3, 10.8, 9.1, 5100.0, 4800.0),
                ("ue5", "EXP_A_BASE_22CAR", 3, 15.2, 13.0, 6150.0, 5600.0),
                ("ue5", "EXP_D_ULTRA_WET", 1, 21.5, 19.2, 7450.0, 6500.0),
                # Ablation fixtures for UE5
                ("ue5", "ue5_baseline", 1, 16.0, 14.0, 6100.0, 5400.0),
                ("ue5", "ue5_no_lumen_gi", 1, 12.6, 10.8, 5350.0, 5100.0),
                ("ue5", "ue5_no_nanite_vsm", 1, 13.4, 11.5, 5150.0, 5050.0),
            ]

            rng = np.random.default_rng(20260101)
            for eng, tid, reps, base_ft, gpu_ms, vram_mb, ram_mb in fixtures:
                for r in range(1, reps + 1):
                    rdir = raw_dir / eng / tid / f"run_{r}"
                    ft_samples = (base_ft + rng.normal(0.0, 0.35, size=180)).clip(min=2.0).tolist()
                    if eng == "unity_urp":
                        _write_presentmon_v1(rdir / "presentmon.csv", ft_samples)
                    else:
                        _write_presentmon_v2(rdir / "presentmon.csv", ft_samples)
                    _write_engine_frames(
                        rdir / "engine_frames.csv",
                        ft_samples,
                        gpu_ms=gpu_ms + (r - 1) * 0.1,
                        draw_calls=1250,
                        triangles=1850000,
                        ram_mb=ram_mb,
                        vram_mb=vram_mb,
                    )
                    _write_telemetry_csv(rdir / "system_telemetry.csv", vram_mb=vram_mb, ram_mb=ram_mb)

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
            self.assertIn("quality_tier_comparison.png", chart_names)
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

    def test_compose_comparisons_with_partial_and_missing_shots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            shots_dir = tmp_path / "Screenshots"
            out_dir = tmp_path / "Comparisons"
            urp_dir = shots_dir / "unity_urp"
            urp_dir.mkdir(parents=True, exist_ok=True)

            # Create 2 synthetic PNG panels for Unity URP only; leave HDRP & UE5 missing (NOT_TESTED)
            for sid, color in [("01_sunny_cockpit", (40, 120, 210)), ("07_wet_track", (60, 90, 110))]:
                img = Image.new("RGB", (640, 400), color)
                img.save(urp_dir / f"{sid}.png", format="PNG")

            manifest = cc.run_compose(
                repo_root=REPO_ROOT,
                configs_dir=REPO_ROOT / "Configs",
                screenshots_dir=shots_dir,
                output_dir=out_dir,
                master_csv=None,
                panel_w=480,
                panel_h=300,
            )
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
