"""
Shared Mesh Builder, OBJ+MTL / glTF 2.0 (.glb) Exporter, and Round-Trip Validator.

Coordinate Contract (Configs/coordinate_and_asset_spec.json):
- Authoring frame (canonical_json_frame): Left-Handed, +Y up, +Z forward, +X right, meters.
- Exported mesh frame (shared_mesh_obj_gltf_frame): Right-Handed glTF 2.0 Section 3.4,
  +Y up, +Z forward, -X right, meters.
- Conversion on export: x_mesh = -x_canon, y_mesh = y_canon, z_mesh = z_canon,
  and triangle winding (i0, i1, i2) -> (i0, i2, i1) so outward normals remain outward
  in right-handed CCW convention (glTF/UE5 Interchange) and flip cleanly into Unity LH CW
  via Unity's native OBJ importer.
- UV convention: authored bottom-up (v=0 bottom, v=1 top, OpenGL/OBJ/Unity).
  On glTF 2.0 (.glb) export, v_gltf = 1.0 - v_obj so top-left origin images stay right-side-up.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import struct
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np


@dataclass(frozen=True)
class MaterialSpec:
    name: str
    base_color: Tuple[float, float, float, float]
    metallic: float = 0.0
    roughness: float = 0.5
    emissive: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    alpha_mode: str = "OPAQUE"  # OPAQUE, MASK, BLEND
    alpha_cutoff: float = 0.5
    double_sided: bool = False
    albedo_tex: Optional[str] = None
    normal_tex: Optional[str] = None
    roughness_tex: Optional[str] = None
    metallic_tex: Optional[str] = None
    alpha_tex: Optional[str] = None
    emissive_tex: Optional[str] = None


MATERIAL_CATALOG: Dict[str, MaterialSpec] = {
    # Car material slots (exact names from Configs/coordinate_and_asset_spec.json)
    "MAT_CarPaint_Gloss": MaterialSpec(
        "MAT_CarPaint_Gloss", (0.78, 0.08, 0.11, 1.0), metallic=0.25, roughness=0.14
    ),
    "MAT_CarPaint_Matte": MaterialSpec(
        "MAT_CarPaint_Matte", (0.10, 0.11, 0.13, 1.0), metallic=0.05, roughness=0.58
    ),
    "MAT_CarbonFiber": MaterialSpec(
        "MAT_CarbonFiber",
        (0.11, 0.115, 0.125, 1.0),
        metallic=0.08,
        roughness=0.34,
        albedo_tex="../Textures/carbon_albedo.png",
        normal_tex="../Textures/carbon_normal.png",
        roughness_tex="../Textures/carbon_roughness.png",
    ),
    "MAT_Metal_Dark": MaterialSpec(
        "MAT_Metal_Dark", (0.20, 0.21, 0.23, 1.0), metallic=0.88, roughness=0.32
    ),
    "MAT_Rim_Alloy": MaterialSpec(
        "MAT_Rim_Alloy", (0.62, 0.64, 0.68, 1.0), metallic=0.92, roughness=0.22
    ),
    "MAT_Rubber_Tire": MaterialSpec(
        "MAT_Rubber_Tire",
        (0.08, 0.08, 0.085, 1.0),
        metallic=0.0,
        roughness=0.68,
        albedo_tex="../Textures/tire_albedo.png",
        normal_tex="../Textures/tire_normal.png",
        roughness_tex="../Textures/tire_roughness.png",
    ),
    "MAT_Glass_Visor": MaterialSpec(
        "MAT_Glass_Visor",
        (0.05, 0.08, 0.12, 0.88),
        metallic=0.15,
        roughness=0.06,
        alpha_mode="OPAQUE",
    ),
    "MAT_Emissive_RainLight": MaterialSpec(
        "MAT_Emissive_RainLight",
        (0.95, 0.06, 0.04, 1.0),
        metallic=0.0,
        roughness=0.20,
        emissive=(1.0, 0.08, 0.04),
    ),
    # Track & Environment material slots (exact names from Configs/coordinate_and_asset_spec.json)
    "MAT_Asphalt": MaterialSpec(
        "MAT_Asphalt",
        (0.24, 0.24, 0.25, 1.0),
        metallic=0.0,
        roughness=0.78,
        albedo_tex="../Textures/asphalt_albedo.png",
        normal_tex="../Textures/asphalt_normal.png",
        roughness_tex="../Textures/asphalt_roughness.png",
    ),
    "MAT_Kerb_RedWhite": MaterialSpec(
        "MAT_Kerb_RedWhite",
        (0.85, 0.85, 0.85, 1.0),
        metallic=0.0,
        roughness=0.65,
        albedo_tex="../Textures/kerb_albedo.png",
        normal_tex="../Textures/kerb_normal.png",
        roughness_tex="../Textures/kerb_roughness.png",
    ),
    "MAT_Grass": MaterialSpec(
        "MAT_Grass",
        (0.26, 0.38, 0.17, 1.0),
        metallic=0.0,
        roughness=0.88,
        albedo_tex="../Textures/grass_albedo.png",
        normal_tex="../Textures/grass_normal.png",
        roughness_tex="../Textures/grass_roughness.png",
    ),
    "MAT_Gravel": MaterialSpec(
        "MAT_Gravel",
        (0.55, 0.52, 0.47, 1.0),
        metallic=0.0,
        roughness=0.92,
        albedo_tex="../Textures/gravel_albedo.png",
        normal_tex="../Textures/gravel_normal.png",
        roughness_tex="../Textures/gravel_roughness.png",
    ),
    "MAT_Concrete_Wall": MaterialSpec(
        "MAT_Concrete_Wall",
        (0.60, 0.60, 0.58, 1.0),
        metallic=0.0,
        roughness=0.82,
        albedo_tex="../Textures/concrete_wall_albedo.png",
        normal_tex="../Textures/concrete_wall_normal.png",
        roughness_tex="../Textures/concrete_wall_roughness.png",
    ),
    "MAT_Metal_Guardrail": MaterialSpec(
        "MAT_Metal_Guardrail",
        (0.66, 0.68, 0.70, 1.0),
        metallic=0.82,
        roughness=0.42,
        albedo_tex="../Textures/guardrail_albedo.png",
        normal_tex="../Textures/guardrail_normal.png",
        roughness_tex="../Textures/guardrail_roughness.png",
        metallic_tex="../Textures/guardrail_metallic.png",
    ),
    "MAT_CatchFence": MaterialSpec(
        "MAT_CatchFence",
        (0.55, 0.57, 0.60, 1.0),
        metallic=0.65,
        roughness=0.45,
        alpha_mode="MASK",
        alpha_cutoff=0.4,
        double_sided=True,
        albedo_tex="../Textures/catchfence_albedo.png",
        alpha_tex="../Textures/catchfence_alpha.png",
    ),
    "MAT_PitBuilding": MaterialSpec(
        "MAT_PitBuilding",
        (0.75, 0.77, 0.80, 1.0),
        metallic=0.25,
        roughness=0.48,
        albedo_tex="../Textures/pit_building_albedo.png",
        normal_tex="../Textures/pit_building_normal.png",
        roughness_tex="../Textures/pit_building_roughness.png",
        emissive_tex="../Textures/pit_building_emissive.png",
    ),
    "MAT_Grandstand": MaterialSpec(
        "MAT_Grandstand",
        (0.54, 0.56, 0.60, 1.0),
        metallic=0.20,
        roughness=0.62,
        albedo_tex="../Textures/concrete_wall_albedo.png",
        normal_tex="../Textures/concrete_wall_normal.png",
        roughness_tex="../Textures/concrete_wall_roughness.png",
    ),
    "MAT_Gantry": MaterialSpec(
        "MAT_Gantry", (0.28, 0.30, 0.34, 1.0), metallic=0.78, roughness=0.38
    ),
    "MAT_Floodlight": MaterialSpec(
        "MAT_Floodlight", (0.48, 0.50, 0.54, 1.0), metallic=0.80, roughness=0.36
    ),
    "MAT_Tree_Bark": MaterialSpec(
        "MAT_Tree_Bark", (0.26, 0.20, 0.15, 1.0), metallic=0.0, roughness=0.90
    ),
    "MAT_Tree_Foliage": MaterialSpec(
        "MAT_Tree_Foliage",
        (0.24, 0.39, 0.18, 1.0),
        metallic=0.0,
        roughness=0.72,
        alpha_mode="MASK",
        alpha_cutoff=0.45,
        double_sided=True,
        albedo_tex="../Textures/foliage_albedo.png",
        alpha_tex="../Textures/foliage_alpha.png",
    ),
    "MAT_BrakeBoard_50": MaterialSpec(
        "MAT_BrakeBoard_50",
        (1.0, 1.0, 1.0, 1.0),
        metallic=0.0,
        roughness=0.45,
        albedo_tex="../Textures/brake_board_50.png",
    ),
    "MAT_BrakeBoard_100": MaterialSpec(
        "MAT_BrakeBoard_100",
        (1.0, 1.0, 1.0, 1.0),
        metallic=0.0,
        roughness=0.45,
        albedo_tex="../Textures/brake_board_100.png",
    ),
    "MAT_BrakeBoard_150": MaterialSpec(
        "MAT_BrakeBoard_150",
        (1.0, 1.0, 1.0, 1.0),
        metallic=0.0,
        roughness=0.45,
        albedo_tex="../Textures/brake_board_150.png",
    ),
    "MAT_SponsorBoard": MaterialSpec(
        "MAT_SponsorBoard",
        (1.0, 1.0, 1.0, 1.0),
        metallic=0.05,
        roughness=0.42,
        albedo_tex="../Textures/sponsor_atlas.png",
    ),
    "MAT_Terrain_Distant": MaterialSpec(
        "MAT_Terrain_Distant",
        (0.28, 0.36, 0.21, 1.0),
        metallic=0.0,
        roughness=0.92,
        albedo_tex="../Textures/grass_albedo.png",
        normal_tex="../Textures/grass_normal.png",
        roughness_tex="../Textures/grass_roughness.png",
    ),
}


def _safe_normalize(vecs: np.ndarray, fallback: Tuple[float, float, float] = (0.0, 1.0, 0.0)) -> np.ndarray:
    norms = np.linalg.norm(vecs, axis=-1, keepdims=True)
    out = np.empty_like(vecs, dtype=np.float64)
    mask = norms[..., 0] > 1e-12
    out[mask] = vecs[mask] / norms[mask]
    out[~mask] = np.array(fallback, dtype=np.float64)
    return out


def compute_vertex_normals(positions: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    """Compute area-weighted smooth vertex normals using standard cross product (v1-v0)x(v2-v0)."""
    n_verts = len(positions)
    accum = np.zeros((n_verts, 3), dtype=np.float64)
    if len(triangles) == 0:
        return np.tile(np.array([0.0, 1.0, 0.0]), (n_verts, 1))
    p0 = positions[triangles[:, 0]]
    p1 = positions[triangles[:, 1]]
    p2 = positions[triangles[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    np.add.at(accum, triangles[:, 0], fn)
    np.add.at(accum, triangles[:, 1], fn)
    np.add.at(accum, triangles[:, 2], fn)
    return _safe_normalize(accum)


def signed_volume(positions: np.ndarray, triangles: np.ndarray) -> float:
    """Compute signed volume of a closed triangle mesh. Positive => outward normals."""
    if len(triangles) == 0:
        return 0.0
    v0 = positions[triangles[:, 0]]
    v1 = positions[triangles[:, 1]]
    v2 = positions[triangles[:, 2]]
    return float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)


class _SubMeshPart:
    """Stores a single authored surface piece in canonical LH coordinates."""

    __slots__ = ("material", "positions", "normals", "uvs", "colors", "triangles")

    def __init__(
        self,
        material: str,
        positions: np.ndarray,
        normals: np.ndarray,
        uvs: np.ndarray,
        colors: Optional[np.ndarray],
        triangles: np.ndarray,
    ):
        self.material = material
        self.positions = np.asarray(positions, dtype=np.float64)
        self.normals = np.asarray(normals, dtype=np.float64)
        self.uvs = np.asarray(uvs, dtype=np.float64)
        if colors is None:
            self.colors = np.ones((len(self.positions), 4), dtype=np.float64)
        else:
            c = np.asarray(colors, dtype=np.float64)
            if c.shape[1] == 3:
                c = np.concatenate([c, np.ones((len(c), 1), dtype=np.float64)], axis=1)
            self.colors = np.clip(c, 0.0, 1.0)
        self.triangles = np.asarray(triangles, dtype=np.int32)


class MeshBuilder:
    """
    Procedural mesh builder authoring in canonical Left-Handed (+X right, +Y up, +Z forward, meters)
    where standard mathematical cross product (v1-v0)x(v2-v0) points OUTWARD.
    Automatically converts to Right-Handed glTF/OBJ coordinates on export.
    """

    def __init__(self, name: str, has_vertex_colors: bool = False):
        self.name = name
        self.has_vertex_colors = has_vertex_colors
        self._parts: List[_SubMeshPart] = []

    def add_raw(
        self,
        positions: np.ndarray,
        triangles: np.ndarray,
        material: str,
        uvs: Optional[np.ndarray] = None,
        normals: Optional[np.ndarray] = None,
        colors: Optional[np.ndarray] = None,
        smooth: bool = True,
        ensure_positive_volume: bool = False,
    ) -> None:
        pos = np.asarray(positions, dtype=np.float64)
        tris = np.asarray(triangles, dtype=np.int32)
        if len(pos) == 0 or len(tris) == 0:
            return
        if ensure_positive_volume and signed_volume(pos, tris) < 0.0:
            tris = tris[:, [0, 2, 1]].copy()
            normals = None

        if uvs is None:
            uv_arr = np.column_stack([pos[:, 0] + pos[:, 2], pos[:, 1]])
        else:
            uv_arr = np.asarray(uvs, dtype=np.float64)

        if colors is not None:
            col_arr = np.asarray(colors, dtype=np.float64)
            if col_arr.ndim == 1:
                col_arr = np.tile(col_arr, (len(pos), 1))
        else:
            col_arr = None

        if not smooth:
            # Split vertices per triangle for sharp flat-shaded facets
            flat_pos = pos[tris].reshape(-1, 3)
            flat_uv = uv_arr[tris].reshape(-1, 2)
            flat_col = col_arr[tris].reshape(-1, col_arr.shape[1]) if col_arr is not None else None
            p0 = flat_pos[0::3]
            p1 = flat_pos[1::3]
            p2 = flat_pos[2::3]
            fn = _safe_normalize(np.cross(p1 - p0, p2 - p0))
            flat_norm = np.repeat(fn, 3, axis=0)
            flat_tris = np.arange(len(flat_pos), dtype=np.int32).reshape(-1, 3)
            self._parts.append(_SubMeshPart(material, flat_pos, flat_norm, flat_uv, flat_col, flat_tris))
        else:
            if normals is None:
                norm_arr = compute_vertex_normals(pos, tris)
            else:
                norm_arr = _safe_normalize(np.asarray(normals, dtype=np.float64))
            self._parts.append(_SubMeshPart(material, pos, norm_arr, uv_arr, col_arr, tris))

    def add_quad(
        self,
        p0: Sequence[float],
        p1: Sequence[float],
        p2: Sequence[float],
        p3: Sequence[float],
        material: str,
        uv0: Tuple[float, float] = (0.0, 0.0),
        uv1: Tuple[float, float] = (1.0, 0.0),
        uv2: Tuple[float, float] = (1.0, 1.0),
        uv3: Tuple[float, float] = (0.0, 1.0),
        double_sided: bool = False,
    ) -> None:
        """Add a flat quad p0->p1->p2->p3 whose outward normal is (p1-p0)x(p2-p0)."""
        pts = np.array([p0, p1, p2, p3], dtype=np.float64)
        uvs = np.array([uv0, uv1, uv2, uv3], dtype=np.float64)
        tris = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
        self.add_raw(pts, tris, material, uvs=uvs, smooth=False)
        if double_sided:
            self.add_raw(pts, np.array([[0, 2, 1], [0, 3, 2]], dtype=np.int32), material, uvs=uvs, smooth=False)

    def add_box(
        self,
        center: Sequence[float],
        size: Sequence[float],
        material: str,
        yaw_deg: float = 0.0,
        pitch_deg: float = 0.0,
        roll_deg: float = 0.0,
        uv_box_scale: float = 1.0,
    ) -> None:
        """Add a crisp flat-shaded oriented box with outward normals."""
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        c = np.array(center, dtype=np.float64)
        # Rotation matrix
        rot = euler_matrix(pitch_deg, yaw_deg, roll_deg)

        def xf(pt):
            return c + rot @ np.array(pt, dtype=np.float64)

        sx, sy, sz = size[0] * uv_box_scale, size[1] * uv_box_scale, size[2] * uv_box_scale
        # Each face defined so (p1-p0)x(p2-p0) points outward
        faces = [
            # +Z front
            ([(-hx, -hy, hz), (-hx, hy, hz), (hx, hy, hz), (hx, -hy, hz)], (sx, sy)),
            # -Z back
            ([(hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz), (-hx, -hy, -hz)], (sx, sy)),
            # +X right
            ([(hx, -hy, hz), (hx, hy, hz), (hx, hy, -hz), (hx, -hy, -hz)], (sz, sy)),
            # -X left
            ([(-hx, -hy, -hz), (-hx, hy, -hz), (-hx, hy, hz), (-hx, -hy, hz)], (sz, sy)),
            # +Y top
            ([(-hx, hy, hz), (-hx, hy, -hz), (hx, hy, -hz), (hx, hy, hz)], (sx, sz)),
            # -Y bottom
            ([(-hx, -hy, -hz), (-hx, -hy, hz), (hx, -hy, hz), (hx, -hy, -hz)], (sx, sz)),
        ]
        # Verify outward normal for +Z face: (0,2hy,0) x (2hx,2hy,0) = (0,0,-4hxhy) -> flip!
        # Let's orient directly using signed check against face center
        for corners, (uw, vh) in faces:
            pts = np.array([xf(p) for p in corners], dtype=np.float64)
            face_center = pts.mean(axis=0)
            n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
            if np.dot(n, face_center - c) < 0.0:
                pts = pts[[0, 3, 2, 1]]
                uvs = np.array([(0, 0), (uw, 0), (uw, vh), (0, vh)], dtype=np.float64)
            else:
                uvs = np.array([(0, 0), (0, vh), (uw, vh), (uw, 0)], dtype=np.float64)
            self.add_raw(pts, np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32), material, uvs=uvs, smooth=False)

    def add_loft(
        self,
        rings: Sequence[np.ndarray],
        material: str,
        closed_ring: bool = True,
        cap_start: bool = False,
        cap_end: bool = False,
        smooth: bool = True,
        uv_u_scale: float = 1.0,
        uv_v_scale: float = 1.0,
        flip_winding: bool = False,
        ensure_outward: bool = True,
    ) -> None:
        """
        Loft a smooth surface through a sequence of M rings, each of shape (N, 3).
        Automatically checks outward orientation for closed lofts.
        """
        M = len(rings)
        if M < 2:
            return
        ring_arr = np.asarray(rings, dtype=np.float64)  # (M, N, 3)
        N = ring_arr.shape[1]

        # Build UV grid: add seam duplicate column if closed_ring for clean UV wrapping
        if closed_ring:
            ring_ext = np.concatenate([ring_arr, ring_arr[:, :1, :]], axis=1)  # (M, N+1, 3)
            cols = N + 1
        else:
            ring_ext = ring_arr
            cols = N

        # Arc-length parameterized V along M
        centers = ring_arr.mean(axis=1)
        seg_lens = np.linalg.norm(np.diff(centers, axis=0), axis=1)
        v_coord = np.concatenate([[0.0], np.cumsum(seg_lens)]) * uv_v_scale
        u_coord = np.linspace(0.0, 1.0, cols) * uv_u_scale

        uu, vv = np.meshgrid(u_coord, v_coord)
        pos = ring_ext.reshape(-1, 3)
        uvs = np.column_stack([uu.ravel(), vv.ravel()])

        # Build quad triangles
        tris = []
        for i in range(M - 1):
            r0 = i * cols
            r1 = (i + 1) * cols
            for j in range(cols - 1):
                a = r0 + j
                b = r0 + j + 1
                c = r1 + j + 1
                d = r1 + j
                if not flip_winding:
                    tris.append([a, b, c])
                    tris.append([a, c, d])
                else:
                    tris.append([a, c, b])
                    tris.append([a, d, c])
        tris_arr = np.array(tris, dtype=np.int32)

        # Outward check for closed rings: compare average normal against radial vector from ring centroid
        if closed_ring and ensure_outward:
            p0 = pos[tris_arr[:, 0]]
            p1 = pos[tris_arr[:, 1]]
            p2 = pos[tris_arr[:, 2]]
            fn = np.cross(p1 - p0, p2 - p0)
            tri_centers = (p0 + p1 + p2) / 3.0
            # Approximate ring center per triangle
            row_ids = (tris_arr[:, 0] // cols).clip(0, M - 1)
            rc = centers[row_ids]
            radial = tri_centers - rc
            score = float(np.sum(np.einsum("ij,ij->i", fn, radial)))
            if score < 0.0:
                tris_arr = tris_arr[:, [0, 2, 1]].copy()

        # Weld seam normal continuity for smooth closed rings
        if smooth and closed_ring:
            normals = compute_vertex_normals(pos, tris_arr)
            for i in range(M):
                n_first = normals[i * cols]
                n_last = normals[i * cols + N]
                avg = n_first + n_last
                norm_len = np.linalg.norm(avg)
                if norm_len > 1e-12:
                    avg /= norm_len
                    normals[i * cols] = avg
                    normals[i * cols + N] = avg
            self.add_raw(pos, tris_arr, material, uvs=uvs, normals=normals, smooth=True)
        else:
            self.add_raw(pos, tris_arr, material, uvs=uvs, smooth=smooth)

        # Flat caps (separate hard edge!)
        if cap_start and closed_ring:
            self._add_cap(ring_arr[0], centers[0], centers[1] - centers[0], material, outward_sign=-1.0)
        if cap_end and closed_ring:
            self._add_cap(ring_arr[-1], centers[-1], centers[-1] - centers[-2], material, outward_sign=+1.0)

    def _add_cap(
        self,
        ring: np.ndarray,
        center: np.ndarray,
        axis_dir: np.ndarray,
        material: str,
        outward_sign: float,
    ) -> None:
        N = len(ring)
        pts = np.vstack([center[None, :], ring])
        # Simple planar UVs on cap
        rel = pts - center
        u_ax = _safe_normalize(np.cross(axis_dir[None, :], np.array([[0.0, 1.0, 0.0]])))[0]
        if np.linalg.norm(np.cross(axis_dir, np.array([0.0, 1.0, 0.0]))) < 1e-4:
            u_ax = np.array([1.0, 0.0, 0.0])
        v_ax = _safe_normalize(np.cross(axis_dir[None, :], u_ax[None, :]))[0]
        uvs = np.column_stack([rel @ u_ax, rel @ v_ax])
        tris = []
        for j in range(N):
            jn = (j + 1) % N
            tris.append([0, 1 + j, 1 + jn])
        tris_arr = np.array(tris, dtype=np.int32)
        fn = np.cross(pts[tris_arr[:, 1]] - pts[0], pts[tris_arr[:, 2]] - pts[0]).sum(axis=0)
        desired = axis_dir * outward_sign
        if np.dot(fn, desired) < 0.0:
            tris_arr = tris_arr[:, [0, 2, 1]].copy()
        self.add_raw(pts, tris_arr, material, uvs=uvs, smooth=False)

    def add_swept_tube(
        self,
        spine: np.ndarray,
        profile_2d: np.ndarray,
        material: str,
        scales: Optional[np.ndarray] = None,
        cap_start: bool = True,
        cap_end: bool = True,
        smooth: bool = True,
        up_hint: Sequence[float] = (0.0, 1.0, 0.0),
    ) -> None:
        """
        Sweep a 2D closed profile (N, 2) along a 3D spine (M, 3) using twist-free parallel transport.
        profile_2d[:, 0] aligns with local 'right/side', profile_2d[:, 1] aligns with local 'up'.
        """
        pts = np.asarray(spine, dtype=np.float64)
        prof = np.asarray(profile_2d, dtype=np.float64)
        M = len(pts)
        if M < 2:
            return
        if scales is None:
            sc = np.ones((M, 2), dtype=np.float64)
        else:
            sc = np.asarray(scales, dtype=np.float64)
            if sc.ndim == 1:
                sc = np.column_stack([sc, sc])

        # Tangents
        tangents = np.zeros_like(pts)
        tangents[0] = pts[1] - pts[0]
        tangents[-1] = pts[-1] - pts[-2]
        if M > 2:
            tangents[1:-1] = pts[2:] - pts[:-2]
        tangents = _safe_normalize(tangents)

        # Initial frame
        up0 = np.array(up_hint, dtype=np.float64)
        if abs(np.dot(tangents[0], up0)) > 0.95:
            up0 = np.array([1.0, 0.0, 0.0], dtype=np.float64)
        right = np.cross(up0, tangents[0])
        right /= np.linalg.norm(right)
        up = np.cross(tangents[0], right)
        up /= np.linalg.norm(up)

        rings = []
        for i in range(M):
            t = tangents[i]
            if i > 0:
                # Parallel transport previous right/up to new tangent
                right = right - np.dot(right, t) * t
                rn = np.linalg.norm(right)
                if rn < 1e-8:
                    right = np.cross(up, t)
                    rn = np.linalg.norm(right)
                right /= rn
                up = np.cross(t, right)
                up /= np.linalg.norm(up)
            sx, sy = sc[i, 0], sc[i, 1]
            ring = pts[i][None, :] + (prof[:, 0:1] * sx) * right[None, :] + (prof[:, 1:2] * sy) * up[None, :]
            rings.append(ring)

        self.add_loft(
            rings,
            material=material,
            closed_ring=True,
            cap_start=cap_start,
            cap_end=cap_end,
            smooth=smooth,
        )

    def add_revolve(
        self,
        profile_ar: np.ndarray,
        segments: int,
        material: str,
        axis: str = "x",
        center: Sequence[float] = (0.0, 0.0, 0.0),
        closed_profile: bool = False,
        smooth: bool = True,
        uv_v_coords: Optional[np.ndarray] = None,
        uv_u_scale: float = 1.0,
    ) -> None:
        """
        Revolve a 2D profile [(axial_coord, radius), ...] around axis ('x', 'y', or 'z').
        Great for tires, rims, brake discs, wheel nuts, cones, and towers.
        """
        prof = np.asarray(profile_ar, dtype=np.float64)
        if closed_profile:
            prof = np.vstack([prof, prof[:1]])
        P = len(prof)
        c = np.array(center, dtype=np.float64)
        angles = np.linspace(0.0, 2.0 * math.pi, segments + 1)

        if uv_v_coords is None:
            diffs = np.linalg.norm(np.diff(prof, axis=0), axis=1)
            v_vals = np.concatenate([[0.0], np.cumsum(diffs)])
            if v_vals[-1] > 1e-9:
                v_vals /= v_vals[-1]
        else:
            v_vals = np.asarray(uv_v_coords, dtype=np.float64)

        positions = np.zeros((P, segments + 1, 3), dtype=np.float64)
        uvs = np.zeros((P, segments + 1, 2), dtype=np.float64)
        ca = np.cos(angles)
        sa = np.sin(angles)

        for i in range(P):
            a_val, r_val = prof[i, 0], prof[i, 1]
            if axis == "x":
                positions[i, :, 0] = c[0] + a_val
                positions[i, :, 1] = c[1] + r_val * ca
                positions[i, :, 2] = c[2] + r_val * sa
            elif axis == "y":
                positions[i, :, 0] = c[0] + r_val * ca
                positions[i, :, 1] = c[1] + a_val
                positions[i, :, 2] = c[2] + r_val * sa
            else:
                positions[i, :, 0] = c[0] + r_val * ca
                positions[i, :, 1] = c[1] + r_val * sa
                positions[i, :, 2] = c[2] + a_val
            uvs[i, :, 0] = np.linspace(0.0, uv_u_scale, segments + 1)
            uvs[i, :, 1] = v_vals[i]

        cols = segments + 1
        pos_flat = positions.reshape(-1, 3)
        uv_flat = uvs.reshape(-1, 2)

        tris = []
        for i in range(P - 1):
            r0 = i * cols
            r1 = (i + 1) * cols
            for j in range(segments):
                a, b, cc, d = r0 + j, r0 + j + 1, r1 + j + 1, r1 + j
                tris.append([a, b, cc])
                tris.append([a, cc, d])
        tris_arr = np.array(tris, dtype=np.int32)

        # Ensure outward orientation if closed_profile (signed volume > 0) or radial outward test
        if closed_profile:
            if signed_volume(pos_flat, tris_arr) < 0.0:
                tris_arr = tris_arr[:, [0, 2, 1]].copy()
        else:
            p0 = pos_flat[tris_arr[:, 0]]
            p1 = pos_flat[tris_arr[:, 1]]
            p2 = pos_flat[tris_arr[:, 2]]
            fn = np.cross(p1 - p0, p2 - p0)
            tc = (p0 + p1 + p2) / 3.0 - c
            if axis == "x":
                tc[:, 0] = 0.0
            elif axis == "y":
                tc[:, 1] = 0.0
            else:
                tc[:, 2] = 0.0
            if np.sum(np.einsum("ij,ij->i", fn, tc)) < 0.0:
                tris_arr = tris_arr[:, [0, 2, 1]].copy()

        if smooth:
            normals = compute_vertex_normals(pos_flat, tris_arr)
            # Weld seam normals along angle=0 and angle=2pi
            for i in range(P):
                n0 = normals[i * cols]
                n1 = normals[i * cols + segments]
                avg = n0 + n1
                ln = np.linalg.norm(avg)
                if ln > 1e-12:
                    avg /= ln
                    normals[i * cols] = avg
                    normals[i * cols + segments] = avg
            if closed_profile:
                # Also weld profile seam row 0 and P-1
                for j in range(cols):
                    n0 = normals[j]
                    n1 = normals[(P - 1) * cols + j]
                    avg = n0 + n1
                    ln = np.linalg.norm(avg)
                    if ln > 1e-12:
                        avg /= ln
                        normals[j] = avg
                        normals[(P - 1) * cols + j] = avg
            self.add_raw(pos_flat, tris_arr, material, uvs=uv_flat, normals=normals, smooth=True)
        else:
            self.add_raw(pos_flat, tris_arr, material, uvs=uv_flat, smooth=False)

    def add_airfoil_wing(
        self,
        stations: Sequence[dict],
        material: str,
        chord_samples: int = 10,
        cap_tips: bool = True,
        smooth: bool = True,
    ) -> None:
        """
        Build a genuine closed cambered airfoil wing spanning stations along X.
        Each station dict: {'x', 'y', 'z_le', 'chord', 'thickness', 'camber', 'aoa_deg'}.
        Negative camber curves concave downward (downforce inverted airfoil!).
        """
        # Parameterize closed airfoil section (upper + lower surface)
        t_vals = np.linspace(0.0, 1.0, chord_samples)
        # Cosine spacing for smooth leading edge curvature
        xc = 0.5 * (1.0 - np.cos(math.pi * t_vals))
        rings = []
        for st in stations:
            x = float(st["x"])
            y0 = float(st["y"])
            z_le = float(st["z_le"])
            chord = float(st["chord"])
            thick = float(st.get("thickness", 0.08 * chord))
            camber = float(st.get("camber", -0.06 * chord))  # negative = inverted F1 downforce!
            aoa = math.radians(float(st.get("aoa_deg", 0.0)))

            # NACA-like thickness distribution
            yt = (thick / 0.2) * (
                0.2969 * np.sqrt(np.clip(xc, 0.0, 1.0))
                - 0.1260 * xc
                - 0.3516 * xc**2
                + 0.2843 * xc**3
                - 0.1015 * xc**4
            )
            yt[-1] = max(0.002, thick * 0.08)  # finite trailing edge thickness
            yc = 4.0 * camber * xc * (1.0 - xc)

            # Upper surface LE -> TE, then lower surface TE -> LE (excluding duplicates)
            zc_upper = -xc * chord
            yc_upper = yc + yt
            zc_lower = -xc[-2:0:-1] * chord
            yc_lower = yc[-2:0:-1] - yt[-2:0:-1]

            z_local = np.concatenate([zc_upper, zc_lower])
            y_local = np.concatenate([yc_upper, yc_lower])

            # Apply angle of attack (positive aoa pitches trailing edge UP for F1 downforce)
            # Trailing edge is at z_local = -chord; rotating so -z lifts +y:
            ca, sa = math.cos(aoa), math.sin(aoa)
            z_rot = z_local * ca - y_local * sa
            y_rot = -z_local * sa + y_local * ca

            ring = np.column_stack([np.full_like(z_rot, x), y0 + y_rot, z_le + z_rot])
            rings.append(ring)

        self.add_loft(
            rings,
            material=material,
            closed_ring=True,
            cap_start=cap_tips,
            cap_end=cap_tips,
            smooth=smooth,
        )

    def add_ribbon_grid(
        self,
        positions_grid: np.ndarray,
        uvs_grid: np.ndarray,
        material: str,
        colors_grid: Optional[np.ndarray] = None,
        smooth: bool = True,
        expected_normal_dir: Optional[np.ndarray] = None,
    ) -> None:
        """
        Add a structured (R, C, 3) ribbon/terrain surface with optional per-vertex RGBA colors.
        Automatically orients triangles so normals agree with expected_normal_dir (default +Y).
        """
        R, C, _ = positions_grid.shape
        pos = positions_grid.reshape(-1, 3)
        uvs = uvs_grid.reshape(-1, 2)
        cols = colors_grid.reshape(-1, colors_grid.shape[-1]) if colors_grid is not None else None

        # Vectorized triangle index generation
        r_idx = np.arange(R - 1, dtype=np.int32)[:, None]
        c_idx = np.arange(C - 1, dtype=np.int32)[None, :]
        a = (r_idx * C + c_idx).ravel()
        b = a + 1
        c = a + C + 1
        d = a + C
        t1 = np.column_stack([a, b, c])
        t2 = np.column_stack([a, c, d])
        tris = np.vstack([t1, t2])

        p0 = pos[tris[:, 0]]
        p1 = pos[tris[:, 1]]
        p2 = pos[tris[:, 2]]
        fn = np.cross(p1 - p0, p2 - p0)
        if expected_normal_dir is None:
            score = float(np.sum(fn[:, 1]))
        else:
            exp = np.asarray(expected_normal_dir, dtype=np.float64)
            if exp.ndim == 1:
                score = float(np.sum(fn @ exp))
            else:
                exp_b = np.broadcast_to(exp, (R, C, 3))
                exp_flat = exp_b.reshape(-1, 3)[tris[:, 0]]
                score = float(np.sum(np.einsum("ij,ij->i", fn, exp_flat)))
        if score < 0.0:
            tris = tris[:, [0, 2, 1]].copy()

        self.add_raw(pos, tris, material, uvs=uvs, colors=cols, smooth=smooth)

    def merge_by_material_rh(self) -> Dict[str, dict]:
        """
        Convert all parts from canonical LH to Right-Handed glTF/OBJ coordinates
        (x_rh = -x_canon, winding reversed) and merge by material slot name.
        """
        grouped: Dict[str, List[_SubMeshPart]] = {}
        for part in self._parts:
            grouped.setdefault(part.material, []).append(part)

        merged: Dict[str, dict] = {}
        for mat_name, parts in grouped.items():
            pos_list, norm_list, uv_list, col_list, tri_list = [], [], [], [], []
            v_offset = 0
            for p in parts:
                # Convert canonical LH -> shared RH: negate X, flip triangle winding
                pos_rh = p.positions.copy()
                pos_rh[:, 0] = -pos_rh[:, 0]
                norm_rh = p.normals.copy()
                norm_rh[:, 0] = -norm_rh[:, 0]
                norm_rh = _safe_normalize(norm_rh)
                tris_rh = p.triangles[:, [0, 2, 1]].copy() + v_offset

                pos_list.append(pos_rh)
                norm_list.append(norm_rh)
                uv_list.append(p.uvs)
                col_list.append(p.colors)
                tri_list.append(tris_rh)
                v_offset += len(pos_rh)

            merged[mat_name] = {
                "positions": np.vstack(pos_list).astype(np.float32),
                "normals": np.vstack(norm_list).astype(np.float32),
                "uvs": np.vstack(uv_list).astype(np.float32),
                "colors": np.vstack(col_list).astype(np.float32),
                "triangles": np.vstack(tri_list).astype(np.uint32),
            }
        return merged

    def summary_stats(self) -> dict:
        merged = self.merge_by_material_rh()
        if not merged:
            return {"vertices": 0, "triangles": 0, "materials": [], "bbox_min": [0, 0, 0], "bbox_max": [0, 0, 0]}
        all_pos = np.vstack([m["positions"] for m in merged.values()])
        total_v = sum(len(m["positions"]) for m in merged.values())
        total_t = sum(len(m["triangles"]) for m in merged.values())
        bmin = all_pos.min(axis=0).tolist()
        bmax = all_pos.max(axis=0).tolist()
        dims = [round(bmax[i] - bmin[i], 4) for i in range(3)]
        return {
            "vertices": int(total_v),
            "triangles": int(total_t),
            "materials": list(merged.keys()),
            "bbox_min_rh": [round(x, 4) for x in bmin],
            "bbox_max_rh": [round(x, 4) for x in bmax],
            "dimensions_m": dims,
        }


def euler_matrix(pitch_deg: float, yaw_deg: float, roll_deg: float) -> np.ndarray:
    """LH Euler rotation matrix: Y (yaw) * X (pitch) * Z (roll)."""
    px, py, pz = math.radians(pitch_deg), math.radians(yaw_deg), math.radians(roll_deg)
    cx, sx = math.cos(px), math.sin(px)
    cy, sy = math.cos(py), math.sin(py)
    cz, sz = math.cos(pz), math.sin(pz)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float64)
    return ry @ rx @ rz


def circle_profile(rx: float, ry: float, segments: int = 12) -> np.ndarray:
    angles = np.linspace(0.0, 2.0 * math.pi, segments, endpoint=False)
    return np.column_stack([rx * np.cos(angles), ry * np.sin(angles)])


def airfoil_profile_2d(chord: float, thickness: float, segments: int = 12) -> np.ndarray:
    """Symmetric teardrop airfoil 2D section for suspension arms & aero struts."""
    angles = np.linspace(0.0, 2.0 * math.pi, segments, endpoint=False)
    x = 0.5 * chord * np.cos(angles)
    # Teardrop taper toward -x trailing edge
    taper = 0.65 + 0.35 * np.cos(angles)
    y = 0.5 * thickness * np.sin(angles) * taper
    return np.column_stack([x, y])


def superellipse_ring(
    cx: float,
    cy: float,
    z: float,
    rx: float,
    ry_top: float,
    ry_bot: float,
    n_exp: float = 2.4,
    segments: int = 24,
) -> np.ndarray:
    """Smooth superellipse cross-section at longitudinal station z."""
    angles = np.linspace(0.0, 2.0 * math.pi, segments, endpoint=False)
    ca = np.cos(angles)
    sa = np.sin(angles)
    p = 2.0 / n_exp
    x = cx + rx * np.sign(ca) * (np.abs(ca) ** p)
    ry = np.where(sa >= 0.0, ry_top, ry_bot)
    y = cy + ry * np.sign(sa) * (np.abs(sa) ** p)
    return np.column_stack([x, y, np.full_like(x, z)])


def _write_mtl(mtl_path: str, material_names: Sequence[str]) -> None:
    lines = [
        "# Formula-Racing-Benchmark Procedural Material Library",
        "# Generated by Tools/AssetGenerator/mesh_io.py",
        "",
    ]
    for name in material_names:
        spec = MATERIAL_CATALOG.get(name, MaterialSpec(name, (0.7, 0.7, 0.7, 1.0)))
        r, g, b, a = spec.base_color
        er, eg, eb = spec.emissive
        ns = max(4.0, (1.0 - spec.roughness) ** 2 * 256.0)
        lines.append(f"newmtl {name}")
        lines.append(f"Kd {r:.4f} {g:.4f} {b:.4f}")
        lines.append(f"Ka {r*0.15:.4f} {g*0.15:.4f} {b*0.15:.4f}")
        ks = 0.04 + 0.90 * spec.metallic + 0.35 * (1.0 - spec.roughness) * (1.0 - spec.metallic)
        lines.append(f"Ks {ks:.4f} {ks:.4f} {ks:.4f}")
        lines.append(f"Ke {er:.4f} {eg:.4f} {eb:.4f}")
        lines.append(f"Ns {ns:.2f}")
        lines.append(f"Pr {spec.roughness:.4f}")
        lines.append(f"Pm {spec.metallic:.4f}")
        lines.append(f"d {a:.4f}")
        lines.append("illum 2")
        if spec.albedo_tex:
            lines.append(f"map_Kd {spec.albedo_tex}")
        if spec.normal_tex:
            lines.append(f"map_Bump {spec.normal_tex}")
        if spec.alpha_tex:
            lines.append(f"map_d {spec.alpha_tex}")
        if spec.emissive_tex:
            lines.append(f"map_Ke {spec.emissive_tex}")
        lines.append("")
    with open(mtl_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))


def export_obj_mtl(builder: MeshBuilder, obj_path: str) -> dict:
    """Export MeshBuilder to Wavefront .obj + .mtl (and optional _vcol.json for vertex colors)."""
    os.makedirs(os.path.dirname(obj_path), exist_ok=True)
    mtl_path = os.path.splitext(obj_path)[0] + ".mtl"
    mtl_name = os.path.basename(mtl_path)
    merged = builder.merge_by_material_rh()
    _write_mtl(mtl_path, list(merged.keys()))

    lines: List[str] = [
        f"# Formula-Racing-Benchmark Procedural Asset: {builder.name}",
        "# Coordinate frame: Right-Handed (+Y up, +Z forward, -X right, meters)",
        f"mtllib {mtl_name}",
        f"o {builder.name}",
    ]

    v_cursor = 1
    all_vcols = []

    for mat_name, data in merged.items():
        pos = data["positions"]
        nrm = data["normals"]
        uv = data["uvs"]
        col = data["colors"]
        tris = data["triangles"]

        if builder.has_vertex_colors:
            all_vcols.append(col)
            for p, c in zip(pos, col):
                lines.append(f"v {p[0]:.5f} {p[1]:.5f} {p[2]:.5f} {c[0]:.4f} {c[1]:.4f} {c[2]:.4f}")
        else:
            for p in pos:
                lines.append(f"v {p[0]:.5f} {p[1]:.5f} {p[2]:.5f}")

        for t in uv:
            lines.append(f"vt {t[0]:.5f} {t[1]:.5f}")
        for n in nrm:
            lines.append(f"vn {n[0]:.5f} {n[1]:.5f} {n[2]:.5f}")

        lines.append(f"g {builder.name}_{mat_name}")
        lines.append(f"usemtl {mat_name}")
        lines.append("s 1")

        t0 = tris[:, 0] + v_cursor
        t1 = tris[:, 1] + v_cursor
        t2 = tris[:, 2] + v_cursor
        for i0, i1, i2 in zip(t0.tolist(), t1.tolist(), t2.tolist()):
            lines.append(f"f {i0}/{i0}/{i0} {i1}/{i1}/{i1} {i2}/{i2}/{i2}")

        v_cursor += len(pos)

    with open(obj_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

    vcol_path = None
    if builder.has_vertex_colors and all_vcols:
        vcol_path = os.path.splitext(obj_path)[0] + "_vcol.json"
        vcol_arr = np.vstack(all_vcols)
        payload = {
            "mesh": builder.name,
            "vertex_count": int(len(vcol_arr)),
            "channels": {
                "R": "racing_line_rubber_deposit",
                "G": "surface_wear_and_brake_marks",
                "B": "puddle_depression_mask",
                "A": "edge_grime_and_marbles",
            },
            "rgba": np.round(vcol_arr, 4).tolist(),
        }
        with open(vcol_path, "w", encoding="utf-8") as vf:
            json.dump(payload, vf, separators=(",", ":"))

    return {"obj": obj_path, "mtl": mtl_path, "vcol": vcol_path}


def _pad4(buf: bytearray, pad_byte: int = 0) -> None:
    rem = len(buf) % 4
    if rem:
        buf.extend(bytes([pad_byte]) * (4 - rem))


def export_glb(builder: MeshBuilder, glb_path: str) -> str:
    """
    Pure-Python glTF 2.0 binary (.glb) writer with POSITION, NORMAL, TEXCOORD_0,
    optional COLOR_0 (float4), indices, and named PBR MetallicRoughness materials.
    """
    os.makedirs(os.path.dirname(glb_path), exist_ok=True)
    merged = builder.merge_by_material_rh()

    bin_buf = bytearray()
    buffer_views: List[dict] = []
    accessors: List[dict] = []
    materials: List[dict] = []
    primitives: List[dict] = []

    def append_buffer_view(raw_bytes: bytes, target: int) -> int:
        _pad4(bin_buf, 0)
        offset = len(bin_buf)
        bin_buf.extend(raw_bytes)
        bv_idx = len(buffer_views)
        buffer_views.append(
            {
                "buffer": 0,
                "byteOffset": offset,
                "byteLength": len(raw_bytes),
                "target": target,
            }
        )
        return bv_idx

    def add_accessor(
        arr: np.ndarray,
        component_type: int,
        acc_type: str,
        target: int,
        include_minmax: bool = False,
    ) -> int:
        c_arr = np.ascontiguousarray(arr)
        bv_idx = append_buffer_view(c_arr.tobytes(), target)
        acc = {
            "bufferView": bv_idx,
            "byteOffset": 0,
            "componentType": component_type,
            "count": int(len(c_arr)),
            "type": acc_type,
        }
        if include_minmax:
            acc["min"] = [float(x) for x in c_arr.min(axis=0)]
            acc["max"] = [float(x) for x in c_arr.max(axis=0)]
        idx = len(accessors)
        accessors.append(acc)
        return idx

    for mat_idx, (mat_name, data) in enumerate(merged.items()):
        spec = MATERIAL_CATALOG.get(mat_name, MaterialSpec(mat_name, (0.7, 0.7, 0.7, 1.0)))
        mat_dict = {
            "name": mat_name,
            "pbrMetallicRoughness": {
                "baseColorFactor": [float(x) for x in spec.base_color],
                "metallicFactor": float(spec.metallic),
                "roughnessFactor": float(spec.roughness),
            },
            "doubleSided": bool(spec.double_sided),
        }
        if any(e > 0.0 for e in spec.emissive):
            mat_dict["emissiveFactor"] = [float(x) for x in spec.emissive]
        if spec.alpha_mode != "OPAQUE":
            mat_dict["alphaMode"] = spec.alpha_mode
            if spec.alpha_mode == "MASK":
                mat_dict["alphaCutoff"] = float(spec.alpha_cutoff)
        materials.append(mat_dict)

        pos = data["positions"].astype("<f4")
        nrm = data["normals"].astype("<f4")
        # Convert OBJ bottom-up V -> glTF 2.0 top-down V
        uv = data["uvs"].astype("<f4").copy()
        uv[:, 1] = 1.0 - uv[:, 1]
        tris_flat = data["triangles"].reshape(-1)

        pos_acc = add_accessor(pos, 5126, "VEC3", 34962, include_minmax=True)
        nrm_acc = add_accessor(nrm, 5126, "VEC3", 34962, include_minmax=False)
        uv_acc = add_accessor(uv, 5126, "VEC2", 34962, include_minmax=False)

        attrs = {
            "POSITION": pos_acc,
            "NORMAL": nrm_acc,
            "TEXCOORD_0": uv_acc,
        }
        if builder.has_vertex_colors:
            col = data["colors"].astype("<f4")
            col_acc = add_accessor(col, 5126, "VEC4", 34962, include_minmax=False)
            attrs["COLOR_0"] = col_acc

        # UNSIGNED_SHORT only when max index < 65535 (65535 is reserved for primitive restart)
        if len(pos) < 65535:
            idx_acc = add_accessor(tris_flat.astype("<u2"), 5123, "SCALAR", 34963)
        else:
            idx_acc = add_accessor(tris_flat.astype("<u4"), 5125, "SCALAR", 34963)

        primitives.append(
            {
                "attributes": attrs,
                "indices": idx_acc,
                "material": mat_idx,
                "mode": 4,
            }
        )

    _pad4(bin_buf, 0)
    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "Formula-Racing-Benchmark Procedural AssetGenerator 1.0",
        },
        "scene": 0,
        "scenes": [{"name": "Scene", "nodes": [0]}],
        "nodes": [{"name": builder.name, "mesh": 0}],
        "meshes": [{"name": builder.name, "primitives": primitives}],
        "materials": materials,
        "buffers": [{"byteLength": len(bin_buf)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }

    json_bytes = bytearray(json.dumps(gltf, separators=(",", ":")).encode("utf-8"))
    _pad4(json_bytes, 0x20)

    total_length = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
    header = struct.pack("<III", 0x46546C67, 2, total_length)
    json_chunk = struct.pack("<II", len(json_bytes), 0x4E4F534A) + bytes(json_bytes)
    bin_chunk = struct.pack("<II", len(bin_buf), 0x004E4942) + bytes(bin_buf)

    with open(glb_path, "wb") as f:
        f.write(header)
        f.write(json_chunk)
        f.write(bin_chunk)

    return glb_path


def export_both(builder: MeshBuilder, base_path: str) -> dict:
    """Export both .obj+.mtl and .glb from a MeshBuilder and return paths + summary stats."""
    obj_path = base_path + ".obj"
    glb_path = base_path + ".glb"
    obj_res = export_obj_mtl(builder, obj_path)
    export_glb(builder, glb_path)
    stats = builder.summary_stats()
    stats["obj_path"] = obj_path
    stats["mtl_path"] = obj_res["mtl"]
    stats["glb_path"] = glb_path
    if obj_res["vcol"]:
        stats["vcol_path"] = obj_res["vcol"]
    return stats


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_and_validate_glb(glb_path: str) -> dict:
    """
    Round-trip binary glTF 2.0 validator.
    Verifies header, chunks, buffer bounds, zero NaN/Inf, unit normals, valid indices,
    and returns parsed geometry metrics + material slot names.
    """
    with open(glb_path, "rb") as f:
        raw = f.read()
    assert len(raw) >= 28, f"GLB too short: {glb_path}"
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67, f"Invalid GLB magic in {glb_path}"
    assert version == 2, f"Unsupported glTF version {version} in {glb_path}"
    assert total_len == len(raw), f"GLB length mismatch in {glb_path}: {total_len} != {len(raw)}"

    json_len, json_type = struct.unpack_from("<II", raw, 12)
    assert json_type == 0x4E4F534A, f"First chunk is not JSON in {glb_path}"
    gltf = json.loads(raw[20 : 20 + json_len].decode("utf-8"))

    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", raw, bin_off)
    assert bin_type == 0x004E4942, f"Second chunk is not BIN in {glb_path}"
    bin_data = raw[bin_off + 8 : bin_off + 8 + bin_len]

    comp_dtype = {5123: "<u2", 5125: "<u4", 5126: "<f4"}
    type_counts = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

    def read_accessor(acc_idx: int) -> np.ndarray:
        acc = gltf["accessors"][acc_idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        start = bv["byteOffset"] + acc.get("byteOffset", 0)
        end = start + bv["byteLength"]
        assert end <= len(bin_data), f"BufferView out of bounds in {glb_path}"
        dt = np.dtype(comp_dtype[acc["componentType"]])
        k = type_counts[acc["type"]]
        arr = np.frombuffer(bin_data[start:end], dtype=dt, count=acc["count"] * k)
        return arr.reshape(acc["count"], k) if k > 1 else arr

    total_verts = 0
    total_tris = 0
    all_pos = []
    mat_names = [m["name"] for m in gltf.get("materials", [])]
    has_color0 = False

    for prim in gltf["meshes"][0]["primitives"]:
        pos = read_accessor(prim["attributes"]["POSITION"])
        nrm = read_accessor(prim["attributes"]["NORMAL"])
        uv = read_accessor(prim["attributes"]["TEXCOORD_0"])
        idx = read_accessor(prim["indices"])

        assert np.all(np.isfinite(pos)), f"NaN/Inf in POSITION: {glb_path}"
        assert np.all(np.isfinite(nrm)), f"NaN/Inf in NORMAL: {glb_path}"
        assert np.all(np.isfinite(uv)), f"NaN/Inf in TEXCOORD_0: {glb_path}"
        nrm_lens = np.linalg.norm(nrm, axis=1)
        assert np.all((nrm_lens > 0.98) & (nrm_lens < 1.02)), f"Non-unit normal in {glb_path}"
        assert len(idx) % 3 == 0, f"Indices not multiple of 3 in {glb_path}"
        assert int(idx.max()) < len(pos), f"Index out of bounds in {glb_path}"

        if "COLOR_0" in prim["attributes"]:
            has_color0 = True
            col = read_accessor(prim["attributes"]["COLOR_0"])
            assert np.all(np.isfinite(col)), f"NaN/Inf in COLOR_0: {glb_path}"

        # Check normal alignment with face winding (should mostly agree > 90%)
        tris = idx.reshape(-1, 3)
        p0, p1, p2 = pos[tris[:, 0]], pos[tris[:, 1]], pos[tris[:, 2]]
        fn = np.cross(p1 - p0, p2 - p0)
        area2 = np.linalg.norm(fn, axis=1)
        valid = area2 > 1e-10
        if np.any(valid):
            avg_vn = nrm[tris[valid, 0]] + nrm[tris[valid, 1]] + nrm[tris[valid, 2]]
            dots = np.einsum("ij,ij->i", fn[valid], avg_vn)
            aligned_ratio = float(np.mean(dots > 0.0))
            assert aligned_ratio > 0.95, f"Inverted winding/normal mismatch ({aligned_ratio:.2%}) in {glb_path}"

        total_verts += len(pos)
        total_tris += len(tris)
        all_pos.append(pos)

    stacked = np.vstack(all_pos)
    bmin = stacked.min(axis=0)
    bmax = stacked.max(axis=0)
    dims = bmax - bmin
    return {
        "vertices": int(total_verts),
        "triangles": int(total_tris),
        "materials": mat_names,
        "has_color0": has_color0,
        "bbox_min_rh": [round(float(x), 4) for x in bmin],
        "bbox_max_rh": [round(float(x), 4) for x in bmax],
        "dimensions_m": [round(float(x), 4) for x in dims],
        "size_bytes": len(raw),
        "sha256": file_sha256(glb_path),
    }


def validate_obj_file(obj_path: str) -> dict:
    """Validate Wavefront .obj existence, material tags, and vertex/face counts."""
    assert os.path.isfile(obj_path), f"Missing OBJ: {obj_path}"
    mtl_path = os.path.splitext(obj_path)[0] + ".mtl"
    assert os.path.isfile(mtl_path), f"Missing MTL: {mtl_path}"
    v_cnt = 0
    vt_cnt = 0
    vn_cnt = 0
    f_cnt = 0
    materials = []
    with open(obj_path, "r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("v "):
                parts = line.split()
                assert len(parts) in (4, 7), f"Invalid vertex line in {obj_path}"
                v_cnt += 1
            elif line.startswith("vt "):
                vt_cnt += 1
            elif line.startswith("vn "):
                vn_cnt += 1
            elif line.startswith("f "):
                f_cnt += 1
            elif line.startswith("usemtl "):
                m = line.strip().split(" ", 1)[1]
                if m not in materials:
                    materials.append(m)
    assert v_cnt > 0 and f_cnt > 0, f"Empty OBJ: {obj_path}"
    return {
        "vertices": v_cnt,
        "uvs": vt_cnt,
        "normals": vn_cnt,
        "triangles": f_cnt,
        "materials": materials,
        "size_bytes": os.path.getsize(obj_path),
        "sha256": file_sha256(obj_path),
    }


def load_glb_triangles_for_preview(glb_path: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray, List[str]]:
    """
    Load parsed triangle geometry from a .glb file for software preview rendering.
    Returns (positions_canon, normals_canon, triangles, tri_material_names) in canonical LH coords.
    """
    with open(glb_path, "rb") as f:
        raw = f.read()
    json_len, _ = struct.unpack_from("<II", raw, 12)
    gltf = json.loads(raw[20 : 20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len
    bin_len, _ = struct.unpack_from("<II", raw, bin_off)
    bin_data = raw[bin_off + 8 : bin_off + 8 + bin_len]

    comp_dtype = {5123: "<u2", 5125: "<u4", 5126: "<f4"}
    type_counts = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

    def read_acc(idx):
        acc = gltf["accessors"][idx]
        bv = gltf["bufferViews"][acc["bufferView"]]
        start = bv["byteOffset"] + acc.get("byteOffset", 0)
        end = start + bv["byteLength"]
        k = type_counts[acc["type"]]
        arr = np.frombuffer(bin_data[start:end], dtype=np.dtype(comp_dtype[acc["componentType"]]), count=acc["count"] * k)
        return arr.reshape(acc["count"], k) if k > 1 else arr

    mat_list = [m["name"] for m in gltf.get("materials", [])]
    pos_all, nrm_all, tri_all, tri_mats = [], [], [], []
    v_off = 0
    for prim in gltf["meshes"][0]["primitives"]:
        p = read_acc(prim["attributes"]["POSITION"]).astype(np.float64).copy()
        n = read_acc(prim["attributes"]["NORMAL"]).astype(np.float64).copy()
        # Convert RH back to canonical LH (+X right, +Y up, +Z forward) for intuitive viewing
        p[:, 0] = -p[:, 0]
        n[:, 0] = -n[:, 0]
        t = read_acc(prim["indices"]).astype(np.int32).reshape(-1, 3)[:, [0, 2, 1]] + v_off
        mname = mat_list[prim["material"]]
        pos_all.append(p)
        nrm_all.append(n)
        tri_all.append(t)
        tri_mats.extend([mname] * len(t))
        v_off += len(p)

    return np.vstack(pos_all), np.vstack(nrm_all), np.vstack(tri_all), tri_mats
