"""One serial batch, called by Run-Benchmarks.ps1 while it holds the Windows mutex."""
import ctypes
import datetime
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack

if __package__:
    from .validate_capture import ROOT, digest, inspect_capture, require
else:
    from validate_capture import ROOT, digest, inspect_capture, require


def counter(frequency=False):
    value = ctypes.c_longlong()
    dll = ctypes.windll.kernel32
    fn = dll.QueryPerformanceFrequency if frequency else dll.QueryPerformanceCounter
    if not fn(ctypes.byref(value)):
        raise OSError('QPC unavailable')
    return value.value


def write(path, data):
    with path.open('x', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def serial_order(jobs):
    """Cold starts first. Rotate engine order between rounds of the same case."""
    engines = list(dict.fromkeys(job['engine'] for job in jobs))
    tests = list(dict.fromkeys(job['test_id'] for job in jobs))

    def priority(job):
        i = engines.index(job['engine'])
        return (job['suite'] == 'screenshots', tests.index(job['test_id']), job['repeat'],
                (i - job['repeat'] + 1) % len(engines))
    return sorted(jobs, key=priority)


def pm_options(exe, folder):
    result = subprocess.run([exe, '--help'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
    (folder / 'presentmon_help.txt').write_bytes(result.stdout)
    flags = set(re.findall(r'--[a-z0-9_]+', result.stdout.decode(errors='replace')))
    required = {'--process_id', '--session_name', '--qpc_time', '--terminate_on_proc_exit', '--output_file'}
    require(not required - flags, f'unsupported PresentMon options: {sorted(required - flags)}')
    quiet = next((opt for opt in ('--no_console_stats', '--no_top') if opt in flags), None)
    return [opt for opt in ('--v1_metrics', quiet) if opt in flags]


def verify_shots(folder, meta):
    from PIL import Image
    plan = json.loads((ROOT / 'Configs/benchmark_matrix.json').read_text('utf-8-sig'))
    hashes = {}
    for shot in plan['screenshot_capture_plan']:
        paths = list(folder.rglob(shot['id'] + '.png'))
        require(len(paths) == 1, 'missing or duplicate shot ' + shot['id'])
        with Image.open(paths[0]) as image:
            require(image.format == 'PNG' and image.size == (meta['config']['width'], meta['config']['height']),
                    'invalid screenshot format or resolution')
            image.verify()
        hashes[paths[0].name] = digest(paths[0])
    meta['sha256'] = hashes


def run(meta, plan, folder):
    capture = meta['suite'] in ('core', 'ablation')
    pm = plan['presentmon']
    if capture:
        require(pm and Path(pm).is_file(), 'PresentMon unavailable')
        flags = pm_options(pm, folder)
        meta.update(pm_sha256=digest(Path(pm)), source='PresentMon')
    meta.update(exe_sha256=digest(Path(meta['exe_path'])), qpc_hz=counter(True))
    with ExitStack() as stack:
        def start(key, command):
            log = stack.enter_context((folder / (key + '.log')).open('xb'))
            meta[key + '_command'] = command
            proc = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)

            def cleanup():
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=10)
                meta[key + '_exit_code' if key != 'engine' else 'exit_code'] = proc.returncode
            stack.callback(cleanup)
            return proc

        meta['launch_qpc'] = counter()
        log_options = (['-abslog=' + str(folder / 'unreal.log')] if meta['engine'] == 'ue5'
                       else ['-logFile', str(folder / 'unity.log')])
        game = start('engine', [meta['exe_path'], *meta['cli'], *log_options])
        meta['pid'] = game.pid
        if capture:
            monitor = start('pm', [pm, '--process_id', str(game.pid), '--output_file', str(folder / 'presentmon.csv'),
                                   '--qpc_time', '--session_name', 'Formula_' + meta['run_id'],
                                   '--terminate_on_proc_exit', *flags])
            side = start('sidecar', [sys.executable, str(Path(__file__).with_name('telemetry_sidecar.py')),
                                     '--pid', str(game.pid), '--duration', '0', '--stop-on-exit',
                                     '--output', str(folder / 'system_telemetry.csv')])
        deadline = time.monotonic() + meta['warmup_seconds'] + meta['duration_seconds'] + 180
        while game.poll() is None:
            require(time.monotonic() < deadline, 'engine timeout')
            if capture and (monitor.poll() is not None or side.poll() is not None):
                require(game.poll() is not None, 'recorder stopped before game')
            time.sleep(.2)
        meta['exit_qpc'] = counter()
        require(game.returncode == 0, f'game exit {game.returncode}')
        if capture:
            monitor.wait(timeout=15)
            side.wait(timeout=15)
    meta['process_wall_s'] = (meta['exit_qpc'] - meta['launch_qpc']) / meta['qpc_hz']
    if capture:
        meta['validated_frames'] = len(inspect_capture(folder, meta, seal=True))
    elif meta['suite'] == 'screenshots':
        verify_shots(folder, meta)
    else:
        require((folder / 'run_summary.json').is_file(), 'cold run missing summary')


def provenance():
    def git(*args):
        return subprocess.check_output(['git', '--no-optional-locks', *args], cwd=ROOT)
    paths = git('ls-files', '-m', '-o', '--exclude-standard', '-z', '--', '.', ':(exclude)Audit',
                ':(exclude)Results').decode().split('\0')
    staged = git('diff', '--cached', '--name-only', '-z', '--', '.', ':(exclude)Audit',
                 ':(exclude)Results').decode().split('\0')
    return dict(commit=git('rev-parse', 'HEAD').decode().strip(),
                dirty_files={p: digest(ROOT / p) if (ROOT / p).is_file() else None for p in sorted(set(paths + staged)) if p},
                staged=[p for p in staged if p],
                circuit_sha256=digest(ROOT / 'SharedAssets/Tracks/circuit_data.json'),
                configs={p.name: digest(p) for p in (ROOT / 'Configs').glob('*.json')})


def execute(batch_dir):
    plan = json.loads((batch_dir / 'plan.json').read_text('utf-8-sig'))
    require(plan['batch_id'] == batch_dir.name, 'wrong batch')
    entries = []
    failed = False
    source = provenance()
    write(batch_dir / 'source.json', source)
    config_dir = batch_dir / 'Configs'
    config_dir.mkdir()
    for name, checksum in source['configs'].items():
        copy = config_dir / name
        copy.write_bytes((ROOT / 'Configs' / name).read_bytes())
        require(digest(copy) == checksum, 'config changed while copying')
    for job in serial_order(plan['jobs']):
        folder = Path(job['output_dir'])
        meta = dict(job, run_id=uuid.uuid4().hex, batch_id=batch_dir.name, started_utc=utc(),
                    status='NOT_TESTED', exit_code=None, schema_version='2.0.0')
        entries.append(meta)
        if not job['exe_path'] or not job['supported']:
            meta['reason'] = 'UNSUPPORTED' if not job['supported'] else 'EXECUTABLE_MISSING'
            failed |= job['supported']
            continue
        folder.mkdir(parents=True, exist_ok=False)
        try:
            run(meta, plan, folder)
            meta.update(status='COMPLETED', reason='OK')
        except Exception as exc:
            failed = True
            meta.update(status='FAILED', reason=str(exc))
        finally:
            write(folder / 'run_meta.json', meta)
        print(job['engine'], job['test_id'], job['repeat'], meta['status'], meta['reason'], flush=True)
        if meta['status'] == 'FAILED':
            # Stop on the first bad capture instead of wasting all subsequent rounds.
            break
        time.sleep(plan['cooldown'])
    write(batch_dir / 'ledger.json', dict(batch_id=batch_dir.name, runs=entries, planned=len(plan['jobs']),
                                         finished_utc=utc(), provenance=source))
    return int(failed or not entries)


if __name__ == '__main__':
    sys.exit(execute(Path(sys.argv[1])))
