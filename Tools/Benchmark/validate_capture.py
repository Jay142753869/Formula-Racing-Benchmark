"""Fail-closed validation of one Windows QPC capture. No engine metric fallback."""
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if not __package__:
    sys.path.insert(0, str(ROOT / 'Tools'))
if __package__ and '.' in __package__:
    from ..Analysis.replay_reference import ReplayReference
else:
    from Analysis.replay_reference import ReplayReference

FRAMES = json.loads((ROOT / 'Configs/benchmark_matrix.json').read_text('utf-8-sig'))['telemetry_csv_columns']
ENGINES = {'unity_urp': 'Unity-URP', 'unity_hdrp': 'Unity-HDRP', 'ue5': 'UnrealEngine5'}
RAW = ('presentmon.csv', 'system_telemetry.csv', 'engine_frames.csv', 'run_summary.json')
WINDOWS = ('presentmon_window.csv', 'system_telemetry_window.csv')


def digest(path):
    with path.open('rb') as stream:
        h = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def rows(path):
    with path.open('r', encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, strict=True)
        require(reader.fieldnames and len(set(reader.fieldnames)) == len(reader.fieldnames), f'bad header: {path.name}')
        for row in reader:
            require(None not in row and None not in row.values(), f'incomplete row: {path.name}')
            yield row


def save(path, records):
    with path.open('x', newline='', encoding='utf-8') as out:
        writer = csv.DictWriter(out, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def finite(value):
    x = float(value)
    require(math.isfinite(x), 'non-finite metric')
    return x


def check_window(times, duration, tolerance, name):
    require(times and times[0] <= tolerance and times[-1] >= duration - tolerance,
            f'{name} capture does not cover both boundaries')
    require(all(0 < b - a <= tolerance for a, b in zip(times, times[1:])),
            f'{name} clock regression or coverage gap')


def inspect_capture(folder, meta, *, seal=False):
    for key in ('exit_code', 'pm_exit_code', 'sidecar_exit_code'):
        require(meta[key] == 0, f'{key} failure')
    require(meta['source'] == 'PresentMon' and meta['pid'] > 0, 'unexpected source or PID')
    if not seal:
        require(meta['status'] == 'COMPLETED', 'not a completed capture')
        for name in RAW + WINDOWS:
            require(meta['sha256'][name] == digest(folder / name), f'changed file: {name}')
    summary = json.loads((folder / 'run_summary.json').read_text('utf-8-sig'))
    require(summary['engine'] == ENGINES[meta['engine']] and summary['render_pid'] == meta['pid'],
            'render process mismatch')
    require(summary['presentation'] == 'FullScreenWindow', 'unexpected presentation mode')
    require(not summary.get('is_development_build', False), 'development build')
    cfg = summary.get('config') or summary['cli_args']
    for key in ('scenario', 'quality', 'weather', 'cars', 'camera', 'ablation', 'cpu_sim_load', 'width', 'height'):
        require(cfg[key] == meta['config'][key], f'wrong {key}')
    for key in ('width', 'height'):
        require(cfg['actual_' + key] == meta['config'][key], f'wrong viewport {key}')
    for key, label in [('seed', 'seed'), ('duration_s', 'duration_seconds'), ('warmup_s', 'warmup_seconds')]:
        require(cfg[key] == meta[label], f'wrong {key}')

    if meta['engine'] == 'ue5':
        state = summary['renderer_state']
        require(state['screen_percentage'] == 100 and state['dynamic_resolution'] == 0, 'UE render scale')
        require(state['vsync'] is False and state['fps_cap'] == 0, 'UE frame pacing')
        hwrt = cfg['quality'] == 'ultra' or cfg['ablation'] == 'hwrt_on'
        require(state['lumen_hwrt_enabled'] is hwrt, 'UE HWRT startup mismatch')
    else:
        require(cfg['vsync'] == 0 and cfg['fps_cap'] == -1, 'Unity frame pacing')

    hz = meta['qpc_hz']
    start, end = summary['start_qpc'], summary['end_qpc']
    require(hz > 0 and meta['launch_qpc'] <= summary['ready_qpc'] <= start < end <= meta['exit_qpc'],
            'QPC identity or ordering error')
    require((start - summary['ready_qpc']) / hz >= meta['warmup_seconds'] - .25, 'short warmup')
    duration = (end - start) / hz
    require(abs(duration - meta['duration_seconds']) <= .25, 'capture duration mismatch')

    replay = ReplayReference(cfg['scenario'])
    sim = []
    for i, row in enumerate(rows(folder / RAW[2])):
        require(list(row) == FRAMES and int(row['frame_idx']) == i, 'bad engine schema or frame order')
        require(finite(row['frame_time_ms']) > 0, 'invalid engine frame')
        replay.verify(row['sim_time_s'], row['track_dist_m'], row['speed_kmh'])
        sim.append(finite(row['sim_time_s']))
    check_window(sim, duration, .25, 'engine')
    require(sim[0] >= 0 and sim[-1] <= duration + .01, 'engine sample outside window')

    # v1_metrics: QPCTime marks Present(), MsBetweenPresents describes the preceding interval.
    # Only accept whole intervals, including no warm-up or post-capture partial frames.
    selected, times, chain, previous = [], [], None, None
    for row in rows(folder / RAW[0]):
        require(int(row['ProcessID']) == meta['pid'], 'wrong PresentMon PID')
        qpc = int(row['QPCTime'])
        if not start <= qpc <= end:
            continue
        swap = row['SwapChainAddress'].strip()
        require(swap and chain in (None, swap), 'ambiguous swap chain')
        chain = swap
        if previous is not None:
            ms = finite(row['MsBetweenPresents'])
            require(ms > 0 and qpc > previous and abs((qpc - previous) * 1000 / hz - ms) < .05,
                    'missing, reordered or inconsistent PresentMon interval')
            selected.append(row)
            times.append((qpc - start) / hz)
        previous = qpc
    check_window(times, duration, .25, 'PresentMon')
    require(sum(finite(r['MsBetweenPresents']) for r in selected) / 1000 >= duration - .25,
            'short PresentMon window')

    telemetry, ticks = [], []
    for row in rows(folder / RAW[1]):
        require(int(row['pid']) == meta['pid'], 'wrong telemetry PID')
        tick = int(row['qpc'])
        if start <= tick <= end:
            require(row['proc_alive'] == '1' and finite(row['proc_ram_rss_mb']) > 0, 'process missing')
            require(0 <= finite(row['vram_used_mb']) <= finite(row['vram_total_mb']), 'invalid GPU memory')
            ticks.append((tick - start) / hz)
            telemetry.append(row)
    check_window(ticks, duration, 1.6, 'sidecar')
    if seal:
        meta['swap_chain'] = chain
        for name, data in zip(WINDOWS, (selected, telemetry)):
            save(folder / name, data)
        meta['sha256'] = {name: digest(folder / name) for name in RAW + WINDOWS}
    else:
        require(meta['swap_chain'] == chain, 'swap chain mismatch')
        for name, data in zip(WINDOWS, (selected, telemetry)):
            require(list(rows(folder / name)) == data, 'window mismatch')
    return [float(row['MsBetweenPresents']) for row in selected]


def validate_capture(run_dir: Path, meta: dict):
    try:
        return inspect_capture(Path(run_dir), meta)
    except (OSError, KeyError, TypeError, AttributeError, OverflowError, csv.Error) as exc:
        raise ValueError(f'invalid capture: {exc}') from exc
