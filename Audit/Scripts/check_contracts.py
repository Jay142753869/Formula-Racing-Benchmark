"""Inspect archived text and hash-matched geometry without loading any project code."""
import ast
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
from zipfile import ZipFile

BASE = Path(__file__).resolve().parents[1]


def mesh_counts(data, glb):
    if not glb:
        lines = data.splitlines()
        faces = [s for s in lines if s.startswith(b"f ")]
        return sum(len(s.split()) - 3 for s in faces), sorted({len(s.split()) - 1 for s in lines if s.startswith(b"v ")})
    magic, version, size, length, kind = struct.unpack_from("<4sIII4s", data)
    if (magic, version, size, kind) != (b"glTF", 2, len(data), b"JSON"):
        raise ValueError("Invalid GLB header")
    doc = json.loads(data[20:20+length])
    tri = 0
    color = set()
    for mesh in doc["meshes"]:
        for p in mesh["primitives"]:
            count = doc["accessors"][p["indices"]]["count"]
            if p.get("mode", 4) != 4 or count % 3:
                raise ValueError("Expected indexed triangles")
            tri += count // 3
            if "COLOR_0" in p["attributes"]:
                color.add(doc["accessors"][p["attributes"]["COLOR_0"]]["type"])
    return tri, sorted(color)


def inspect(z, files):
    def load(key):
        return json.loads(z.read(key).decode("utf-8-sig"))

    report = {"files": len(files), "archived": len(z.namelist()), "mismatches": [], "python_parse": {},
              "indicators": {}, "assets": {}, "fov": {}, "results": []}
    for key in z.namelist():
        raw = z.read(key)
        if hashlib.sha256(raw).hexdigest() != files[key]["sha256"]:
            raise ValueError("Archive mismatch " + key)
        if key.endswith(".py"):
            try:
                ast.parse(raw, filename=key)
                report["python_parse"][key] = "parsed"
            except SyntaxError as e:
                report["python_parse"][key] = str(e)
        if key.endswith((".py", ".cs", ".cpp", ".ps1", ".h", ".shader")):
            for i, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
                for token in ("todo", "fixme", "placeholder", "mock", "simulate", "synthetic", "estimate", "fallback", "random", "dummy"):
                    if token in line.lower():
                        report["indicators"].setdefault(token, {}).setdefault(key, []).append(i)
    report["results"] = [k for k in files if k.startswith(("Results/", "Builds/")) and not k.endswith(".gitkeep")]
    bench = load("Configs/benchmark_matrix.json")
    ab = load("Configs/ablation_matrix.json")
    core = bench["core_matrix"]
    report["matrix"] = {"core_cells_per_engine": len(core), "core_runs_per_engine": sum(c["repeats"] for c in core),
                        "ablation_cells": {e: len(ab[e]["cases"]) for e in ("unity_urp", "unity_hdrp", "ue5")},
                        "budget_cells": [c["id"] for c in core if c["experiment"] == "C"]}
    report["tier_workloads"] = {q: [c["id"] for c in core if c["quality"] == q] for q in sorted({c["quality"] for c in core})}
    report["weight_sum"] = sum(c["weight"] for c in load("Configs/scoring_rubric.json")["categories"])
    for name, cam in load("Configs/cameras.json")["cameras"].items():
        for ratio in (10, 9):
            expected = math.degrees(2 * math.atan(math.tan(math.radians(cam["vertical_fov_deg"]) / 2) * 16 / ratio))
            report["fov"][f"{name}_16_{ratio}"] = [cam[f"hfov_16_{ratio}_deg"], round(expected, 5)]
    spec = load("Configs/coordinate_and_asset_spec.json")["formula_car_spec"]
    key = "SharedAssets/Tracks/circuit_data.json"
    if key in z.namelist():
        track = load(key)
        points = track["samples"]
        refs = {v for item in track["sectors"] + sum(track["props"].values(), [])
                for v in item.values() if isinstance(v, str) and v.startswith("SharedAssets/")}
        speeds = [p["target_speed_kmh"] for p in points]
        report["track"] = {
            "declared_m": track["total_length_m"], "straight_m": track["main_straight_length_m"],
            "polyline_closed_m": sum(math.dist(a["pos"], b["pos"]) for a, b in zip(points, points[1:]+points[:1])),
            "samples": len(points), "sectors": len(track["sectors"]), "slots": len(track["grid_slots"]),
            "widths_m": sorted({s["width_m"] for s in points}), "speed_range_kmh": [min(speeds), max(speeds)],
            "ordered": all(a["dist_m"] < b["dist_m"] for a, b in zip(points, points[1:])),
            "props": {k: len(v) for k, v in track["props"].items()},
            "missing_references": sorted(refs.union(spec["asset_files"].values()) - files.keys()),
            "missing_glb_twins": sorted(k for k in refs if k.endswith(".obj") and k[:-4]+".glb" not in files)}
    for key in files:
        if not key.startswith("SharedAssets/") or not key.endswith(".obj"):
            continue
        pair = {}
        report["assets"][key] = pair
        for ext in ("obj", "glb"):
            filename = key[:-3] + ext
            path = BASE.parent / filename
            if filename not in files or not path.is_file():
                report["mismatches"].append(filename)
                continue
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != files[filename].get("sha256"):
                report["mismatches"].append(filename)
                continue
            pair[ext] = mesh_counts(data, ext == "glb")
        if len(pair) == 2 and pair["obj"][0] != pair["glb"][0]:
            report["mismatches"].append(key + " triangle_count")
        if key.startswith("SharedAssets/Cars/") and "_lod" in key and "glb" in pair:
            target = spec["lod_targets"]["LOD"+key[-5]]["body_tris_target" if "_body_" in key else "wheel_tris_target"]
            pair["target"] = target
            pair["in_range"] = target[0] <= pair["glb"][0] <= target[1]
        if key[:-4]+"_vcol.json" in z.namelist():
            rgba = load(key[:-4]+"_vcol.json")["rgba"]
            alpha = [c[3] for c in rgba]
            pair["alpha_min_max"] = [min(alpha), max(alpha)]
    return report


if __name__ == "__main__":
    folder = BASE / "Evidence" / sys.argv[1]
    with ZipFile(folder / "sources.zip") as archive:
        result = inspect(archive, json.loads((folder / "inventory.json").read_text("utf8"))["files"])
    print(json.dumps(result, indent=2, ensure_ascii=True))
