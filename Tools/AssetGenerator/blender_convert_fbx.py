"""
Optional Blender Headless GLB -> FBX Batch Converter.

Usage (only needed if you install Blender 3.6+/4.x and want .fbx copies alongside .obj/.glb):
    blender --background --python Tools/AssetGenerator/blender_convert_fbx.py

Converts every SharedAssets/{Cars,Tracks,Environment}/*.glb into a sibling .fbx preserving:
- Metric scale (1.0)
- Material slot names
- Smooth/split vertex normals
- Vertex color attributes (COLOR_0)
- Y-up, +Z forward axis convention compatible with Unity & Unreal Engine 5.
"""

from __future__ import annotations

import os
import sys


def convert_all_glb_to_fbx() -> int:
    try:
        import bpy  # type: ignore
    except ImportError:
        print(
            "[ERROR] This optional converter must be executed inside Blender:\n"
            "  blender --background --python Tools/AssetGenerator/blender_convert_fbx.py"
        )
        return 1

    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_root = os.path.abspath(os.path.join(script_dir, "..", ".."))
    shared_root = os.path.join(project_root, "SharedAssets")
    subfolders = ("Cars", "Tracks", "Environment")

    converted = 0
    for sub in subfolders:
        folder = os.path.join(shared_root, sub)
        if not os.path.isdir(folder):
            continue
        for fname in sorted(os.listdir(folder)):
            if not fname.endswith(".glb"):
                continue
            glb_path = os.path.join(folder, fname)
            fbx_path = os.path.splitext(glb_path)[0] + ".fbx"

            # Reset clean empty scene
            bpy.ops.wm.read_factory_settings(use_empty=True)
            bpy.ops.import_scene.gltf(filepath=glb_path)

            bpy.ops.export_scene.fbx(
                filepath=fbx_path,
                use_selection=False,
                global_scale=1.0,
                apply_unit_scale=True,
                apply_scale_options="FBX_SCALE_ALL",
                axis_forward="Z",
                axis_up="Y",
                mesh_smooth_type="FACE",
                use_mesh_modifiers=True,
                colors_type="SRGB",
                path_mode="AUTO",
            )
            converted += 1
            print(f"[FBX] Converted {os.path.relpath(fbx_path, project_root)}")

    print(f"[FBX] Batch conversion finished: {converted} .fbx files created.")
    return 0


if __name__ == "__main__":
    sys.exit(convert_all_glb_to_fbx())
