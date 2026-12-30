"""Reference math, circuit and static source checks. No engines or GPU required."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from replay_reference import ROOT, ReplayReference, _inputs


class TestPackReplay(unittest.TestCase):
    def test_grid_and_players(self):
        slots = _inputs()[0]["grid_slots"]
        self.assertEqual(len(slots), 22)
        for i, slot in enumerate(slots):
            self.assertEqual(slot["dist_m"], slots[0]["dist_m"] - 8 * i)
            self.assertEqual(slot["lateral_offset_m"], 2.9 if i % 2 else -2.9)
        files = [ROOT / player / "Assets/Scripts/Runtime/PackReplay.cs"
                 for player in ("Unity-URP", "Unity-HDRP")]
        self.assertEqual(files[0].read_bytes(), files[1].read_bytes())

    def test_banked_road_basis(self):
        def cross(a, b):
            return tuple(a[(i + 1) % 3] * b[(i + 2) % 3] - a[(i + 2) % 3] * b[(i + 1) % 3]
                         for i in range(3))

        def ue(v):
            return v[2], v[0], v[1]

        for sample in _inputs()[0]["samples"]:
            n, t = sample["normal"], sample["tangent"]
            right = cross(n, t)
            self.assertGreater(sum(a * b for a, b in zip(right, sample["right"])), 0.9999)
            self.assertEqual(ue(right), cross(ue(n), ue(t)))

    def test_envelope_and_lap_boundary(self):
        for scenario in ("grid_22", "pit_complex"):
            ref = ReplayReference(scenario)
            for v0, v1 in zip(ref.speed, ref.speed[1:]):
                acceleration = (v1 ** 2 - v0 ** 2) / 4
                self.assertLessEqual(acceleration, 14 + 1e-9)
                self.assertGreaterEqual(acceleration, -32 - 1e-9)
            self.assertEqual(ref.sample(0), ref.sample(ref.times[-1]))
            for t in (0, 5, 30, 60, 120):
                dist, speed = ref.sample(t)
                ref.verify(t + 0.00005, round(dist, 2), round(speed, 2))
                with self.assertRaises(ValueError):
                    ref.verify(t, dist + 0.1, speed)
                with self.assertRaises(ValueError):
                    ref.verify(t, dist, speed + 0.1)

    def test_static_and_nonfinite(self):
        ref = ReplayReference("showcase")
        ref.verify(60, 30, 0)
        for args in ((0, 30, 1), (-1, 30, 0), (0, 30, "nan"), (1, "nan", 0)):
            with self.assertRaises(ValueError):
                ref.verify(*args)


if __name__ == "__main__":
    unittest.main()
