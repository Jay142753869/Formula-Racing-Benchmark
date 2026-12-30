"""Corrupt raw evidence before sealing, in temporary folders only."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, Mock

from test_analysis_pipeline import _fixture, vc, ab, Image
import run_batch as runner


class CaptureGuards(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.meta = _fixture(Path(tmp.name), 'unity_urp', 'EXP_SCALE_5CAR')
        self.folder = Path(self.meta['output_dir'])

    def test_broken_raw_inputs(self):
        for name, change, reason in [
            ('presentmon.csv', lambda s: s.replace('22,0x12', '33,0x12', 1), 'PID'),
            ('presentmon.csv', lambda s: s.replace('0x12', '0x13', 1), 'swap chain'),
            ('presentmon.csv', lambda s: s.replace('22,0x12,31500,50\n', ''), 'interval'),
            ('presentmon.csv', lambda s: s[:s.index('22,0x12,86000')], 'boundaries'),
            ('presentmon.csv', lambda s: s.replace('31500,50', '31500,NaN'), 'non-finite'),
            ('system_telemetry.csv', lambda s: s.replace('22,32000', '27,32000'), 'PID'),
            ('system_telemetry.csv', lambda s: s.replace('22,32000,1,1234,2345,8192\n', ''), 'gap'),
            ('engine_frames.csv', lambda s: s.replace('0,0.1000,', '0,1.2000,', 1), 'Replay mismatch'),
            ('run_summary.json', lambda s: s.replace('"actual_width": 1920', '"actual_width": 1280'), 'viewport'),
        ]:
            with self.subTest(file=name, expected=reason):
                path = self.folder / name
                original = path.read_text()
                path.write_text(change(original))
                try:
                    with self.assertRaisesRegex(ValueError, reason):
                        vc.inspect_capture(self.folder, self.meta, seal=True)
                finally:
                    path.write_text(original)

    def test_recorder_failure_and_mutation(self):
        for key in ['pm_exit_code', 'sidecar_exit_code', 'exit_code']:
            with self.assertRaisesRegex(ValueError, key):
                vc.validate_capture(self.folder, {**self.meta, key: 1})
        for key in ['presentmon_window.csv', 'system_telemetry.csv']:
            path = self.folder / key
            original = path.read_bytes()
            path.write_bytes(original + b'\n')
            with self.assertRaisesRegex(ValueError, 'changed file'):
                vc.validate_capture(self.folder, self.meta)
            path.write_bytes(original)

    def test_review_binds_sealed_summary_and_frame(self):
        with TemporaryDirectory() as tmp:
            meta = _fixture(Path(tmp), 'ue5', 'ue5_no_vol_clouds')
            folder = Path(meta['output_dir'])
            summary = folder / 'run_summary.json'
            data = json.loads(summary.read_text())
            evidence = data.pop('ablation_evidence')
            summary.write_text(json.dumps(data))
            meta['sha256'][summary.name] = vc.digest(summary)
            frame = folder / 'feature_capture.png'
            Image.new('RGB', (8, 8)).save(frame)
            review = dict(reviewer='fixture', run_id=meta['run_id'], summary_sha256=vc.digest(summary),
                          capture_sha256=vc.digest(frame), ablation_evidence=evidence)
            (folder / 'ablation_review.json').write_text(json.dumps(review))
            self.assertEqual(ab.analyze_single_run_dir(folder, meta, 33.33, 2)['_evidence'], evidence)
            frame.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'Unbound'):
                ab.analyze_single_run_dir(folder, meta, 33.33, 2)

    def test_launch_contract(self):
        with TemporaryDirectory(prefix="space in path ") as tmp:
            root = Path(tmp)
            game, monitor, side = Mock(pid=107), Mock(), Mock()
            for proc in (game, monitor, side):
                proc.poll.return_value = proc.returncode = 0
            flags = b"--qpc_time --output_file --session_name --process_id --terminate_on_proc_exit --v1_metrics --no_console_stats --stop_existing_session"
            meta = dict(self.meta, cli=["--output-dir", tmp], exe_path=__file__)
            with patch.object(runner.subprocess, 'run', return_value=Mock(stdout=flags)), \
                    patch.object(runner.subprocess, 'Popen', side_effect=[game, monitor, side]), \
                    patch.object(runner, 'counter', side_effect=[1000, 1, 90001]), \
                    patch.object(runner, 'inspect_capture', return_value=[1]):
                runner.run(meta, dict(presentmon=__file__), root)
            cmd = meta['pm_command']
            self.assertNotIn('--stop_existing_session', cmd)
            self.assertIn('--v1_metrics', cmd)
            self.assertIn('--qpc_time', cmd)
            self.assertEqual(cmd[cmd.index('--process_id') + 1], '107')
            self.assertIn('107', meta['sidecar_command'])
            self.assertIn(tmp, meta['engine_command'])
            self.assertEqual([meta[k] for k in ('pm_exit_code', 'sidecar_exit_code', 'exit_code')], [0]*3)

    def test_rotation(self):
        jobs = [dict(suite='core', engine=engine, repeat=r, test_id='A')
                for engine in 'UHE' for r in (1, 2, 3)]
        self.assertEqual(''.join(j['engine'] for j in runner.serial_order(jobs)), 'UHEHEUEUH')

    def test_stop_after_first_failure_and_never_reuse(self):
        with TemporaryDirectory() as tmp:
            batch = Path(tmp)
            jobs = [dict(suite='core', engine='ue5', repeat=i, test_id='A', supported=True,
                         output_dir=str(batch / str(i)), exe_path='unused') for i in (1, 2)]
            runner.write(batch / 'plan.json', dict(batch_id=batch.name, jobs=jobs, cooldown=0))
            with patch.object(runner, 'provenance', return_value={'configs': {}}), \
                    patch.object(runner, 'run', side_effect=ValueError('bad capture')) as launch:
                self.assertEqual(runner.execute(batch), 1)
                ledger = json.loads((batch / 'ledger.json').read_text())
                self.assertEqual(ledger['runs'][0]['status'], 'FAILED')
                self.assertFalse((batch / '2').exists())
                with self.assertRaises(FileExistsError):
                    runner.execute(batch)
                launch.assert_called_once()

    def test_missing_build_never_launches(self):
        with TemporaryDirectory() as tmp:
            batch = Path(tmp)
            job = dict(suite='core', engine='ue5', repeat=1, test_id='A', supported=True,
                       output_dir=str(batch / '1'), exe_path=None)
            runner.write(batch / 'plan.json', dict(batch_id=batch.name, jobs=[job], cooldown=0))
            with patch.object(runner, 'provenance', return_value={'configs': {}}), patch.object(runner, 'run') as launch:
                self.assertEqual(runner.execute(batch), 1)
                ledger = json.loads((batch / 'ledger.json').read_text())
                self.assertEqual(ledger['runs'][0]['status'], 'NOT_TESTED')
                launch.assert_not_called()
