"""SYNTHETIC ONLY. Unit tests never write to project Results or launch collectors."""
import csv
import json
import math
from pathlib import Path
import tempfile
import unittest
from verify_runs import metrics, present, scan, summarize

SAMPLE = [dict(ProcessID="42", SwapChainAddress="A", TimeInSeconds=str(i/100),
               MsBetweenPresents="10") for i in range(100)]


class Check(unittest.TestCase):
    def test_effective_time(self):
        self.assertAlmostEqual(metrics([5, 15])["avg_fps"], 100)
        self.assertEqual(metrics([8, 8, 17, 34])["stutter_count"], 1)

    def test_tail(self):
        r = metrics([10]*99+[50])
        self.assertAlmostEqual(r["p99_frame_time_ms"], 10.4)
        # (100 - 1) * 0.999 = 98.901, so the last interval gets weight 0.901.
        self.assertAlmostEqual(r["p999_frame_time_ms"], 46.04)
        self.assertEqual(r["slowest_1pct_fps"], 20)
        self.assertNotEqual(r["slowest_1pct_fps"], r["fps_1pct_low"])

    def test_bad(self):
        for ft in ([], [0], [math.inf], [math.nan], [1, -1]):
            with self.assertRaises(ValueError):
                metrics(ft)

    def test_sd(self):
        self.assertIsNone(summarize([1])["sample_sd"])
        self.assertEqual(summarize([4,5,6])["sample_sd"], 1)

    def test_pid(self):
        for pid in (None, 141):
            with self.assertRaises(ValueError):
                present(SAMPLE, pid, 1)

    def test_mixed(self):
        for mod in (dict(ProcessID="21"), dict(SwapChainAddress="B"), dict(TimeInSeconds="0.99")):
            with self.assertRaises(ValueError):
                present([dict(SAMPLE[0], **mod)]+SAMPLE[1:], 42, 1)

    def test_duration(self):
        self.assertEqual(present(SAMPLE, 42, 1)["avg_fps"], 100)
        with self.assertRaises(ValueError):
            present(SAMPLE, 42, 60)

    def test_explicit_ms_clock(self):
        data = [dict(ProcessID="42", SwapChainAddress="A", CPUStartQPCTime=str(i*10), FrameTime="10")
                for i in range(100)]
        self.assertEqual(present(data, 42, 1)["series_sha256"], present(SAMPLE, 42, 1)["series_sha256"])

    def test_isolated_pipeline(self):
        with tempfile.TemporaryDirectory(prefix="audit_fixture_") as name:
            tmp = Path(name)
            cfg = dict(camera="tcam", cars=1, weather="sunny", quality="balanced", cpu_sim_load=0, ablation="none")
            contract = dict(rules=dict(capture_seconds=1, warmup_seconds=1, fixed_seed=7),
                            core_matrix=[dict(cfg, id="fixture", resolution=[800,600], repeats=2)],
                            telemetry_csv_columns=["frame_idx", "sim_time_s", "frame_time_ms"])
            (tmp/"benchmark_matrix.json").write_text(json.dumps(contract))
            (tmp/"ablation_matrix.json").write_text(json.dumps({k: {"cases": []} for k in ("ue5","unity_urp","unity_hdrp")}))
            self.assertEqual(scan(tmp,tmp)["state"], "NOT_TESTED")
            cfg.update(width=800, height=600, duration_s=1, warmup_s=1, seed=7)
            for i in (1,2):
                p = tmp/"RawData"/"unity_urp"/"fixture"/f"run_{i}"
                p.mkdir(parents=True)
                def write(filename, data):
                    with (p/filename).open("w", newline="") as f:
                        w = csv.DictWriter(f, list(data[0]))
                        w.writeheader()
                        w.writerows(data)
                meta = dict(status="COMPLETED", exit_code=0, engine="unity_urp", test_id="fixture",
                            repeat=i, renderer_pid=42, config=cfg, elapsed_wall_s=2)
                (p/"run_meta.json").write_text(json.dumps(meta))
                (p/"run_summary.json").write_text(json.dumps(dict(engine="Unity-URP", cli_args=cfg,
                    hardware=dict(gpu_name="test",gpu_api="test"),metrics=dict(avg_fps=100))))
                write("engine_frames.csv",[dict(frame_idx=j,sim_time_s=j/100,frame_time_ms=10) for j in range(100)])
                write("system_telemetry.csv",[dict(elapsed_s=0, proc_alive=1, vram_used_mb=1,
                                                  proc_ram_rss_mb=1,gpu_temp_c=1,gpu_power_w=1)])
                write("presentmon.csv",SAMPLE)
            report = scan(tmp,tmp)
            self.assertTrue(any("identical intervals" in s for s in report["issues"]))
            self.assertTrue(any("master row" in s for s in report["issues"]))
            (p/"run_meta.json").write_text(json.dumps(dict(meta, status="FAILED")))
            self.assertEqual(scan(tmp,tmp)["screened_cells"],0)
            (p/"run_meta.json").write_text(json.dumps(meta))
            (p/"presentmon.csv").unlink()
            self.assertEqual(scan(tmp,tmp)["screened_cells"],0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
