"""Check measured hero telemetry against the shared rolling formation.

This reads circuit data and the benchmark matrix, never emits synthetic frames.
It cannot verify asset import, camera alignment, or the transforms of other cars.
"""

import argparse
from bisect import bisect_right
import csv
from functools import lru_cache
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def _inputs():
    track = json.loads((ROOT / "SharedAssets/Tracks/circuit_data.json").read_text("utf-8-sig"))
    matrix = json.loads((ROOT / "Configs/benchmark_matrix.json").read_text("utf-8-sig"))
    return track, matrix["scenarios"]


class ReplayReference:
    """Reconstruct the speed envelope from the exported 2 m knots in squared-speed space."""

    def __init__(self, scenario):
        track, scenarios = _inputs()
        if scenario not in scenarios:
            raise ValueError(f"Unknown scenario {scenario!r}")
        self.static = scenario == "showcase"
        self.start = scenarios[scenario]["start_dist_m"]
        self.length = track["total_length_m"]
        samples = track["samples"]
        n = len(samples)
        if (not n or n * 2 != self.length or self.start % 2 or
                any(s["dist_m"] != 2 * i for i, s in enumerate(samples))):
            raise ValueError("Replay requires a uniform 2 m circuit and on-knot start")
        offset = int(self.start / 2)
        values = [s["target_speed_kmh"] for s in samples[offset:] + samples[:offset]]
        if any(not math.isfinite(v) or v < 3.6 or round(v, 2) != v for v in values):
            raise ValueError("Invalid circuit speed knot")
        squared = [(v / 3.6) ** 2 for v in values]
        # Rotate to the global minimum to propagate both bounds across the lap seam.
        first = squared.index(min(squared))
        for direction, limit in ((1, 14), (-1, 32)):
            for k in range(1, n):
                i = (first + direction * k) % n
                squared[i] = min(squared[i], squared[(i - direction) % n] + 4 * limit)
        self.speed = [math.sqrt(v) for v in squared + squared[:1]]
        self.times = [0.0]
        for a, b in zip(self.speed, self.speed[1:]):
            self.times.append(self.times[-1] + 4 / (a + b))

    def sample(self, seconds):
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Invalid replay clock")
        if self.static:
            return self.start, 0.0
        local = seconds % self.times[-1]
        i = min(bisect_right(self.times, local) - 1, len(self.speed) - 2)
        dt = local - self.times[i]
        f = dt / (self.times[i + 1] - self.times[i])
        v = (1 - f) * self.speed[i] + f * self.speed[i + 1]
        distance = self.start + 2 * i + dt * (v + self.speed[i]) / 2
        return distance % self.length, v * 3.6

    def verify(self, seconds, distance, speed):
        """Raise ValueError on non-finite or out-of-tolerance telemetry.

        CSV precision is 0.0001 s, 0.01 m and 0.01 km/h at worst. The 0.02 m and
        0.02 km/h bounds allow for timestamp rounding and float32 pose conversion.
        """
        seconds, distance, speed = map(float, (seconds, distance, speed))
        expected_m, expected_kmh = self.sample(seconds)
        if not 0 <= distance <= self.length or not math.isfinite(speed) or speed < 0:
            raise ValueError("Invalid measured pose")
        error = abs(distance - expected_m)
        if min(error, self.length - error) > 0.02 or abs(speed - expected_kmh) > 0.02:
            raise ValueError(f"Replay mismatch at t={seconds:.4f}s, measured {distance} m and "
                             f"{speed} km/h, expected {expected_m:.3f} m and {expected_kmh:.3f} km/h")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=sorted(_inputs()[1]))
    parser.add_argument("frames", type=Path)
    args = parser.parse_args()
    reference = ReplayReference(args.scenario)
    count = 0
    with args.frames.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            reference.verify(row["sim_time_s"], row["track_dist_m"], row["speed_kmh"])
            count += 1
    if not count:
        parser.error("No measured frames")
    print(f"Verified {count} hero poses")


if __name__ == "__main__":
    main()
