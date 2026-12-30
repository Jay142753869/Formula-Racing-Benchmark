"""
Master Procedural Asset Pipeline Orchestrator & Contract Validator.

Runs in strict deterministic order:
1. Seamless PBR Textures & 4 Equirectangular Radiance RGBE .hdr Skies (generate_textures.py)
2. 2026-Era Formula Racing Car LOD0-2, Wheels LOD0-2, Steering Wheel (generate_formula_car.py)
3. Apex Sovereign Circuit 2.25 km spline, 6-sector track meshes, 2.7 km terrain, 14 environment props (generate_circuit.py)
4. Comprehensive Round-Trip Validation of every .obj, .mtl, .glb, .hdr, and circuit_data.json against Configs/*.json
5. Manifest generation: SharedAssets/asset_manifest.json & SharedAssets/Materials/material_catalog.json
6. Watermarked visual verification previews: SharedAssets/Previews/*.png (generate_previews.py)
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import time
from typing import Dict, List

from PIL import Image

from generate_circuit import generate_all_circuit_assets
from generate_formula_car import generate_all_car_assets
from generate_previews import generate_all_previews
from generate_textures import generate_all_textures, validate_radiance_hdr
from mesh_io import MATERIAL_CATALOG, file_sha256, parse_and_validate_glb, validate_obj_file


def _rel(path: str, root: str) -> str:
    return os.path.relpath(path, root).replace("\\", "/")


def _write_material_catalog(project_root: str) -> str:
    mat_dir = os.path.join(project_root, "SharedAssets", "Materials")
    os.makedirs(mat_dir, exist_ok=True)
    out_path = os.path.join(mat_dir, "material_catalog.json")
    catalog = {
        "schema_version": "1.0.0",
        "description": "Unified PBR material parameter & texture binding table shared by Unity URP, Unity HDRP, and UE5.",
        "materials": {},
    }
    for name, spec in MATERIAL_CATALOG.items():
        def norm_tex(t):
            return t.replace("../Textures/", "SharedAssets/Textures/") if t else None
        catalog["materials"][name] = {
            "base_color_rgba": list(spec.base_color),
            "metallic": spec.metallic,
            "roughness": spec.roughness,
            "emissive_rgb": list(spec.emissive),
            "alpha_mode": spec.alpha_mode,
            "alpha_cutoff": spec.alpha_cutoff,
            "double_sided": spec.double_sided,
            "textures": {
                "albedo": norm_tex(spec.albedo_tex),
                "normal": norm_tex(spec.normal_tex),
                "roughness": norm_tex(spec.roughness_tex),
                "metallic": norm_tex(spec.metallic_tex),
                "alpha": norm_tex(spec.alpha_tex),
                "emissive": norm_tex(spec.emissive_tex),
            },
        }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(catalog, f, indent=2)
    return out_path


def _validate_all_assets(project_root: str) -> dict:
    """
    Exhaustive round-trip validator checking EVERY generated file against locked Configs/*.json.
    Raises AssertionError immediately on any contract violation.
    """
    with open(os.path.join(project_root, "Configs", "coordinate_and_asset_spec.json"), "r", encoding="utf-8") as f:
        spec = json.load(f)
    with open(os.path.join(project_root, "Configs", "weather_presets.json"), "r", encoding="utf-8") as f:
        weather = json.load(f)["presets"]
    with open(os.path.join(project_root, "SharedAssets", "Tracks", "circuit_data.json"), "r", encoding="utf-8") as f:
        circuit = json.load(f)

    allowed_car_mats = set(spec["formula_car_spec"]["material_slots"])
    allowed_track_mats = set(spec["track_spec"]["track_material_slots"]) | allowed_car_mats

    # 1) Validate EVERY .obj / .glb pair in SharedAssets/Cars, Tracks, Environment
    categories = {
        "cars": os.path.join(project_root, "SharedAssets", "Cars"),
        "tracks": os.path.join(project_root, "SharedAssets", "Tracks"),
        "environment": os.path.join(project_root, "SharedAssets", "Environment"),
    }
    manifest_meshes: Dict[str, Dict[str, dict]] = {"cars": {}, "tracks": {}, "environment": {}}
    total_mesh_count = 0
    total_tris = 0

    for cat, folder in categories.items():
        glb_files = sorted(f for f in os.listdir(folder) if f.endswith(".glb"))
        assert len(glb_files) > 0, f"No .glb meshes found in {folder}"
        for fname in glb_files:
            stem = os.path.splitext(fname)[0]
            glb_path = os.path.join(folder, fname)
            obj_path = os.path.join(folder, stem + ".obj")
            mtl_path = os.path.join(folder, stem + ".mtl")

            glb_info = parse_and_validate_glb(glb_path)
            obj_info = validate_obj_file(obj_path)
            assert glb_info["triangles"] == obj_info["triangles"], (
                f"Triangle count mismatch OBJ vs GLB for {stem}: {obj_info['triangles']} vs {glb_info['triangles']}"
            )
            assert set(glb_info["materials"]) == set(obj_info["materials"]), (
                f"Material slot mismatch OBJ vs GLB for {stem}"
            )
            if cat == "cars":
                unknown = set(glb_info["materials"]) - allowed_car_mats
                assert not unknown, f"Unexpected car material slots in {stem}: {unknown}"
            else:
                unknown = set(glb_info["materials"]) - allowed_track_mats
                assert not unknown, f"Unexpected track/env material slots in {stem}: {unknown}"

            if stem.startswith("track_asphalt_s"):
                assert glb_info["has_color0"], f"Asphalt GLB missing COLOR_0 vertex colors: {stem}"
                vcol_path = os.path.join(folder, stem + "_vcol.json")
                assert os.path.isfile(vcol_path), f"Missing companion vertex color JSON: {vcol_path}"

            entry = {
                "obj": _rel(obj_path, project_root),
                "mtl": _rel(mtl_path, project_root),
                "glb": _rel(glb_path, project_root),
                "vertices": glb_info["vertices"],
                "triangles": glb_info["triangles"],
                "materials": glb_info["materials"],
                "has_vertex_colors": glb_info["has_color0"],
                "bbox_min_rh": glb_info["bbox_min_rh"],
                "bbox_max_rh": glb_info["bbox_max_rh"],
                "dimensions_m": glb_info["dimensions_m"],
                "obj_size_bytes": obj_info["size_bytes"],
                "glb_size_bytes": glb_info["size_bytes"],
                "obj_sha256": obj_info["sha256"],
                "glb_sha256": glb_info["sha256"],
            }
            manifest_meshes[cat][stem] = entry
            total_mesh_count += 1
            total_tris += glb_info["triangles"]

    # 2) Verify all asset_files explicitly declared in Configs/coordinate_and_asset_spec.json exist
    for k, rel_p in spec["formula_car_spec"]["asset_files"].items():
        abs_p = os.path.join(project_root, rel_p)
        assert os.path.isfile(abs_p), f"Required car asset_file missing ({k}): {rel_p}"

    # Verify car real-world dimensions (~5.40m length, ~1.90m width, ~1.05m T-Cam height)
    body0 = manifest_meshes["cars"]["formula_car_body_lod0"]
    assert abs(body0["dimensions_m"][0] - 1.90) <= 0.03, f"Car width off: {body0['dimensions_m']}"
    assert abs(body0["dimensions_m"][2] - 5.40) <= 0.05, f"Car length off: {body0['dimensions_m']}"
    assert abs(body0["bbox_max_rh"][1] - 1.05) <= 0.02, f"T-Cam height off: {body0['bbox_max_rh']}"
    assert body0["bbox_min_rh"][1] >= 0.030, f"Floor clearance clips below 0.030m: {body0['bbox_min_rh']}"

    # Verify all 8 car materials appear across car assets
    all_used_car_mats = set()
    for info in manifest_meshes["cars"].values():
        all_used_car_mats.update(info["materials"])
    assert allowed_car_mats.issubset(all_used_car_mats), (
        f"Unused car material slots: {allowed_car_mats - all_used_car_mats}"
    )

    # 3) Verify circuit_data.json schema & invariants
    for req_key in ("name", "total_length_m", "main_straight_length_m", "road_width_m", "sector_count", "sectors", "samples", "props", "grid_slots"):
        assert req_key in circuit, f"circuit_data.json missing field: {req_key}"
    assert circuit["sector_count"] == 6 and len(circuit["sectors"]) == 6
    assert 1800.0 <= circuit["total_length_m"] <= 2600.0
    assert circuit["main_straight_length_m"] >= 650.0
    assert len(circuit["grid_slots"]) == 22
    for sec in circuit["sectors"]:
        for mkey in ("asphalt_mesh", "kerbs_mesh", "runoff_mesh", "barriers_mesh"):
            assert os.path.isfile(os.path.join(project_root, sec[mkey])), f"Sector mesh missing: {sec[mkey]}"

    # 4) Verify all textures & 4 Radiance .hdr sky panoramas
    tex_dir = os.path.join(project_root, "SharedAssets", "Textures")
    tex_manifest: Dict[str, dict] = {}
    for fname in sorted(os.listdir(tex_dir)):
        fpath = os.path.join(tex_dir, fname)
        if fname.endswith(".png"):
            with Image.open(fpath) as im:
                w, h = im.size
                mode = im.mode
            tex_manifest[fname] = {
                "path": _rel(fpath, project_root),
                "width": w,
                "height": h,
                "mode": mode,
                "size_bytes": os.path.getsize(fpath),
                "sha256": file_sha256(fpath),
            }
        elif fname.endswith(".hdr"):
            hinfo = validate_radiance_hdr(fpath)
            hinfo["path"] = _rel(fpath, project_root)
            hinfo["sha256"] = file_sha256(fpath)
            tex_manifest[fname] = hinfo

    for wkey, preset in weather.items():
        hdr_rel = preset["sky_hdr_file"]
        assert os.path.isfile(os.path.join(project_root, hdr_rel)), f"Missing weather sky HDR ({wkey}): {hdr_rel}"

    return {
        "total_mesh_pairs": total_mesh_count,
        "total_triangles_all_meshes": total_tris,
        "cars": manifest_meshes["cars"],
        "tracks": manifest_meshes["tracks"],
        "environment": manifest_meshes["environment"],
        "textures": tex_manifest,
        "circuit_summary": {
            "name": circuit["name"],
            "total_length_m": circuit["total_length_m"],
            "main_straight_length_m": circuit["main_straight_length_m"],
            "road_width_m": circuit["road_width_m"],
            "sector_count": circuit["sector_count"],
            "sample_count": len(circuit["samples"]),
            "prop_counts": {k: len(v) for k, v in circuit["props"].items()},
            "grid_slot_count": len(circuit["grid_slots"]),
        },
    }


def main() -> int:
    t0 = time.perf_counter()
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    print("=========================================================================")
    print(" Formula-Racing-Benchmark — Procedural Asset Generation Pipeline (v1.0)")
    print(f" Workspace Root: {project_root}")
    print("=========================================================================")

    # Step 1: Textures + Sky HDRs
    tex_res = generate_all_textures(project_root)

    # Step 2: Formula Racing Car (Body LOD0-2, Front/Rear Wheels LOD0-2, Steering Wheel)
    generate_all_car_assets(project_root)

    # Step 3: Apex Sovereign Circuit (spline, 6 sectors, distant terrain, 14 environment props)
    generate_all_circuit_assets(project_root)

    # Step 4: Write Material Catalog
    mat_cat_path = _write_material_catalog(project_root)

    # Step 5: Exhaustive Round-Trip Validation across all generated assets
    print("[Validate] Running exhaustive OBJ / GLB / HDR / JSON schema validation...")
    val = _validate_all_assets(project_root)

    # Step 6: Write SharedAssets/asset_manifest.json
    manifest = {
        "schema_version": "1.0.0",
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "generator": "Tools/AssetGenerator/generate_all.py",
        "coordinate_frame_meshes": "right_handed_y_up_z_forward_minus_x_right_meters_gltf2",
        "coordinate_frame_json": "left_handed_y_up_z_forward_plus_x_right_meters",
        "car_assembly_mounts_canonical_m": {
            "wheel_fl": [-0.78, 0.36, 1.70],
            "wheel_fr": [0.78, 0.36, 1.70],
            "wheel_rl": [-0.78, 0.36, -1.70],
            "wheel_rr": [0.78, 0.36, -1.70],
            "steering_wheel_pos": [0.0, 0.50, 0.54],
            "steering_wheel_pitch_deg": -14.0,
        },
        "material_catalog": _rel(mat_cat_path, project_root),
        "circuit_data": "SharedAssets/Tracks/circuit_data.json",
        "validation_passed": True,
        "summary": {
            "mesh_pairs_obj_glb": val["total_mesh_pairs"],
            "texture_and_hdr_files": len(val["textures"]),
            "total_triangles_all_meshes": val["total_triangles_all_meshes"],
            "circuit": val["circuit_summary"],
        },
        "cars": val["cars"],
        "tracks": val["tracks"],
        "environment": val["environment"],
        "textures": val["textures"],
    }

    manifest_path = os.path.join(project_root, "SharedAssets", "asset_manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    # Step 7: Visual verification previews
    preview_paths = generate_all_previews(project_root, manifest)
    manifest["previews"] = [_rel(p, project_root) for p in preview_paths]
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    elapsed = time.perf_counter() - t0
    print("=========================================================================")
    print(f" ASSET PIPELINE COMPLETE & VALIDATED in {elapsed:.1f}s")
    print(f"  Mesh Pairs (.obj + .glb): {val['total_mesh_pairs']}")
    print(f"  Texture & Sky HDR Files : {len(val['textures'])}")
    print(f"  Circuit                 : {val['circuit_summary']['name']} ({val['circuit_summary']['total_length_m']} m)")
    print(f"  Manifest                : {_rel(manifest_path, project_root)}")
    print("  Previews                :")
    for p in preview_paths:
        print(f"    - {_rel(p, project_root)}")
    print("=========================================================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
