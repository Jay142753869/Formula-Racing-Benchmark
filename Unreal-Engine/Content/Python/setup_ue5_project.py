"""
Formula-Racing-Benchmark — Unreal Engine 5 Headless Project Setup & Scene Assembly
=================================================================================
Compatible with Unreal Engine 5.5 / 5.6 / 5.7.

Headless invocation:
    UnrealEditor-Cmd.exe "<repo>/Unreal-Engine/FormulaBenchmark.uproject" ^
        -run=pythonscript ^
        -script="<repo>/Unreal-Engine/Content/Python/setup_ue5_project.py" ^
        -unattended -nosplash -nop4

What this script performs deterministically:
  1. Stages locked JSON contracts (Configs/*.json + SharedAssets/Tracks/circuit_data.json)
     into Content/BenchmarkData/ so packaged standalone builds are self-contained.
  2. Creates MPC_TrackWeather Material Parameter Collection (Wetness, PuddleLevel,
     CloudCoverage, NightMode).
  3. Imports 2K PBR textures & 4 Sky HDRIs from SharedAssets/Textures/ with exact
     UE5 channel settings (*_ue_orm.png -> linear TC_Masks; *_normal.png -> TC_Normalmap
     with flip_green_channel=True).
  4. Programmatically constructs Master PBR Materials (M_FormulaAsphalt with vertex-color
     R/G/B/A rubber/wear/puddle/grime + MPC_TrackWeather wetness/puddle blend + macro
     anti-tiling + specular roughness clamp; M_FormulaCarPaint with Clear Coat;
     M_FormulaCarbon; M_FormulaTire; M_FormulaGlass; M_FormulaEmissive; M_FormulaMirror;
     M_FormulaTrackProp; M_FormulaCatchFence) and all 26 MaterialInstanceConstants
     matching Configs/coordinate_and_asset_spec.json.
  5. Imports Formula Car LOD0-2 meshes, 6 Track Sector meshes (S0..S5), and Environment
     props (.glb primary via InterchangeManager, .obj fallback via AssetImportTask),
     configures LOD screen-size thresholds & Nanite settings, and assigns materials.
  6. Assembles and saves /Game/Maps/FormulaCircuit.umap (non-World-Partition with
     ForceNoPrecomputedLighting=False so baked Lightmass fallback remains available),
     including 6 tagged track sectors, HISM-batched trees/brake boards/billboards,
     pit complex, grandstands, gantries, floodlight towers + tagged SpotLights,
     SkyAtmosphere, VolumetricCloud, ExponentialHeightFog, DirectionalLight, SkyLight,
     PostProcessVolume, SphereReflectionCaptures, and our C++ runtime manager actors.
"""

from __future__ import annotations

import json
import math
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import unreal


# =============================================================================
# Coordinate Conversion (Exact Contract: Configs/coordinate_and_asset_spec.json)
# Canonical JSON (LH, meters): +X Right, +Y Up, +Z Forward
# UE5 World      (LH, cm):     +X Forward, +Y Right, +Z Up
# Cyclic permutation (det = +1): X_ue = Z*100, Y_ue = X*100, Z_ue = Y*100
# =============================================================================

def canonical_pos_to_ue(pos: List[float]) -> unreal.Vector:
    x, y, z = float(pos[0]), float(pos[1]), float(pos[2])
    return unreal.Vector(z * 100.0, x * 100.0, y * 100.0)


def canonical_dir_to_ue(direction: List[float]) -> unreal.Vector:
    x, y, z = float(direction[0]), float(direction[1]), float(direction[2])
    v = unreal.Vector(z, x, y)
    length = math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z)
    if length > 1e-6:
        return unreal.Vector(v.x / length, v.y / length, v.z / length)
    return unreal.Vector(0.0, 0.0, -1.0)


def canonical_scale_to_ue(scale: Any) -> unreal.Vector:
    if isinstance(scale, (list, tuple)) and len(scale) >= 3:
        return unreal.Vector(float(scale[2]), float(scale[0]), float(scale[1]))
    s = float(scale) if scale is not None else 1.0
    return unreal.Vector(s, s, s)


def compute_sun_rotator(elevation_deg: float, azimuth_deg: float) -> unreal.Rotator:
    pitch = -float(elevation_deg)
    yaw = (float(azimuth_deg) + 180.0) % 360.0
    return unreal.Rotator(roll=0.0, pitch=pitch, yaw=yaw)


def dir_to_rotator(direction_ue: unreal.Vector) -> unreal.Rotator:
    return unreal.MathLibrary.make_rot_from_x(direction_ue)


# =============================================================================
# Path & JSON Helpers
# =============================================================================

def _safe_set_prop(obj: Any, prop_name: str, value: Any) -> bool:
    try:
        obj.set_editor_property(prop_name, value)
        return True
    except Exception as exc:
        unreal.log_warning(f"[FormulaSetup] Could not set '{prop_name}' on {obj}: {exc}")
        return False


def get_project_and_repo_roots() -> Tuple[Path, Path]:
    project_dir = Path(unreal.Paths.project_dir()).resolve()
    repo_root = project_dir.parent
    return project_dir, repo_root


def load_json_file(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        unreal.log_warning(f"[FormulaSetup] JSON file not found: {path}")
        return {}
    with path.open("r", encoding="utf-8") as fp:
        return json.load(fp)


def sanitize_asset_name(stem: str) -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in stem)
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    return cleaned.strip("_")


def resolve_mesh_source_file(repo_root: Path, rel_path: str) -> Optional[Path]:
    """Prefers .glb (native UE5 Interchange glTF 2.0) and falls back to .obj if .glb is absent."""
    if not rel_path:
        return None
    raw = (repo_root / rel_path).resolve()
    if raw.suffix.lower() == ".obj":
        glb_candidate = raw.with_suffix(".glb")
        if glb_candidate.is_file():
            return glb_candidate
    if raw.is_file():
        return raw
    for ext in (".glb", ".gltf", ".obj", ".fbx"):
        alt = raw.with_suffix(ext)
        if alt.is_file():
            return alt
    return None


# =============================================================================
# Stage 1: Stage Locked JSON Contracts for Standalone Packaging
# =============================================================================

def stage_benchmark_json_data(project_dir: Path, repo_root: Path) -> None:
    dest_root = project_dir / "Content" / "BenchmarkData"
    configs_src = repo_root / "Configs"
    configs_dst = dest_root / "Configs"
    configs_dst.mkdir(parents=True, exist_ok=True)

    copied = 0
    if configs_src.is_dir():
        for src_file in configs_src.glob("*.json"):
            shutil.copy2(src_file, configs_dst / src_file.name)
            copied += 1

    track_json_src = repo_root / "SharedAssets" / "Tracks" / "circuit_data.json"
    if track_json_src.is_file():
        track_dst = dest_root / "SharedAssets" / "Tracks"
        track_dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(track_json_src, track_dst / "circuit_data.json")
        copied += 1

    unreal.log(f"[FormulaSetup] Staged {copied} JSON contract/data files into {dest_root}")


# =============================================================================
# Stage 2: Create MPC_TrackWeather Material Parameter Collection
# =============================================================================

def create_or_update_weather_mpc() -> unreal.MaterialParameterCollection:
    package_path = "/Game/Materials"
    asset_name = "MPC_TrackWeather"
    full_path = f"{package_path}/{asset_name}"

    mpc = unreal.EditorAssetLibrary.load_asset(full_path)
    if mpc is None:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        factory = unreal.MaterialParameterCollectionFactoryNew()
        mpc = asset_tools.create_asset(asset_name, package_path, unreal.MaterialParameterCollection, factory)

    scalar_defs = [
        ("Wetness", 0.0),
        ("PuddleLevel", 0.0),
        ("CloudCoverage", 0.22),
        ("NightMode", 0.0),
    ]

    params = []
    for param_name, default_val in scalar_defs:
        p = unreal.CollectionScalarParameter()
        p.set_editor_property("parameter_name", unreal.Name(param_name))
        p.set_editor_property("default_value", float(default_val))
        params.append(p)

    mpc.set_editor_property("scalar_parameters", params)
    unreal.EditorAssetLibrary.save_asset(full_path)
    unreal.log(f"[FormulaSetup] Created/updated {full_path} with {len(params)} scalar parameters.")
    return mpc


# =============================================================================
# Stage 3: Import 2K PBR Textures & Sky HDRIs
# =============================================================================

def import_shared_textures(repo_root: Path) -> Dict[str, unreal.Texture]:
    textures_dir = repo_root / "SharedAssets" / "Textures"
    dest_path = "/Game/Textures"
    imported_map: Dict[str, unreal.Texture] = {}

    if not textures_dir.is_dir():
        unreal.log_warning(f"[FormulaSetup] SharedAssets/Textures not found at {textures_dir}; skipping texture import.")
        return imported_map

    tasks: List[unreal.AssetImportTask] = []
    expected_assets: List[Tuple[str, Path]] = []

    for file_path in sorted(textures_dir.iterdir()):
        if not file_path.is_file():
            continue
        ext = file_path.suffix.lower()
        if ext not in (".png", ".hdr", ".exr", ".tga", ".jpg"):
            continue
        lower_name = file_path.name.lower()
        # Skip Unity-specific packed MaskMaps and sky preview PNGs
        if "_unity_maskmap" in lower_name or lower_name.endswith("_preview.png"):
            continue

        asset_name = "T_" + sanitize_asset_name(file_path.stem)
        task = unreal.AssetImportTask()
        task.filename = str(file_path)
        task.destination_path = dest_path
        task.destination_name = asset_name
        task.replace_existing = True
        task.automated = True
        task.save = False
        tasks.append(task)
        expected_assets.append((f"{dest_path}/{asset_name}", file_path))

    if tasks:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        asset_tools.import_asset_tasks(tasks)

    # Enforce strict UE5 color space, compression, and OpenGL->DirectX normal green-channel flip
    for asset_path, src_file in expected_assets:
        tex = unreal.EditorAssetLibrary.load_asset(asset_path)
        if tex is None:
            continue

        stem_lower = src_file.stem.lower()
        ext_lower = src_file.suffix.lower()

        try:
            if ext_lower in (".hdr", ".exr"):
                tex.set_editor_property("srgb", False)
                tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_HDR)
            elif "_ue_orm" in stem_lower or stem_lower.endswith("_orm"):
                tex.set_editor_property("srgb", False)
                tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
            elif "_normal" in stem_lower:
                tex.set_editor_property("srgb", False)
                tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
                tex.set_editor_property("flip_green_channel", True)
            elif any(tok in stem_lower for tok in ("_roughness", "_ao", "_metallic", "_macro", "_mask", "_height")):
                tex.set_editor_property("srgb", False)
                tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_GRAYSCALE)
            else:
                tex.set_editor_property("srgb", True)
                tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_DEFAULT)

            # High-speed tarmac & track signage benefit from mip-sharpening / anisotropic filtering
            if "asphalt" in stem_lower or "fence" in stem_lower or "kerb" in stem_lower:
                tex.set_editor_property("filter", unreal.TextureFilter.TF_TRILINEAR)
                tex.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_WORLD)
        except Exception as exc:
            unreal.log_warning(f"[FormulaSetup] Texture property adjustment warning on {asset_path}: {exc}")

        unreal.EditorAssetLibrary.save_asset(asset_path)
        imported_map[stem_lower] = tex

    unreal.log(f"[FormulaSetup] Imported and configured {len(imported_map)} UE5 textures.")
    return imported_map


def find_texture(tex_map: Dict[str, unreal.Texture], *keywords: str) -> Optional[unreal.Texture]:
    for key, tex in tex_map.items():
        if all(kw in key for kw in keywords):
            return tex
    return None


# =============================================================================
# Stage 4: Programmatic Master PBR Materials & 26 MaterialInstanceConstants
# =============================================================================

def _create_or_reset_material(asset_name: str, package_path: str = "/Game/Materials") -> unreal.Material:
    full_path = f"{package_path}/{asset_name}"
    mat = unreal.EditorAssetLibrary.load_asset(full_path)
    if mat is None:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        factory = unreal.MaterialFactoryNew()
        mat = asset_tools.create_asset(asset_name, package_path, unreal.Material, factory)
    else:
        unreal.MaterialEditingLibrary.delete_all_material_expressions(mat)
    return mat


def _add_node(mat: unreal.Material, expr_cls: Any, x: int, y: int) -> Any:
    return unreal.MaterialEditingLibrary.create_material_expression(mat, expr_cls, x, y)


def _add_scalar_param(mat: unreal.Material, name: str, default_val: float, x: int, y: int) -> Any:
    node = _add_node(mat, unreal.MaterialExpressionScalarParameter, x, y)
    node.set_editor_property("parameter_name", unreal.Name(name))
    node.set_editor_property("default_value", float(default_val))
    return node


def _add_vector_param(mat: unreal.Material, name: str, rgba: Tuple[float, float, float, float], x: int, y: int) -> Any:
    node = _add_node(mat, unreal.MaterialExpressionVectorParameter, x, y)
    node.set_editor_property("parameter_name", unreal.Name(name))
    node.set_editor_property("default_value", unreal.LinearColor(rgba[0], rgba[1], rgba[2], rgba[3]))
    return node


def _add_tex_param(
    mat: unreal.Material,
    name: str,
    default_tex: Optional[unreal.Texture],
    sampler_type: unreal.MaterialSamplerType,
    x: int,
    y: int,
) -> Any:
    node = _add_node(mat, unreal.MaterialExpressionTextureSampleParameter2D, x, y)
    node.set_editor_property("parameter_name", unreal.Name(name))
    node.set_editor_property("sampler_type", sampler_type)
    if default_tex is not None:
        node.set_editor_property("texture", default_tex)
    return node


def _add_mpc_param(mat: unreal.Material, mpc: unreal.MaterialParameterCollection, param_name: str, x: int, y: int) -> Any:
    node = _add_node(mat, unreal.MaterialExpressionCollectionParameter, x, y)
    node.set_editor_property("collection", mpc)
    node.set_editor_property("parameter_name", unreal.Name(param_name))
    return node


def _connect(src: Any, src_pin: str, dst: Any, dst_pin: str) -> None:
    unreal.MaterialEditingLibrary.connect_material_expressions(src, src_pin, dst, dst_pin)


def _connect_prop(src: Any, src_pin: str, prop: unreal.MaterialProperty) -> None:
    unreal.MaterialEditingLibrary.connect_material_property(src, src_pin, prop)


def build_master_asphalt_material(
    mpc: unreal.MaterialParameterCollection,
    tex_map: Dict[str, unreal.Texture],
) -> unreal.Material:
    """
    M_FormulaAsphalt:
      - Fine UV aggregate albedo / normal / ORM + Macro anti-tiling break-up (UV * 0.06)
      - Vertex Color R (racing line rubber darkening), G (wear/brake marks),
        B (puddle depression mask), A (edge grime/marbles)
      - MPC_TrackWeather Wetness & PuddleLevel dynamic blend:
        wet darkening, wet roughness reduction, mirror-like puddle roughness (0.025)
        with flattened puddle normals, and specular roughness floor clamping.
    """
    mat = _create_or_reset_material("M_FormulaAsphalt")
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_DEFAULT_LIT)

    albedo_tex = find_texture(tex_map, "asphalt", "albedo")
    orm_tex = find_texture(tex_map, "asphalt", "ue_orm")
    normal_tex = find_texture(tex_map, "asphalt", "normal")
    macro_tex = find_texture(tex_map, "asphalt", "macro")

    # UV Tiling: Fine & Macro anti-tiling
    uv_node = _add_node(mat, unreal.MaterialExpressionTextureCoordinate, -1600, -200)
    uv_scale = _add_scalar_param(mat, "UVScale", 1.0, -1600, -60)
    fine_uv = _add_node(mat, unreal.MaterialExpressionMultiply, -1350, -160)
    _connect(uv_node, "", fine_uv, "A")
    _connect(uv_scale, "", fine_uv, "B")

    macro_scale = _add_scalar_param(mat, "MacroUVScale", 0.06, -1600, 120)
    macro_uv = _add_node(mat, unreal.MaterialExpressionMultiply, -1350, 80)
    _connect(uv_node, "", macro_uv, "A")
    _connect(macro_scale, "", macro_uv, "B")

    # Texture samples
    albedo_sample = _add_tex_param(mat, "AlbedoTex", albedo_tex, unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, -1050, -420)
    _connect(fine_uv, "", albedo_sample, "UVs")

    orm_sample = _add_tex_param(mat, "ORMTex", orm_tex, unreal.MaterialSamplerType.SAMPLERTYPE_MASKS, -1050, 60)
    _connect(fine_uv, "", orm_sample, "UVs")

    normal_sample = _add_tex_param(mat, "NormalTex", normal_tex, unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, -1050, 420)
    _connect(fine_uv, "", normal_sample, "UVs")

    # Macro anti-tiling variation (0.85 .. 1.15)
    macro_factor = None
    if macro_tex is not None:
        macro_sample = _add_tex_param(mat, "MacroTex", macro_tex, unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_GRAYSCALE, -1050, -180)
        _connect(macro_uv, "", macro_sample, "UVs")
        macro_lerp = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -780, -180)
        macro_lerp.set_editor_property("const_a", 0.86)
        macro_lerp.set_editor_property("const_b", 1.14)
        _connect(macro_sample, "R", macro_lerp, "Alpha")
        macro_factor = macro_lerp

    # Vertex Color (R=rubber, G=wear/brakes, B=puddle mask, A=edge grime)
    vcol = _add_node(mat, unreal.MaterialExpressionVertexColor, -1050, -720)

    # MPC_TrackWeather parameters
    mpc_wet = _add_mpc_param(mat, mpc, "Wetness", -1050, 760)
    mpc_puddle = _add_mpc_param(mat, mpc, "PuddleLevel", -1050, 920)

    # Puddle mask = Clamp(VertexColor.B * PuddleLevel * 2.2, 0, 1)
    puddle_mul1 = _add_node(mat, unreal.MaterialExpressionMultiply, -780, 820)
    _connect(vcol, "B", puddle_mul1, "A")
    _connect(mpc_puddle, "", puddle_mul1, "B")

    puddle_boost = _add_node(mat, unreal.MaterialExpressionConstant, -780, 980)
    puddle_boost.set_editor_property("r", 2.2)

    puddle_mul2 = _add_node(mat, unreal.MaterialExpressionMultiply, -580, 860)
    _connect(puddle_mul1, "", puddle_mul2, "A")
    _connect(puddle_boost, "", puddle_mul2, "B")

    puddle_mask = _add_node(mat, unreal.MaterialExpressionSaturate, -380, 860)
    _connect(puddle_mul2, "", puddle_mask, "")

    # Albedo chain: Tint * Albedo * Macro * RubberDarken * BrakeDarken * WetDarken
    tint_color = _add_vector_param(mat, "TintColor", (1.0, 1.0, 1.0, 1.0), -1050, -580)
    base_col = _add_node(mat, unreal.MaterialExpressionMultiply, -760, -480)
    _connect(albedo_sample, "RGB", base_col, "A")
    _connect(tint_color, "", base_col, "B")

    if macro_factor is not None:
        mul_macro = _add_node(mat, unreal.MaterialExpressionMultiply, -560, -420)
        _connect(base_col, "", mul_macro, "A")
        _connect(macro_factor, "", mul_macro, "B")
        base_col = mul_macro

    # Racing line rubber darkening via VertexColor.R
    rubber_darken = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -560, -680)
    rubber_darken.set_editor_property("const_a", 1.0)
    rubber_darken.set_editor_property("const_b", 0.58)
    _connect(vcol, "R", rubber_darken, "Alpha")

    col_rubber = _add_node(mat, unreal.MaterialExpressionMultiply, -340, -540)
    _connect(base_col, "", col_rubber, "A")
    _connect(rubber_darken, "", col_rubber, "B")

    # Brake-zone wear darkening via VertexColor.G
    wear_darken = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -560, -820)
    wear_darken.set_editor_property("const_a", 1.0)
    wear_darken.set_editor_property("const_b", 0.70)
    _connect(vcol, "G", wear_darken, "Alpha")

    col_wear = _add_node(mat, unreal.MaterialExpressionMultiply, -180, -560)
    _connect(col_rubber, "", col_wear, "A")
    _connect(wear_darken, "", col_wear, "B")

    # Wet asphalt porosity darkening via MPC_TrackWeather.Wetness
    wet_darken = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -380, -280)
    wet_darken.set_editor_property("const_a", 1.0)
    wet_darken.set_editor_property("const_b", 0.42)
    _connect(mpc_wet, "", wet_darken, "Alpha")

    final_albedo = _add_node(mat, unreal.MaterialExpressionMultiply, 20, -460)
    _connect(col_wear, "", final_albedo, "A")
    _connect(wet_darken, "", final_albedo, "B")
    _connect_prop(final_albedo, "", unreal.MaterialProperty.MP_BASE_COLOR)

    # Roughness chain: DryRough (ORM.G * RoughnessScale) -> WetRough (0.16) -> PuddleRough (0.025) -> Clamp [0.025..0.95]
    rough_scale = _add_scalar_param(mat, "RoughnessScale", 1.0, -780, 140)
    dry_rough = _add_node(mat, unreal.MaterialExpressionMultiply, -560, 80)
    _connect(orm_sample, "G", dry_rough, "A")
    _connect(rough_scale, "", dry_rough, "B")

    # Slight extra grime roughness on track edges via VertexColor.A
    grime_rough = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -380, 80)
    grime_rough.set_editor_property("const_b", 0.92)
    _connect(dry_rough, "", grime_rough, "A")
    _connect(vcol, "A", grime_rough, "Alpha")

    wet_rough = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -200, 160)
    wet_rough.set_editor_property("const_b", 0.16)
    _connect(grime_rough, "", wet_rough, "A")
    _connect(mpc_wet, "", wet_rough, "Alpha")

    puddle_rough = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -20, 220)
    puddle_rough.set_editor_property("const_b", 0.025)
    _connect(wet_rough, "", puddle_rough, "A")
    _connect(puddle_mask, "", puddle_rough, "Alpha")

    clamped_rough = _add_node(mat, unreal.MaterialExpressionClamp, 180, 220)
    clamped_rough.set_editor_property("min_default", 0.025)
    clamped_rough.set_editor_property("max_default", 0.95)
    _connect(puddle_rough, "", clamped_rough, "")
    _connect_prop(clamped_rough, "", unreal.MaterialProperty.MP_ROUGHNESS)

    # Metallic & AO from ORM (R=AO, B=Metallic)
    _connect_prop(orm_sample, "R", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    _connect_prop(orm_sample, "B", unreal.MaterialProperty.MP_METALLIC)

    # Specular boost on wet asphalt (0.45 dry -> 0.72 wet)
    wet_spec = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, 20, 40)
    wet_spec.set_editor_property("const_a", 0.45)
    wet_spec.set_editor_property("const_b", 0.72)
    _connect(mpc_wet, "", wet_spec, "Alpha")
    _connect_prop(wet_spec, "", unreal.MaterialProperty.MP_SPECULAR)

    # Normal flattening in water puddles: Lerp(AsphaltNormal, (0,0,1), PuddleMask)
    flat_normal = _add_node(mat, unreal.MaterialExpressionConstant3Vector, -380, 560)
    flat_normal.set_editor_property("constant", unreal.LinearColor(0.0, 0.0, 1.0, 1.0))

    final_normal = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -80, 480)
    _connect(normal_sample, "", final_normal, "A")
    _connect(flat_normal, "", final_normal, "B")
    _connect(puddle_mask, "", final_normal, "Alpha")
    _connect_prop(final_normal, "", unreal.MaterialProperty.MP_NORMAL)

    unreal.MaterialEditingLibrary.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset("/Game/Materials/M_FormulaAsphalt")
    unreal.log("[FormulaSetup] Built Master Material: M_FormulaAsphalt")
    return mat


def build_master_car_paint_material(tex_map: Dict[str, unreal.Texture]) -> unreal.Material:
    """
    M_FormulaCarPaint:
      - ShadingModel = MSM_CLEAR_COAT
      - Driven dynamically per car by AFormulaCarActor MIDs:
        PrimaryColor, SecondaryColor, AccentColor, ClearCoatAmount, ClearCoatRoughness,
        BaseRoughness, Metallic, Wetness.
    """
    mat = _create_or_reset_material("M_FormulaCarPaint")
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_CLEAR_COAT)

    pri_col = _add_vector_param(mat, "PrimaryColor", (0.78, 0.08, 0.11, 1.0), -800, -360)
    _add_vector_param(mat, "SecondaryColor", (0.10, 0.11, 0.13, 1.0), -800, -160)
    _add_vector_param(mat, "AccentColor", (0.96, 0.80, 0.22, 1.0), -800, 40)

    base_rough = _add_scalar_param(mat, "BaseRoughness", 0.22, -800, 260)
    metallic = _add_scalar_param(mat, "Metallic", 0.22, -800, 380)
    cc_amount = _add_scalar_param(mat, "ClearCoatAmount", 0.85, -800, 500)
    cc_rough = _add_scalar_param(mat, "ClearCoatRoughness", 0.04, -800, 620)
    wetness = _add_scalar_param(mat, "Wetness", 0.0, -800, 740)

    # Lower effective roughness smoothly when car paint is wet
    eff_rough = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -420, 260)
    eff_rough.set_editor_property("const_b", 0.06)
    _connect(base_rough, "", eff_rough, "A")
    _connect(wetness, "", eff_rough, "Alpha")

    # Check if UE5 Python exposes ClearCoat / CustomData0 directly; otherwise use MaterialAttributes
    cc_prop = getattr(unreal.MaterialProperty, "MP_CUSTOM_DATA0", None) or getattr(unreal.MaterialProperty, "MP_CLEAR_COAT", None)
    ccr_prop = getattr(unreal.MaterialProperty, "MP_CUSTOM_DATA1", None) or getattr(unreal.MaterialProperty, "MP_CLEAR_COAT_ROUGHNESS", None)

    if cc_prop is not None and ccr_prop is not None:
        _connect_prop(pri_col, "", unreal.MaterialProperty.MP_BASE_COLOR)
        _connect_prop(metallic, "", unreal.MaterialProperty.MP_METALLIC)
        _connect_prop(eff_rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
        _connect_prop(cc_amount, "", cc_prop)
        _connect_prop(cc_rough, "", ccr_prop)
    else:
        # MaterialAttributes route guarantees ClearCoat pin connection across all UE5 versions
        mat.set_editor_property("use_material_attributes", True)
        make_attrs = _add_node(mat, unreal.MaterialExpressionMakeMaterialAttributes, -120, 0)
        _connect(pri_col, "", make_attrs, "BaseColor")
        _connect(metallic, "", make_attrs, "Metallic")
        _connect(eff_rough, "", make_attrs, "Roughness")
        for pin_name in ("ClearCoat", "CustomData0"):
            try:
                _connect(cc_amount, "", make_attrs, pin_name)
                break
            except Exception:
                pass
        for pin_name in ("ClearCoatRoughness", "CustomData1"):
            try:
                _connect(cc_rough, "", make_attrs, pin_name)
                break
            except Exception:
                pass
        _connect_prop(make_attrs, "", unreal.MaterialProperty.MP_MATERIAL_ATTRIBUTES)

    unreal.MaterialEditingLibrary.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset("/Game/Materials/M_FormulaCarPaint")
    unreal.log("[FormulaSetup] Built Master Material: M_FormulaCarPaint (MSM_CLEAR_COAT)")
    return mat


def build_master_carbon_material(tex_map: Dict[str, unreal.Texture]) -> unreal.Material:
    mat = _create_or_reset_material("M_FormulaCarbon")
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_DEFAULT_LIT)

    uv = _add_node(mat, unreal.MaterialExpressionTextureCoordinate, -1100, 0)
    uv_scale = _add_scalar_param(mat, "UVScale", 10.0, -1100, 140)
    tiled_uv = _add_node(mat, unreal.MaterialExpressionMultiply, -860, 40)
    _connect(uv, "", tiled_uv, "A")
    _connect(uv_scale, "", tiled_uv, "B")

    albedo_tex = find_texture(tex_map, "carbon", "albedo")
    orm_tex = find_texture(tex_map, "carbon", "ue_orm")
    normal_tex = find_texture(tex_map, "carbon", "normal")

    tint = _add_vector_param(mat, "TintColor", (0.14, 0.145, 0.155, 1.0), -620, -280)
    wetness = _add_scalar_param(mat, "Wetness", 0.0, -620, 480)

    if albedo_tex is not None:
        albedo_s = _add_tex_param(mat, "AlbedoTex", albedo_tex, unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, -620, -120)
        _connect(tiled_uv, "", albedo_s, "UVs")
        _connect_prop(albedo_s, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    else:
        _connect_prop(tint, "", unreal.MaterialProperty.MP_BASE_COLOR)

    if orm_tex is not None:
        orm_s = _add_tex_param(mat, "ORMTex", orm_tex, unreal.MaterialSamplerType.SAMPLERTYPE_MASKS, -620, 120)
        _connect(tiled_uv, "", orm_s, "UVs")
        wet_r = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -240, 160)
        wet_r.set_editor_property("const_b", 0.10)
        _connect(orm_s, "G", wet_r, "A")
        _connect(wetness, "", wet_r, "Alpha")
        _connect_prop(wet_r, "", unreal.MaterialProperty.MP_ROUGHNESS)
        _connect_prop(orm_s, "R", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
        _connect_prop(orm_s, "B", unreal.MaterialProperty.MP_METALLIC)
    else:
        r_param = _add_scalar_param(mat, "BaseRoughness", 0.28, -420, 160)
        m_param = _add_scalar_param(mat, "Metallic", 0.35, -420, 280)
        _connect_prop(r_param, "", unreal.MaterialProperty.MP_ROUGHNESS)
        _connect_prop(m_param, "", unreal.MaterialProperty.MP_METALLIC)

    if normal_tex is not None:
        norm_s = _add_tex_param(mat, "NormalTex", normal_tex, unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, -620, 320)
        _connect(tiled_uv, "", norm_s, "UVs")
        _connect_prop(norm_s, "", unreal.MaterialProperty.MP_NORMAL)

    unreal.MaterialEditingLibrary.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset("/Game/Materials/M_FormulaCarbon")
    return mat


def build_master_tire_material(tex_map: Dict[str, unreal.Texture]) -> unreal.Material:
    mat = _create_or_reset_material("M_FormulaTire")
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_DEFAULT_LIT)

    albedo_tex = find_texture(tex_map, "tire", "albedo")
    orm_tex = find_texture(tex_map, "tire", "ue_orm")
    normal_tex = find_texture(tex_map, "tire", "normal")

    tint = _add_vector_param(mat, "TintColor", (0.06, 0.062, 0.066, 1.0), -640, -240)
    wetness = _add_scalar_param(mat, "Wetness", 0.0, -640, 340)

    if albedo_tex is not None:
        albedo_s = _add_tex_param(mat, "AlbedoTex", albedo_tex, unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, -640, -60)
        _connect_prop(albedo_s, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    else:
        _connect_prop(tint, "", unreal.MaterialProperty.MP_BASE_COLOR)

    base_r = _add_scalar_param(mat, "BaseRoughness", 0.64, -640, 140)
    wet_r = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -280, 180)
    wet_r.set_editor_property("const_b", 0.22)
    if orm_tex is not None:
        orm_s = _add_tex_param(mat, "ORMTex", orm_tex, unreal.MaterialSamplerType.SAMPLERTYPE_MASKS, -640, 220)
        _connect(orm_s, "G", wet_r, "A")
        _connect_prop(orm_s, "R", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    else:
        _connect(base_r, "", wet_r, "A")
    _connect(wetness, "", wet_r, "Alpha")
    _connect_prop(wet_r, "", unreal.MaterialProperty.MP_ROUGHNESS)

    if normal_tex is not None:
        norm_s = _add_tex_param(mat, "NormalTex", normal_tex, unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, -640, 440)
        _connect_prop(norm_s, "", unreal.MaterialProperty.MP_NORMAL)

    unreal.MaterialEditingLibrary.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset("/Game/Materials/M_FormulaTire")
    return mat


def build_master_glass_material() -> unreal.Material:
    mat = _create_or_reset_material("M_FormulaGlass")
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_DEFAULT_LIT)
    try:
        mat.set_editor_property("translucency_lighting_mode", unreal.TranslucencyLightingMode.TLM_SURFACE)
    except Exception:
        pass

    base_col = _add_vector_param(mat, "TintColor", (0.04, 0.06, 0.09, 1.0), -500, -160)
    rough = _add_scalar_param(mat, "BaseRoughness", 0.05, -500, 40)
    spec = _add_scalar_param(mat, "Specular", 0.9, -500, 160)
    opacity = _add_scalar_param(mat, "Opacity", 0.42, -500, 280)

    _connect_prop(base_col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    _connect_prop(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    _connect_prop(spec, "", unreal.MaterialProperty.MP_SPECULAR)
    _connect_prop(opacity, "", unreal.MaterialProperty.MP_OPACITY)

    unreal.MaterialEditingLibrary.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset("/Game/Materials/M_FormulaGlass")
    return mat


def build_master_emissive_material() -> unreal.Material:
    mat = _create_or_reset_material("M_FormulaEmissive")
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_DEFAULT_LIT)

    emissive_col = _add_vector_param(mat, "EmissiveColor", (1.0, 0.06, 0.03, 1.0), -560, -100)
    emissive_int = _add_scalar_param(mat, "EmissiveIntensity", 6.0, -560, 100)
    mul = _add_node(mat, unreal.MaterialExpressionMultiply, -240, 0)
    _connect(emissive_col, "", mul, "A")
    _connect(emissive_int, "", mul, "B")

    _connect_prop(emissive_col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    _connect_prop(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)

    unreal.MaterialEditingLibrary.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset("/Game/Materials/M_FormulaEmissive")
    return mat


def build_master_mirror_material() -> unreal.Material:
    mat = _create_or_reset_material("M_FormulaMirror")
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)

    mirror_tex = _add_tex_param(mat, "MirrorTexture", None, unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, -460, 0)
    _connect_prop(mirror_tex, "RGB", unreal.MaterialProperty.MP_EMISSIVE_COLOR)

    unreal.MaterialEditingLibrary.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset("/Game/Materials/M_FormulaMirror")
    return mat


def build_master_track_prop_material(mpc: unreal.MaterialParameterCollection) -> unreal.Material:
    """Generic PBR master material for track props, kerbs, barriers, buildings, grass, gravel, foliage."""
    mat = _create_or_reset_material("M_FormulaTrackProp")
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_DEFAULT_LIT)

    uv = _add_node(mat, unreal.MaterialExpressionTextureCoordinate, -1200, 0)
    uv_scale = _add_scalar_param(mat, "UVScale", 1.0, -1200, 140)
    tiled_uv = _add_node(mat, unreal.MaterialExpressionMultiply, -960, 40)
    _connect(uv, "", tiled_uv, "A")
    _connect(uv_scale, "", tiled_uv, "B")

    tint = _add_vector_param(mat, "TintColor", (0.65, 0.65, 0.65, 1.0), -720, -320)
    use_albedo = _add_scalar_param(mat, "UseAlbedoTex", 0.0, -720, -480)
    albedo_s = _add_tex_param(mat, "AlbedoTex", None, unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, -720, -120)
    _connect(tiled_uv, "", albedo_s, "UVs")

    albedo_mul = _add_node(mat, unreal.MaterialExpressionMultiply, -460, -180)
    _connect(albedo_s, "RGB", albedo_mul, "A")
    _connect(tint, "", albedo_mul, "B")

    albedo_select = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -240, -260)
    _connect(tint, "", albedo_select, "A")
    _connect(albedo_mul, "", albedo_select, "B")
    _connect(use_albedo, "", albedo_select, "Alpha")

    mpc_wet = _add_mpc_param(mat, mpc, "Wetness", -720, 420)
    wet_darken = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -240, -60)
    wet_darken.set_editor_property("const_a", 1.0)
    wet_darken.set_editor_property("const_b", 0.62)
    _connect(mpc_wet, "", wet_darken, "Alpha")

    final_col = _add_node(mat, unreal.MaterialExpressionMultiply, 20, -180)
    _connect(albedo_select, "", final_col, "A")
    _connect(wet_darken, "", final_col, "B")
    _connect_prop(final_col, "", unreal.MaterialProperty.MP_BASE_COLOR)

    base_rough = _add_scalar_param(mat, "BaseRoughness", 0.62, -720, 140)
    wet_rough = _add_node(mat, unreal.MaterialExpressionLinearInterpolate, -240, 180)
    wet_rough.set_editor_property("const_b", 0.18)
    _connect(base_rough, "", wet_rough, "A")
    _connect(mpc_wet, "", wet_rough, "Alpha")
    _connect_prop(wet_rough, "", unreal.MaterialProperty.MP_ROUGHNESS)

    metallic = _add_scalar_param(mat, "Metallic", 0.0, -720, 280)
    _connect_prop(metallic, "", unreal.MaterialProperty.MP_METALLIC)

    unreal.MaterialEditingLibrary.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset("/Game/Materials/M_FormulaTrackProp")
    return mat


def build_master_catch_fence_material(tex_map: Dict[str, unreal.Texture]) -> unreal.Material:
    mat = _create_or_reset_material("M_FormulaCatchFence")
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_MASKED)
    mat.set_editor_property("two_sided", True)
    mat.set_editor_property("opacity_mask_clip_value", 0.45)

    fence_tex = find_texture(tex_map, "fence")
    tint = _add_vector_param(mat, "TintColor", (0.42, 0.44, 0.46, 1.0), -600, -160)
    metallic = _add_scalar_param(mat, "Metallic", 0.85, -600, 40)
    rough = _add_scalar_param(mat, "BaseRoughness", 0.38, -600, 160)

    _connect_prop(tint, "", unreal.MaterialProperty.MP_BASE_COLOR)
    _connect_prop(metallic, "", unreal.MaterialProperty.MP_METALLIC)
    _connect_prop(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)

    if fence_tex is not None:
        s = _add_tex_param(mat, "AlbedoTex", fence_tex, unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, -600, 300)
        _connect_prop(s, "A", unreal.MaterialProperty.MP_OPACITY_MASK)

    unreal.MaterialEditingLibrary.recompile_material(mat)
    unreal.EditorAssetLibrary.save_asset("/Game/Materials/M_FormulaCatchFence")
    return mat


def create_material_instance(
    name: str,
    parent: unreal.MaterialInterface,
    scalars: Optional[Dict[str, float]] = None,
    vectors: Optional[Dict[str, Tuple[float, float, float, float]]] = None,
    textures: Optional[Dict[str, Optional[unreal.Texture]]] = None,
    package_path: str = "/Game/Materials/Instances",
) -> unreal.MaterialInstanceConstant:
    full_path = f"{package_path}/{name}"
    mic = unreal.EditorAssetLibrary.load_asset(full_path)
    if mic is None:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        factory = unreal.MaterialInstanceConstantFactoryNew()
        mic = asset_tools.create_asset(name, package_path, unreal.MaterialInstanceConstant, factory)

    unreal.MaterialEditingLibrary.set_material_instance_parent(mic, parent)

    for k, v in (scalars or {}).items():
        unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mic, k, float(v))
    for k, rgba in (vectors or {}).items():
        unreal.MaterialEditingLibrary.set_material_instance_vector_parameter_value(
            mic, k, unreal.LinearColor(rgba[0], rgba[1], rgba[2], rgba[3])
        )
    for k, tex in (textures or {}).items():
        if tex is not None:
            unreal.MaterialEditingLibrary.set_material_instance_texture_parameter_value(mic, k, tex)

    unreal.MaterialEditingLibrary.update_material_instance(mic)
    unreal.EditorAssetLibrary.save_asset(full_path)
    return mic


def build_all_materials(
    mpc: unreal.MaterialParameterCollection,
    tex_map: Dict[str, unreal.Texture],
) -> Dict[str, unreal.MaterialInterface]:
    m_asphalt = build_master_asphalt_material(mpc, tex_map)
    m_paint = build_master_car_paint_material(tex_map)
    m_carbon = build_master_carbon_material(tex_map)
    m_tire = build_master_tire_material(tex_map)
    m_glass = build_master_glass_material()
    m_emissive = build_master_emissive_material()
    m_mirror = build_master_mirror_material()
    m_prop = build_master_track_prop_material(mpc)
    m_fence = build_master_catch_fence_material(tex_map)

    slot_materials: Dict[str, unreal.MaterialInterface] = {}

    # 8 Car material slots (Configs/coordinate_and_asset_spec.json)
    slot_materials["MAT_CarPaint_Gloss"] = create_material_instance(
        "MI_CarPaint_Gloss", m_paint,
        scalars={"BaseRoughness": 0.16, "Metallic": 0.24, "ClearCoatAmount": 0.90, "ClearCoatRoughness": 0.035},
        vectors={"PrimaryColor": (0.78, 0.08, 0.11, 1.0)},
    )
    slot_materials["MAT_CarPaint_Matte"] = create_material_instance(
        "MI_CarPaint_Matte", m_paint,
        scalars={"BaseRoughness": 0.58, "Metallic": 0.08, "ClearCoatAmount": 0.0, "ClearCoatRoughness": 0.25},
        vectors={"PrimaryColor": (0.10, 0.11, 0.13, 1.0)},
    )
    slot_materials["MAT_CarbonFiber"] = create_material_instance("MI_CarbonFiber", m_carbon)
    slot_materials["MAT_Metal_Dark"] = create_material_instance(
        "MI_Metal_Dark", m_prop,
        scalars={"BaseRoughness": 0.34, "Metallic": 0.92},
        vectors={"TintColor": (0.18, 0.19, 0.21, 1.0)},
    )
    slot_materials["MAT_Rim_Alloy"] = create_material_instance(
        "MI_Rim_Alloy", m_prop,
        scalars={"BaseRoughness": 0.22, "Metallic": 0.96},
        vectors={"TintColor": (0.68, 0.70, 0.73, 1.0)},
    )
    slot_materials["MAT_Rubber_Tire"] = create_material_instance("MI_Rubber_Tire", m_tire)
    slot_materials["MAT_Glass_Visor"] = create_material_instance("MI_Glass_Visor", m_glass)
    slot_materials["MAT_Emissive_RainLight"] = create_material_instance(
        "MI_Emissive_RainLight", m_emissive,
        scalars={"EmissiveIntensity": 4.0},
        vectors={"EmissiveColor": (1.0, 0.05, 0.02, 1.0)},
    )
    slot_materials["MAT_Mirror"] = create_material_instance("MI_MirrorSurface", m_mirror)

    # 18 Track & environment material slots (Configs/coordinate_and_asset_spec.json)
    slot_materials["MAT_Asphalt"] = create_material_instance(
        "MI_Asphalt", m_asphalt,
        scalars={"UVScale": 1.0, "MacroUVScale": 0.06, "RoughnessScale": 1.0},
        textures={
            "AlbedoTex": find_texture(tex_map, "asphalt", "albedo"),
            "ORMTex": find_texture(tex_map, "asphalt", "ue_orm"),
            "NormalTex": find_texture(tex_map, "asphalt", "normal"),
            "MacroTex": find_texture(tex_map, "asphalt", "macro"),
        },
    )

    prop_specs = [
        ("MAT_Kerb_RedWhite",   "MI_Kerb_RedWhite",   ("kerb", "albedo"),      (0.95, 0.95, 0.95, 1.0), 0.55, 0.0),
        ("MAT_Grass",           "MI_Grass",           ("grass", "albedo"),     (0.24, 0.42, 0.16, 1.0), 0.88, 0.0),
        ("MAT_Gravel",          "MI_Gravel",          ("gravel", "albedo"),    (0.56, 0.53, 0.48, 1.0), 0.90, 0.0),
        ("MAT_Concrete_Wall",   "MI_Concrete_Wall",   ("concrete", "albedo"),  (0.60, 0.60, 0.59, 1.0), 0.78, 0.0),
        ("MAT_Metal_Guardrail", "MI_Metal_Guardrail", ("guardrail", "albedo"), (0.55, 0.57, 0.60, 1.0), 0.36, 0.88),
        ("MAT_PitBuilding",     "MI_PitBuilding",     ("pit", "albedo"),       (0.76, 0.78, 0.80, 1.0), 0.46, 0.25),
        ("MAT_Grandstand",      "MI_Grandstand",      ("grandstand", "albedo"),(0.50, 0.52, 0.56, 1.0), 0.58, 0.20),
        ("MAT_Gantry",          "MI_Gantry",          ("gantry", "albedo"),    (0.22, 0.24, 0.27, 1.0), 0.38, 0.78),
        ("MAT_Floodlight",      "MI_Floodlight",      ("floodlight", "albedo"),(0.72, 0.74, 0.76, 1.0), 0.32, 0.85),
        ("MAT_Tree_Bark",       "MI_Tree_Bark",       ("bark", "albedo"),      (0.24, 0.18, 0.12, 1.0), 0.88, 0.0),
        ("MAT_Tree_Foliage",    "MI_Tree_Foliage",    ("foliage", "albedo"),   (0.16, 0.34, 0.13, 1.0), 0.76, 0.0),
        ("MAT_BrakeBoard_50",   "MI_BrakeBoard_50",   ("brake", "50"),         (0.95, 0.95, 0.95, 1.0), 0.42, 0.0),
        ("MAT_BrakeBoard_100",  "MI_BrakeBoard_100",  ("brake", "100"),        (0.95, 0.95, 0.95, 1.0), 0.42, 0.0),
        ("MAT_BrakeBoard_150",  "MI_BrakeBoard_150",  ("brake", "150"),        (0.95, 0.95, 0.95, 1.0), 0.42, 0.0),
        ("MAT_SponsorBoard",    "MI_SponsorBoard",    ("sponsor",),            (0.92, 0.92, 0.94, 1.0), 0.40, 0.05),
        ("MAT_Terrain_Distant", "MI_Terrain_Distant", ("terrain", "albedo"),   (0.32, 0.38, 0.26, 1.0), 0.92, 0.0),
    ]

    for slot_name, mi_name, tex_kws, tint_rgba, rough_val, met_val in prop_specs:
        tex = find_texture(tex_map, *tex_kws)
        slot_materials[slot_name] = create_material_instance(
            mi_name,
            m_prop,
            scalars={
                "BaseRoughness": rough_val,
                "Metallic": met_val,
                "UseAlbedoTex": 1.0 if tex is not None else 0.0,
            },
            vectors={"TintColor": tint_rgba},
            textures={"AlbedoTex": tex} if tex is not None else None,
        )

    slot_materials["MAT_CatchFence"] = create_material_instance("MI_CatchFence", m_fence)
    unreal.log(f"[FormulaSetup] Created {len(slot_materials)} MaterialInstanceConstants for all contract slots.")
    return slot_materials


# =============================================================================
# Stage 5: Mesh Import via UE 5.5+ InterchangeManager (with AssetImportTask fallback)
# =============================================================================

def import_static_mesh(
    src_file: Path,
    dest_folder: str,
    desired_asset_name: str,
    enable_nanite: bool = True,
    slot_materials: Optional[Dict[str, unreal.MaterialInterface]] = None,
) -> Optional[unreal.StaticMesh]:
    if not src_file.is_file():
        unreal.log_warning(f"[FormulaSetup] Mesh source missing: {src_file}")
        return None

    target_asset_path = f"{dest_folder}/{desired_asset_name}"
    imported_mesh: Optional[unreal.StaticMesh] = None

    # Primary path for .glb / .gltf: UE 5.5+ InterchangeManager
    if src_file.suffix.lower() in (".glb", ".gltf"):
        try:
            interchange_mgr = unreal.InterchangeManager.get_interchange_manager_scripted()
            source_data = unreal.InterchangeManager.create_source_data(str(src_file))
            params = unreal.ImportAssetParameters()
            params.set_editor_property("is_automated", True)
            params.set_editor_property("replace_existing", True)
            ok = interchange_mgr.import_asset(dest_folder, source_data, params)
            if ok:
                # Locate imported static mesh by file stem and rename to canonical desired_asset_name
                stem_path = f"{dest_folder}/{sanitize_asset_name(src_file.stem)}"
                loaded = unreal.EditorAssetLibrary.load_asset(stem_path)
                if isinstance(loaded, unreal.StaticMesh):
                    if stem_path != target_asset_path:
                        if unreal.EditorAssetLibrary.does_asset_exist(target_asset_path):
                            unreal.EditorAssetLibrary.delete_asset(target_asset_path)
                        unreal.EditorAssetLibrary.rename_asset(stem_path, target_asset_path)
                    imported_mesh = unreal.EditorAssetLibrary.load_asset(target_asset_path)
        except Exception as exc:
            unreal.log_warning(f"[FormulaSetup] Interchange import fallback triggered for {src_file.name}: {exc}")

    # Fallback path (or .obj / .fbx): AssetImportTask
    if imported_mesh is None:
        task = unreal.AssetImportTask()
        task.filename = str(src_file)
        task.destination_path = dest_folder
        task.destination_name = desired_asset_name
        task.replace_existing = True
        task.automated = True
        task.save = False
        options = unreal.FbxImportUI()
        options.import_mesh = True
        options.import_materials = False
        options.import_textures = False
        options.static_mesh_import_data.combine_meshes = True
        options.static_mesh_import_data.auto_generate_collision = False
        task.options = options
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
        imported_mesh = unreal.EditorAssetLibrary.load_asset(target_asset_path)

    if not isinstance(imported_mesh, unreal.StaticMesh):
        unreal.log_warning(f"[FormulaSetup] Could not resolve StaticMesh after importing {src_file}")
        return None

    # Configure Nanite settings cleanly (UE 5.5-5.7)
    try:
        nanite_settings = imported_mesh.get_editor_property("nanite_settings")
        nanite_settings.set_editor_property("enabled", bool(enable_nanite))
        if hasattr(nanite_settings, "fallback_relative_error"):
            nanite_settings.set_editor_property("fallback_relative_error", 0.01)
        imported_mesh.set_editor_property("nanite_settings", nanite_settings)
    except Exception as exc:
        unreal.log_warning(f"[FormulaSetup] Nanite settings skipped on {target_asset_path}: {exc}")

    # Bind contract material slots cleanly by name
    if slot_materials:
        bind_mesh_materials_by_slot_name(imported_mesh, slot_materials)

    unreal.EditorAssetLibrary.save_asset(target_asset_path)
    return imported_mesh


def bind_mesh_materials_by_slot_name(
    mesh: unreal.StaticMesh,
    slot_materials: Dict[str, unreal.MaterialInterface],
) -> None:
    try:
        static_mats = mesh.get_editor_property("static_materials")
        updated = False
        for idx, sm in enumerate(static_mats):
            slot_name = str(sm.material_slot_name)
            matched = slot_materials.get(slot_name)
            if matched is None:
                # Case-insensitive / substring fallback match
                lower_slot = slot_name.lower()
                for key, mat in slot_materials.items():
                    if key.lower() == lower_slot or key.lower() in lower_slot:
                        matched = mat
                        break
            if matched is not None:
                mesh.set_material(idx, matched)
                updated = True
        if updated:
            mesh.post_edit_change()
    except Exception as exc:
        unreal.log_warning(f"[FormulaSetup] Material slot binding warning on {mesh.get_name()}: {exc}")


def attach_custom_lods(
    base_mesh: Optional[unreal.StaticMesh],
    lod_files: List[Optional[Path]],
    screen_sizes: List[float],
) -> None:
    if base_mesh is None:
        return
    try:
        sm_sub = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
        for lod_idx, lod_path in enumerate(lod_files, start=1):
            if lod_path is not None and lod_path.is_file():
                sm_sub.import_lod(base_mesh, lod_idx, str(lod_path))
        if screen_sizes:
            base_mesh.set_editor_property("auto_compute_lod_screen_size", False)
            sm_sub.set_lod_screen_sizes(base_mesh, screen_sizes[: len(lod_files) + 1])
        unreal.EditorAssetLibrary.save_asset(base_mesh.get_path_name())
    except Exception as exc:
        unreal.log_warning(f"[FormulaSetup] Custom LOD setup warning on {base_mesh.get_name()}: {exc}")


def import_car_assets(
    repo_root: Path,
    asset_spec: Dict[str, Any],
    slot_materials: Dict[str, unreal.MaterialInterface],
) -> Dict[str, Optional[unreal.StaticMesh]]:
    car_files = asset_spec.get("formula_car_spec", {}).get("asset_files", {})
    lod_targets = asset_spec.get("formula_car_spec", {}).get("lod_targets", {})
    # UE5 LOD screen sizes: LOD0 active down to 0.35, LOD1 down to 0.12, LOD2 down to 0.02
    # Matches Unity LODGroup transitions in Configs/coordinate_and_asset_spec.json 1:1.
    screen_sizes = [
        1.0,
        float(lod_targets.get("LOD0", {}).get("screen_height_threshold", 0.35)),
        float(lod_targets.get("LOD1", {}).get("screen_height_threshold", 0.12)),
    ]

    result: Dict[str, Optional[unreal.StaticMesh]] = {}

    # Car Body (LOD0 + LOD1 + LOD2, Nanite enabled for Quality/Ultra, LOD fallback for Balanced/Perf/no_nanite_vsm)
    body_lod0 = resolve_mesh_source_file(repo_root, car_files.get("body_lod0_glb", car_files.get("body_lod0", "")))
    if body_lod0:
        body_mesh = import_static_mesh(body_lod0, "/Game/Cars", "SM_FormulaCar_Body", True, slot_materials)
        body_lod1 = resolve_mesh_source_file(repo_root, car_files.get("body_lod1_glb", car_files.get("body_lod1", "")))
        body_lod2 = resolve_mesh_source_file(repo_root, car_files.get("body_lod2_glb", car_files.get("body_lod2", "")))
        attach_custom_lods(body_mesh, [body_lod1, body_lod2], screen_sizes)
        result["body"] = body_mesh

    # Front Wheel (LOD0 + LOD1 + LOD2)
    wf_lod0 = resolve_mesh_source_file(repo_root, car_files.get("wheel_front_lod0_glb", car_files.get("wheel_front_lod0", "")))
    if wf_lod0:
        wf_mesh = import_static_mesh(wf_lod0, "/Game/Cars", "SM_FormulaWheel_Front", True, slot_materials)
        wf_lod1 = resolve_mesh_source_file(repo_root, car_files.get("wheel_front_lod1", ""))
        wf_lod2 = resolve_mesh_source_file(repo_root, car_files.get("wheel_front_lod2", ""))
        attach_custom_lods(wf_mesh, [wf_lod1, wf_lod2], screen_sizes)
        result["wheel_front"] = wf_mesh

    # Rear Wheel (LOD0 + LOD1 + LOD2)
    wr_lod0 = resolve_mesh_source_file(repo_root, car_files.get("wheel_rear_lod0_glb", car_files.get("wheel_rear_lod0", "")))
    if wr_lod0:
        wr_mesh = import_static_mesh(wr_lod0, "/Game/Cars", "SM_FormulaWheel_Rear", True, slot_materials)
        wr_lod1 = resolve_mesh_source_file(repo_root, car_files.get("wheel_rear_lod1", ""))
        wr_lod2 = resolve_mesh_source_file(repo_root, car_files.get("wheel_rear_lod2", ""))
        attach_custom_lods(wr_mesh, [wr_lod1, wr_lod2], screen_sizes)
        result["wheel_rear"] = wr_mesh

    # Steering Wheel
    sw_src = resolve_mesh_source_file(repo_root, car_files.get("steering_wheel_glb", car_files.get("steering_wheel", "")))
    if sw_src:
        result["steering_wheel"] = import_static_mesh(sw_src, "/Game/Cars", "SM_FormulaSteeringWheel", False, slot_materials)

    unreal.log(f"[FormulaSetup] Imported car meshes: {list(result.keys())}")
    return result


# =============================================================================
# Stage 6: Assemble /Game/Maps/FormulaCircuit.umap
# =============================================================================

def spawn_hism_actor(
    actor_sub: Any,
    label: str,
    mesh: unreal.StaticMesh,
    transforms: List[unreal.Transform],
    tags: List[str],
    cast_shadow: bool = True,
) -> Optional[unreal.Actor]:
    if not transforms:
        return None

    # Prefer our native C++ AFormulaInstancedPropActor so HISM serializes cleanly into .umap
    hism_actor_cls = unreal.load_class(None, "/Script/FormulaBenchmark.FormulaInstancedPropActor")
    if hism_actor_cls is not None:
        actor = actor_sub.spawn_actor_from_class(hism_actor_cls, unreal.Vector(0.0, 0.0, 0.0))
        if actor is None:
            return None
        actor.set_actor_label(label)
        actor.tags = [unreal.Name(t) for t in tags]
        hism = actor.get_editor_property("hism_component")
    else:
        actor = actor_sub.spawn_actor_from_class(unreal.Actor, unreal.Vector(0.0, 0.0, 0.0))
        if actor is None:
            return None
        actor.set_actor_label(label)
        actor.tags = [unreal.Name(t) for t in tags]
        hism = unreal.HierarchicalInstancedStaticMeshComponent(actor, name=f"HISM_{label}")
        actor.add_instance_component(hism)
        hism.register_component()
        actor.set_editor_property("root_component", hism)

    hism.set_static_mesh(mesh)
    hism.set_editor_property("cast_shadow", cast_shadow)
    hism.set_editor_property("mobility", unreal.ComponentMobility.STATIC)
    hism.add_instances(transforms, False)
    return actor


def assemble_formula_circuit_level(
    repo_root: Path,
    circuit_data: Dict[str, Any],
    weather_presets: Dict[str, Any],
    slot_materials: Dict[str, unreal.MaterialInterface],
) -> None:
    map_path = "/Game/Maps/FormulaCircuit"
    level_sub = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actor_sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

    # Create standard non-World-Partition level so Lightmass baked fallback is never blocked
    level_sub.new_level(map_path)

    # Configure WorldSettings: enable static lighting fallback + set FormulaBenchmarkGameMode
    editor_sub = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
    world = editor_sub.get_editor_world() if editor_sub is not None else None
    if world is not None:
        ws = world.get_world_settings()
        if ws is not None:
            ws.set_editor_property("force_no_precomputed_lighting", False)
            gm_cls = unreal.load_class(None, "/Script/FormulaBenchmark.FormulaBenchmarkGameMode")
            if gm_cls is not None:
                ws.set_editor_property("default_game_mode", gm_cls)

    mesh_cache: Dict[str, Optional[unreal.StaticMesh]] = {}

    def get_or_import_mesh(rel_path: str, dest_folder: str, enable_nanite: bool = True) -> Optional[unreal.StaticMesh]:
        if not rel_path:
            return None
        if rel_path in mesh_cache:
            return mesh_cache[rel_path]
        src = resolve_mesh_source_file(repo_root, rel_path)
        if src is None:
            mesh_cache[rel_path] = None
            return None
        asset_name = "SM_" + sanitize_asset_name(src.stem)
        mesh = import_static_mesh(src, dest_folder, asset_name, enable_nanite, slot_materials)
        mesh_cache[rel_path] = mesh
        return mesh

    # 1. Import & Place 6 Track Sectors (S0..S5)
    for sec in circuit_data.get("sectors", []):
        sec_id = int(sec.get("id", 0))
        sec_tag = f"Sector_{sec_id}"
        for part_key, nanite_on in (
            ("asphalt_mesh", True),
            ("kerbs_mesh", True),
            ("runoff_mesh", True),
            ("barriers_mesh", False),  # Barriers may contain masked catch-fence slots
        ):
            rel_mesh = sec.get(part_key, "")
            mesh = get_or_import_mesh(rel_mesh, "/Game/Tracks", nanite_on)
            if mesh is None:
                continue
            sm_actor = actor_sub.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(0.0, 0.0, 0.0))
            if sm_actor:
                sm_actor.set_actor_label(f"Track_S{sec_id}_{part_key.replace('_mesh', '')}")
                sm_actor.tags = [unreal.Name(sec_tag)]
                sm_actor.static_mesh_component.set_static_mesh(mesh)
                sm_actor.static_mesh_component.set_mobility(unreal.ComponentMobility.STATIC)

    # 2. Place Trackside Props & Structures
    props = circuit_data.get("props", {})

    # Large hero structures (Pit Buildings, Grandstands, Gantries)
    for category, tag_prefix in (("pit_buildings", "Sector_"), ("grandstands", "Sector_"), ("gantries", "SectorProp_")):
        for idx, item in enumerate(props.get(category, [])):
            mesh = get_or_import_mesh(item.get("mesh", ""), "/Game/Environment", True)
            if mesh is None:
                continue
            pos_ue = canonical_pos_to_ue(item.get("pos", [0.0, 0.0, 0.0]))
            rot_ue = unreal.Rotator(roll=0.0, pitch=0.0, yaw=float(item.get("yaw_deg", 0.0)))
            scale_ue = canonical_scale_to_ue(item.get("scale", [1.0, 1.0, 1.0]))
            sec_id = int(item.get("sector_id", 0))
            sm_actor = actor_sub.spawn_actor_from_class(unreal.StaticMeshActor, pos_ue, rot_ue)
            if sm_actor:
                sm_actor.set_actor_scale3d(scale_ue)
                sm_actor.set_actor_label(f"{category}_{idx}_S{sec_id}")
                sm_actor.tags = [unreal.Name(f"{tag_prefix}{sec_id}")]
                sm_actor.static_mesh_component.set_static_mesh(mesh)
                sm_actor.static_mesh_component.set_mobility(unreal.ComponentMobility.STATIC)

    # Floodlight Towers + Tagged SpotLights for Night Race
    for idx, item in enumerate(props.get("floodlights", [])):
        sec_id = int(item.get("sector_id", 0))
        mesh = get_or_import_mesh(item.get("mesh", ""), "/Game/Environment", True)
        if mesh is not None:
            pos_ue = canonical_pos_to_ue(item.get("pos", [0.0, 0.0, 0.0]))
            rot_ue = unreal.Rotator(roll=0.0, pitch=0.0, yaw=float(item.get("yaw_deg", 0.0)))
            sm_actor = actor_sub.spawn_actor_from_class(unreal.StaticMeshActor, pos_ue, rot_ue)
            if sm_actor:
                sm_actor.set_actor_label(f"FloodlightTower_{idx}_S{sec_id}")
                sm_actor.tags = [unreal.Name(f"SectorProp_{sec_id}")]
                sm_actor.static_mesh_component.set_static_mesh(mesh)
                sm_actor.static_mesh_component.set_mobility(unreal.ComponentMobility.STATIC)

        light_pos = canonical_pos_to_ue(item.get("light_pos", item.get("pos", [0.0, 15.0, 0.0])))
        light_dir = canonical_dir_to_ue(item.get("light_dir", [0.0, -0.8, 0.6]))
        spot = actor_sub.spawn_actor_from_class(unreal.SpotLight, light_pos, dir_to_rotator(light_dir))
        if spot:
            spot.set_actor_label(f"TrackFloodlight_{idx}_S{sec_id}")
            spot.tags = [unreal.Name("FormulaFloodlight"), unreal.Name(f"SectorProp_{sec_id}")]
            spot_comp = spot.spot_light_component
            spot_comp.set_mobility(unreal.ComponentMobility.MOVABLE)
            spot_comp.set_intensity_units(unreal.LightUnits.LUMENS)
            spot_comp.set_intensity(180000.0)
            spot_comp.set_editor_property("use_temperature", True)
            spot_comp.set_temperature(5600.0)
            spot_comp.set_attenuation_radius(6500.0)
            spot_comp.set_outer_cone_angle(39.0)
            spot_comp.set_inner_cone_angle(26.0)
            spot_comp.set_visibility(False)
            spot.set_actor_hidden_in_game(True)

    # HISM-Batched Trees (grouped by variant + sector_id for mileage streaming & per-cluster LOD)
    tree_batches: Dict[Tuple[str, int], Tuple[unreal.StaticMesh, List[unreal.Transform]]] = {}
    for item in props.get("trees", []):
        variant = str(item.get("variant", "conifer"))
        sec_id = int(item.get("sector_id", 0))
        mesh_rel = item.get("mesh_lod0", "")
        mesh = get_or_import_mesh(mesh_rel, "/Game/Environment", False)
        if mesh is None:
            continue
        # Attach tree LOD1 & LOD2 once per mesh
        if not getattr(mesh, "_formula_lods_attached", False):
            l1 = resolve_mesh_source_file(repo_root, item.get("mesh_lod1", ""))
            l2 = resolve_mesh_source_file(repo_root, item.get("mesh_lod2", ""))
            attach_custom_lods(mesh, [l1, l2], [1.0, 0.40, 0.15])
            setattr(mesh, "_formula_lods_attached", True)

        tf = unreal.Transform(
            location=canonical_pos_to_ue(item.get("pos", [0.0, 0.0, 0.0])),
            rotation=unreal.Rotator(roll=0.0, pitch=0.0, yaw=float(item.get("yaw_deg", 0.0))),
            scale=canonical_scale_to_ue(item.get("scale", 1.0)),
        )
        key = (variant, sec_id)
        if key not in tree_batches:
            tree_batches[key] = (mesh, [])
        tree_batches[key][1].append(tf)

    for (variant, sec_id), (mesh, tfs) in tree_batches.items():
        spawn_hism_actor(actor_sub, f"HISM_Trees_{variant}_S{sec_id}", mesh, tfs, [f"SectorProp_{sec_id}"], True)

    # HISM-Batched Brake Boards & Sponsor Billboards
    for prop_key, label_prefix in (("brake_boards", "HISM_BrakeBoards"), ("billboards", "HISM_Billboards")):
        batches: Dict[Tuple[str, int], Tuple[unreal.StaticMesh, List[unreal.Transform]]] = {}
        for item in props.get(prop_key, []):
            mesh_rel = item.get("mesh", "")
            sec_id = int(item.get("sector_id", 0))
            mesh = get_or_import_mesh(mesh_rel, "/Game/Environment", True)
            if mesh is None:
                continue
            tf = unreal.Transform(
                location=canonical_pos_to_ue(item.get("pos", [0.0, 0.0, 0.0])),
                rotation=unreal.Rotator(roll=0.0, pitch=0.0, yaw=float(item.get("yaw_deg", 0.0))),
                scale=unreal.Vector(1.0, 1.0, 1.0),
            )
            key = (mesh.get_name(), sec_id)
            if key not in batches:
                batches[key] = (mesh, [])
            batches[key][1].append(tf)
        for (mname, sec_id), (mesh, tfs) in batches.items():
            spawn_hism_actor(actor_sub, f"{label_prefix}_{mname}_S{sec_id}", mesh, tfs, [f"SectorProp_{sec_id}"], True)

    # Optional Distant Terrain horizon mesh (never mileage-culled)
    distant_candidates = [
        circuit_data.get("distant_terrain_mesh", ""),
        "SharedAssets/Tracks/track_distant_terrain.glb",
        "SharedAssets/Tracks/track_distant_terrain.obj",
        "SharedAssets/Environment/distant_terrain.obj",
        "SharedAssets/Tracks/distant_terrain.glb",
        "SharedAssets/Tracks/distant_terrain.obj",
    ]
    for cand in distant_candidates:
        if not cand:
            continue
        terrain_mesh = get_or_import_mesh(cand, "/Game/Environment", True)
        if terrain_mesh is not None:
            t_actor = actor_sub.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(0.0, 0.0, 0.0))
            if t_actor:
                t_actor.set_actor_label("Track_DistantTerrain")
                t_actor.static_mesh_component.set_static_mesh(terrain_mesh)
                t_actor.static_mesh_component.set_mobility(unreal.ComponentMobility.STATIC)
            break

    # 3. Reflection Captures along Track Spline (for Balanced / SSR+Captures & Lumen ablation fallbacks)
    for idx, probe in enumerate(props.get("reflection_probes", [])):
        pos_ue = canonical_pos_to_ue(probe.get("pos", [0.0, 3.0, 0.0]))
        cap = actor_sub.spawn_actor_from_class(unreal.SphereReflectionCapture, pos_ue)
        if cap:
            cap.set_actor_label(f"ReflectionCapture_{probe.get('id', idx)}")
            box_size = probe.get("box_size", [80.0, 20.0, 80.0])
            radius_cm = max(float(box_size[0]), float(box_size[2])) * 100.0
            try:
                cap.capture_component.set_editor_property("influence_radius", max(radius_cm, 4000.0))
            except Exception:
                pass

    # 4. Physical Sky, Atmosphere, Volumetric Clouds, Height Fog, Sun, SkyLight, and Unbound PostProcessVolume
    noon = weather_presets.get("presets", {}).get("sunny_noon", {})
    sun_rot = compute_sun_rotator(noon.get("sun_elevation_deg", 58.0), noon.get("sun_azimuth_deg", 145.0))

    sun = actor_sub.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0.0, 0.0, 5000.0), sun_rot)
    if sun:
        sun.set_actor_label("SunDirectionalLight")
        dlc = sun.light_component
        dlc.set_mobility(unreal.ComponentMobility.MOVABLE)
        _safe_set_prop(dlc, "used_as_atmosphere_sun_light", True)
        dlc.set_intensity(float(noon.get("sun_intensity_lux", 95000.0)))
        _safe_set_prop(dlc, "use_temperature", True)
        dlc.set_temperature(float(noon.get("sun_color_kelvin", 5800.0)))

    sky_atmo = actor_sub.spawn_actor_from_class(unreal.SkyAtmosphere, unreal.Vector(0.0, 0.0, 0.0))
    if sky_atmo:
        sky_atmo.set_actor_label("SkyAtmosphere")

    vol_cloud = actor_sub.spawn_actor_from_class(unreal.VolumetricCloud, unreal.Vector(0.0, 0.0, 0.0))
    if vol_cloud:
        vol_cloud.set_actor_label("VolumetricCloud")

    fog = actor_sub.spawn_actor_from_class(unreal.ExponentialHeightFog, unreal.Vector(0.0, 0.0, 0.0))
    if fog:
        fog.set_actor_label("ExponentialHeightFog")
        fc = fog.component
        fc.set_fog_density(0.0045)
        _safe_set_prop(fc, "enable_volumetric_fog", True)

    skylight = actor_sub.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0.0, 0.0, 1500.0))
    if skylight:
        skylight.set_actor_label("SkyLight")
        slc = skylight.light_component
        slc.set_mobility(unreal.ComponentMobility.MOVABLE)
        _safe_set_prop(slc, "real_time_capture", True)
        slc.set_intensity(float(noon.get("sky_intensity_multiplier", 1.0)))

    ppv = actor_sub.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0.0, 0.0, 0.0))
    if ppv:
        ppv.set_actor_label("GlobalPostProcessVolume")
        _safe_set_prop(ppv, "unbound", True)

    # 5. Spawn C++ Benchmark Runtime Manager Actors
    cpp_managers = [
        ("/Script/FormulaBenchmark.FormulaTrackManager",       "FormulaTrackManager"),
        ("/Script/FormulaBenchmark.FormulaEnvironmentManager", "FormulaEnvironmentManager"),
        ("/Script/FormulaBenchmark.FormulaRaceManager",        "FormulaRaceManager"),
        ("/Script/FormulaBenchmark.FormulaCameraRig",          "FormulaCameraRig"),
    ]
    for class_path, label in cpp_managers:
        cls = unreal.load_class(None, class_path)
        if cls is not None:
            mgr_actor = actor_sub.spawn_actor_from_class(cls, unreal.Vector(0.0, 0.0, 0.0))
            if mgr_actor:
                mgr_actor.set_actor_label(label)
        else:
            unreal.log_warning(f"[FormulaSetup] C++ class not loaded (compile C++ module first): {class_path}")

    # Save level & all modified content packages
    level_sub.save_current_level()
    unreal.EditorAssetLibrary.save_directory("/Game", only_if_is_dirty=True, recursive=True)
    unreal.log(f"[FormulaSetup] Successfully assembled and saved {map_path}.umap!")


# =============================================================================
# Main Headless Entry Point
# =============================================================================

def main() -> None:
    unreal.log("=================================================================")
    unreal.log(" Formula-Racing-Benchmark — UE5 Headless Project Setup Starting  ")
    unreal.log("=================================================================")

    project_dir, repo_root = get_project_and_repo_roots()
    unreal.log(f"[FormulaSetup] ProjectDir : {project_dir}")
    unreal.log(f"[FormulaSetup] RepoRoot   : {repo_root}")

    stage_benchmark_json_data(project_dir, repo_root)

    asset_spec = load_json_file(repo_root / "Configs" / "coordinate_and_asset_spec.json")
    weather_presets = load_json_file(repo_root / "Configs" / "weather_presets.json")
    circuit_data = load_json_file(repo_root / "SharedAssets" / "Tracks" / "circuit_data.json")

    mpc = create_or_update_weather_mpc()
    tex_map = import_shared_textures(repo_root)
    slot_materials = build_all_materials(mpc, tex_map)
    import_car_assets(repo_root, asset_spec, slot_materials)
    assemble_formula_circuit_level(repo_root, circuit_data, weather_presets, slot_materials)

    unreal.log("=================================================================")
    unreal.log(" Formula-Racing-Benchmark — UE5 Headless Setup Complete!         ")
    unreal.log("=================================================================")


if __name__ == "__main__":
    main()
