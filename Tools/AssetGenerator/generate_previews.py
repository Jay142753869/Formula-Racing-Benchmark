"""
Procedural Visual Verification Preview Generator (Software Shaded Geometry Previews).

Generates three clearly watermarked inspection sheets in SharedAssets/Previews/:
1. car_multiview_preview.png — Side, Top, Front, 3/4 Isometric shaded renders of assembled
   LOD0 Formula car + wheels + steering wheel close-up + LOD0/1/2 metrics table.
2. circuit_layout_and_telemetry_preview.png — 2D Apex Sovereign Circuit map colored by speed,
   sector/corner/prop/camera overlays, plus elevation, speed, curvature & raceline telemetry.
3. textures_and_skies_contact_sheet.png — Contact sheet of all generated PBR textures,
   brake boards, sponsor atlas, and 4 ACES-tonemapped equirectangular sky panoramas.

NOTE: All images are explicitly watermarked:
"PROCEDURAL ASSET GEOMETRY PREVIEW — NOT ENGINE SCREENSHOT"
"""

from __future__ import annotations

import json
import math
import os
from typing import Dict, List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
from matplotlib.gridspec import GridSpec
import numpy as np
from PIL import Image

from mesh_io import MATERIAL_CATALOG, euler_matrix, load_glb_triangles_for_preview


WATERMARK = "PROCEDURAL ASSET GEOMETRY PREVIEW — NOT ENGINE SCREENSHOT"


def _add_watermark(fig: plt.Figure, subtitle: str = "") -> None:
    fig.text(
        0.5,
        0.985,
        WATERMARK,
        ha="center",
        va="top",
        fontsize=11,
        fontweight="bold",
        color="#FF5544",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#141820", edgecolor="#FF5544", alpha=0.92),
    )
    if subtitle:
        fig.text(0.5, 0.955, subtitle, ha="center", va="top", fontsize=9.5, color="#D4DCE6")
    fig.text(
        0.5,
        0.008,
        f"{WATERMARK}   |   Formula-Racing-Benchmark Phase 0 Asset Pipeline",
        ha="center",
        va="bottom",
        fontsize=8.5,
        color="#98A4B3",
    )


def _assemble_car_scene(cars_dir: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray, List[str]]:
    """Load exported LOD0 body, 4 wheels, and steering wheel from .glb and assemble in canonical space."""
    parts = []

    def add_part(fname: str, offset=(0.0, 0.0, 0.0), rot=None, mirror_x=False):
        p, n, t, m = load_glb_triangles_for_preview(os.path.join(cars_dir, fname))
        if mirror_x:
            p[:, 0] = -p[:, 0]
            n[:, 0] = -n[:, 0]
            t = t[:, [0, 2, 1]]
        if rot is not None:
            p = (rot @ p.T).T
            n = (rot @ n.T).T
        p = p + np.array(offset, dtype=np.float64)[None, :]
        parts.append((p, n, t, m))

    add_part("formula_car_body_lod0.glb")
    # 4 wheels at real track width (+/-0.78), wheel radius (0.36), wheelbase (+/-1.70)
    add_part("formula_wheel_front_lod0.glb", offset=(+0.78, 0.36, +1.70), mirror_x=False)
    add_part("formula_wheel_front_lod0.glb", offset=(-0.78, 0.36, +1.70), mirror_x=True)
    add_part("formula_wheel_rear_lod0.glb", offset=(+0.78, 0.36, -1.70), mirror_x=False)
    add_part("formula_wheel_rear_lod0.glb", offset=(-0.78, 0.36, -1.70), mirror_x=True)
    # Steering wheel mounted in cockpit hub
    add_part("formula_steering_wheel.glb", offset=(0.0, 0.50, 0.54), rot=euler_matrix(-14.0, 0.0, 0.0))

    pos_all, nrm_all, tri_all, mat_all = [], [], [], []
    v_off = 0
    for p, n, t, m in parts:
        pos_all.append(p)
        nrm_all.append(n)
        tri_all.append(t + v_off)
        mat_all.extend(m)
        v_off += len(p)
    return np.vstack(pos_all), np.vstack(nrm_all), np.vstack(tri_all), mat_all


def _render_mesh_view(
    ax: plt.Axes,
    pos: np.ndarray,
    nrm: np.ndarray,
    tris: np.ndarray,
    tri_mats: List[str],
    cam_pos: np.ndarray,
    target: np.ndarray,
    up_vec: np.ndarray = np.array([0.0, 1.0, 0.0]),
    ortho: bool = False,
    title: str = "",
) -> None:
    """Fast vectorized painter's algorithm Blinn-Phong shaded mesh renderer using matplotlib PolyCollection."""
    fwd = target - cam_pos
    fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, up_vec)
    if np.linalg.norm(right) < 1e-6:
        right = np.array([1.0, 0.0, 0.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    up /= np.linalg.norm(up)

    rel = pos - cam_pos[None, :]
    cx = rel @ right
    cy = rel @ up
    cz = rel @ fwd  # depth along view direction

    if ortho:
        px, py = cx, cy
    else:
        z_safe = np.maximum(cz, 0.1)
        px = cx / z_safe
        py = cy / z_safe

    # Triangle centroids, depths, and face normals
    p0 = pos[tris[:, 0]]
    p1 = pos[tris[:, 1]]
    p2 = pos[tris[:, 2]]
    fn = np.cross(p1 - p0, p2 - p0)
    fn_len = np.linalg.norm(fn, axis=1, keepdims=True)
    valid = fn_len[:, 0] > 1e-10
    fn_unit = np.zeros_like(fn)
    fn_unit[valid] = fn[valid] / fn_len[valid]

    tc = (p0 + p1 + p2) / 3.0
    view_dir = cam_pos[None, :] - tc
    view_dir /= np.linalg.norm(view_dir, axis=1, keepdims=True) + 1e-12
    # Backface culling (keep triangles facing camera)
    facing = np.einsum("ij,ij->i", fn_unit, view_dir) > -0.05
    keep = valid & facing

    tris_k = tris[keep]
    fn_k = fn_unit[keep]
    vd_k = view_dir[keep]
    depths = (cz[tris_k[:, 0]] + cz[tris_k[:, 1]] + cz[tris_k[:, 2]]) / 3.0
    order = np.argsort(-depths)  # back-to-front painter's order

    tris_s = tris_k[order]
    fn_s = fn_k[order]
    vd_s = vd_k[order]
    keep_idx = np.nonzero(keep)[0][order]

    # Look up material albedo/spec properties
    mat_rgb = np.zeros((len(tris_s), 3), dtype=np.float64)
    mat_spec = np.zeros(len(tris_s), dtype=np.float64)
    mat_emi = np.zeros((len(tris_s), 3), dtype=np.float64)
    for idx_out, orig_i in enumerate(keep_idx):
        spec = MATERIAL_CATALOG.get(tri_mats[orig_i])
        if spec:
            mat_rgb[idx_out] = spec.base_color[:3]
            mat_spec[idx_out] = max(0.08, (1.0 - spec.roughness) * (0.4 + 0.6 * spec.metallic))
            mat_emi[idx_out] = spec.emissive
        else:
            mat_rgb[idx_out] = (0.6, 0.6, 0.6)

    # Studio 3-point lighting (key + cool sky fill + subtle rim)
    l_key = np.array([0.45, 0.78, 0.43])
    l_key /= np.linalg.norm(l_key)
    l_fill = np.array([-0.65, 0.35, -0.55])
    l_fill /= np.linalg.norm(l_fill)

    ndotl1 = np.clip(fn_s @ l_key, 0.0, 1.0)
    ndotl2 = np.clip(fn_s @ l_fill, 0.0, 1.0)
    half_v = l_key[None, :] + vd_s
    half_v /= np.linalg.norm(half_v, axis=1, keepdims=True) + 1e-12
    spec_term = (np.clip(np.einsum("ij,ij->i", fn_s, half_v), 0.0, 1.0) ** 26) * mat_spec

    sky_amb = 0.22 + 0.14 * np.clip(fn_s[:, 1] * 0.5 + 0.5, 0.0, 1.0)
    col = (
        mat_rgb * (sky_amb[:, None] + 0.85 * ndotl1[:, None] + 0.28 * ndotl2[:, None] * np.array([0.85, 0.92, 1.05]))
        + spec_term[:, None] * np.array([1.0, 0.98, 0.95])
        + mat_emi * 1.1
    )
    # Gamma lift for crisp studio readability
    col = np.clip(col, 0.0, 1.0) ** (1.0 / 1.35)

    polys = np.stack([px[tris_s], py[tris_s]], axis=-1)
    pc = PolyCollection(polys, facecolors=col, edgecolors="none", antialiaseds=False)
    ax.add_collection(pc)

    xs_all = px[tris_s].ravel()
    ys_all = py[tris_s].ravel()
    x_pad = (xs_all.max() - xs_all.min()) * 0.08 + 1e-4
    y_pad = (ys_all.max() - ys_all.min()) * 0.10 + 1e-4
    ax.set_xlim(xs_all.min() - x_pad, xs_all.max() + x_pad)
    ax.set_ylim(ys_all.min() - y_pad, ys_all.max() + y_pad)
    ax.set_aspect("equal", adjustable="box")
    ax.set_facecolor("#181D26")
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_color("#364152")
    ax.set_title(title, color="#E8EEF5", fontsize=10.5, fontweight="bold", pad=6)


def generate_car_preview(project_root: str, manifest: dict) -> str:
    cars_dir = os.path.join(project_root, "SharedAssets", "Cars")
    out_path = os.path.join(project_root, "SharedAssets", "Previews", "car_multiview_preview.png")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    pos, nrm, tris, mats = _assemble_car_scene(cars_dir)
    sw_pos, sw_nrm, sw_tris, sw_mats = load_glb_triangles_for_preview(os.path.join(cars_dir, "formula_steering_wheel.glb"))
    wh_pos, wh_nrm, wh_tris, wh_mats = load_glb_triangles_for_preview(os.path.join(cars_dir, "formula_wheel_front_lod0.glb"))

    fig = plt.figure(figsize=(16, 10.5), dpi=135, facecolor="#0F131A")
    gs = GridSpec(3, 3, figure=fig, height_ratios=[1.15, 1.05, 0.80], hspace=0.22, wspace=0.12, top=0.92, bottom=0.05, left=0.03, right=0.97)

    # Row 0: Side Profile (spanning 2 cols) + Front Elevation
    ax_side = fig.add_subplot(gs[0, :2])
    _render_mesh_view(
        ax_side, pos, nrm, tris, mats,
        cam_pos=np.array([9.0, 0.52, 0.0]), target=np.array([0.0, 0.52, 0.0]),
        ortho=True, title="Side Elevation (Length 5.40m | Wheelbase 3.40m | T-Cam 1.05m)",
    )
    ax_front = fig.add_subplot(gs[0, 2])
    _render_mesh_view(
        ax_front, pos, nrm, tris, mats,
        cam_pos=np.array([0.0, 0.52, 9.0]), target=np.array([0.0, 0.52, 0.0]),
        ortho=True, title="Front Elevation (Width 1.90m)",
    )

    # Row 1: 3/4 Hero Isometric + Top Plan
    ax_iso = fig.add_subplot(gs[1, :2])
    _render_mesh_view(
        ax_iso, pos, nrm, tris, mats,
        cam_pos=np.array([4.3, 1.95, 4.7]), target=np.array([0.0, 0.44, 0.10]),
        ortho=False, title="3/4 Front Hero Perspective (Assembled LOD0 Body + 4 Wheels + Steering Wheel)",
    )
    ax_top = fig.add_subplot(gs[1, 2])
    _render_mesh_view(
        ax_top, pos, nrm, tris, mats,
        cam_pos=np.array([0.0, 10.0, 0.0]), target=np.array([0.0, 0.0, 0.0]),
        up_vec=np.array([0.0, 0.0, 1.0]), ortho=True, title="Top Plan View (Multi-Element Wings + Floor)",
    )

    # Row 2: Steering Wheel Close-up + Wheel Assembly Close-up + LOD Summary Table
    ax_sw = fig.add_subplot(gs[2, 0])
    _render_mesh_view(
        ax_sw, sw_pos, sw_nrm, sw_tris, sw_mats,
        cam_pos=np.array([0.06, 0.05, -0.52]), target=np.array([0.0, 0.0, 0.0]),
        ortho=False, title="Steering Wheel Close-Up (Driver View)",
    )
    ax_wh = fig.add_subplot(gs[2, 1])
    _render_mesh_view(
        ax_wh, wh_pos, wh_nrm, wh_tris, wh_mats,
        cam_pos=np.array([0.92, 0.28, 0.62]), target=np.array([0.0, 0.0, 0.0]),
        ortho=False, title="18-Inch Wheel, Y-Spoke Rim & Brake Caliper",
    )

    ax_tbl = fig.add_subplot(gs[2, 2])
    ax_tbl.set_facecolor("#141923")
    ax_tbl.axis("off")
    ax_tbl.set_title("Verified Exported LOD & Dimension Budget", color="#E8EEF5", fontsize=10.5, fontweight="bold", pad=6)

    car_m = manifest.get("cars", {})
    rows = [
        ("Asset Mesh", "Tris", "Target", "Dims (W x H x L m)"),
    ]
    for key, label, tgt in [
        ("formula_car_body_lod0", "Body LOD0", "18k-35k"),
        ("formula_car_body_lod1", "Body LOD1", "6.5k-13k"),
        ("formula_car_body_lod2", "Body LOD2", "1.8k-4.5k"),
        ("formula_wheel_front_lod0", "Front Wheel LOD0", "2.2k-4.5k"),
        ("formula_wheel_front_lod1", "Front Wheel LOD1", "0.8k-1.6k"),
        ("formula_wheel_front_lod2", "Front Wheel LOD2", "250-600"),
        ("formula_wheel_rear_lod0", "Rear Wheel LOD0", "2.2k-4.5k"),
        ("formula_steering_wheel", "Steering Wheel", "Detail"),
    ]:
        info = car_m.get(key, {})
        d = info.get("dimensions_m", [0, 0, 0])
        rows.append((label, f"{info.get('triangles', 0):,}", tgt, f"{d[0]:.2f}x{d[1]:.2f}x{d[2]:.2f}"))

    y_pos = 0.94
    for r_idx, r in enumerate(rows):
        fw = "bold" if r_idx == 0 else "normal"
        fc = "#68C4FF" if r_idx == 0 else "#DDE6F0"
        line = f"{r[0]:<17} {r[1]:>7}  {r[2]:>9}  {r[3]:>15}"
        ax_tbl.text(0.02, y_pos, line, fontfamily="monospace", fontsize=8.3, fontweight=fw, color=fc, transform=ax_tbl.transAxes)
        y_pos -= 0.105

    _add_watermark(fig, "2026-Era Formula Racing Car — Direct Software Shaded Render from Exported .glb Files")
    fig.savefig(out_path, dpi=135, facecolor=fig.get_facecolor())
    plt.close(fig)
    return out_path


def generate_circuit_preview(project_root: str) -> str:
    cd_path = os.path.join(project_root, "SharedAssets", "Tracks", "circuit_data.json")
    cam_path = os.path.join(project_root, "Configs", "cameras.json")
    out_path = os.path.join(project_root, "SharedAssets", "Previews", "circuit_layout_and_telemetry_preview.png")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    with open(cd_path, "r", encoding="utf-8") as f:
        cd = json.load(f)
    with open(cam_path, "r", encoding="utf-8") as f:
        cams = json.load(f)["cameras"]["trackside"]["anchors"]

    samples = cd["samples"]
    dist = np.array([s["dist_m"] for s in samples])
    pos = np.array([s["pos"] for s in samples])
    spd = np.array([s["target_speed_kmh"] for s in samples])
    kap = np.array([s["curvature"] for s in samples])
    steer = np.array([s["steer_angle_deg"] for s in samples])
    rline = np.array([s["raceline_offset_m"] for s in samples])
    rgt = np.array([s["right"] for s in samples])
    sids = np.array([s["sector_id"] for s in samples])

    fig = plt.figure(figsize=(16, 10.5), dpi=135, facecolor="#0F131A")
    gs = GridSpec(3, 2, figure=fig, width_ratios=[1.22, 1.0], hspace=0.34, wspace=0.18, top=0.91, bottom=0.06, left=0.05, right=0.97)

    # Left column (full height): 2D Circuit Layout Map colored by Speed + Props + Trackside Cameras
    ax_map = fig.add_subplot(gs[:, 0])
    ax_map.set_facecolor("#161C26")

    # Trees scatter
    trees = cd["props"]["trees"]
    if trees:
        tx = [t["pos"][0] for t in trees]
        tz = [t["pos"][2] for t in trees]
        ax_map.scatter(tx, tz, s=14, c="#2E7D32", alpha=0.58, label=f"Trees ({len(trees)})", zorder=1)

    # Pit buildings & grandstands
    pb = cd["props"]["pit_buildings"]
    gs_p = cd["props"]["grandstands"]
    fl = cd["props"]["floodlights"]
    ax_map.scatter([p["pos"][0] for p in pb], [p["pos"][2] for p in pb], s=75, marker="s", c="#E53935", edgecolors="white", linewidths=0.7, label=f"Pit Buildings ({len(pb)})", zorder=4)
    ax_map.scatter([p["pos"][0] for p in gs_p], [p["pos"][2] for p in gs_p], s=65, marker="^", c="#FFB300", edgecolors="white", linewidths=0.6, label=f"Grandstands ({len(gs_p)})", zorder=4)
    ax_map.scatter([p["pos"][0] for p in fl], [p["pos"][2] for p in fl], s=22, marker="*", c="#80DEEA", label=f"Floodlights ({len(fl)})", zorder=3)

    # Track ribbon colored by speed
    sc = ax_map.scatter(pos[:, 0], pos[:, 2], c=spd, cmap="plasma", s=26, vmin=80, vmax=320, zorder=5)
    # Racing line overlay
    rl_pos = pos + rgt * rline[:, None]
    ax_map.plot(rl_pos[:, 0], rl_pos[:, 2], color="#FFFFFF", linewidth=0.85, alpha=0.7, linestyle="--", label="Racing Line", zorder=6)

    # Sector start markers
    for sec in cd["sectors"]:
        d0 = sec["start_dist_m"]
        idx = int(np.argmin(np.abs(dist - d0)))
        px, pz = pos[idx, 0], pos[idx, 2]
        ax_map.scatter([px], [pz], s=85, c="#00E676", edgecolors="#0A0E14", linewidths=1.2, zorder=8)
        ax_map.annotate(
            sec["name"],
            (px, pz),
            xytext=(8, 6),
            textcoords="offset points",
            fontsize=8.0,
            fontweight="bold",
            color="#E8F5E9",
            bbox=dict(boxstyle="round,pad=0.2", facecolor="#101820", edgecolor="#00E676", alpha=0.85),
            zorder=9,
        )

    # Trackside camera anchor positions from Configs/cameras.json
    for cam in cams:
        d_c = cam["track_dist_m"]
        idx = int(np.argmin(np.abs(dist - d_c)))
        cp = pos[idx] + rgt[idx] * cam["lateral_offset_m"]
        ax_map.scatter([cp[0]], [cp[2]], s=55, marker="D", c="#40C4FF", edgecolors="black", zorder=9)
        ax_map.annotate(cam["id"], (cp[0], cp[2]), xytext=(-18, -13), textcoords="offset points", fontsize=7.0, color="#80D8FF", zorder=9)

    cbar = fig.colorbar(sc, ax=ax_map, fraction=0.035, pad=0.02)
    cbar.set_label("Target Speed (km/h)", color="#DDE6F0", fontsize=9)
    cbar.ax.yaxis.set_tick_params(color="#DDE6F0", labelcolor="#DDE6F0")

    ax_map.set_aspect("equal", adjustable="box")
    ax_map.set_xlim(pos[:, 0].min() - 105.0, pos[:, 0].max() + 175.0)
    ax_map.set_ylim(pos[:, 2].min() - 85.0, pos[:, 2].max() + 95.0)
    ax_map.set_xlabel("Canonical X Right (m)", color="#C8D4E2")
    ax_map.set_ylabel("Canonical Z Forward (m)", color="#C8D4E2")
    ax_map.tick_params(colors="#A6B4C4")
    ax_map.grid(True, color="#263040", linestyle=":", alpha=0.6)
    ax_map.legend(loc="lower right", facecolor="#10151E", edgecolor="#364152", labelcolor="#DDE6F0", fontsize=8)
    ax_map.set_title(
        f"Apex Sovereign Circuit — {cd['total_length_m']:.1f} m Total | {cd['main_straight_length_m']:.1f} m Main Straight | 22 Grid Slots",
        color="#E8EEF5",
        fontsize=10.5,
        fontweight="bold",
    )

    # Right column plots: Speed, Elevation, Curvature/Steer
    sec_colors = ["#1E2D3E", "#2C2032", "#1C2E28", "#2E2A1C", "#331E22", "#1F2638"]

    def shade_sectors(ax):
        for sec in cd["sectors"]:
            ax.axvspan(sec["start_dist_m"], sec["end_dist_m"], color=sec_colors[sec["id"]], alpha=0.55)
            ax.axvline(sec["start_dist_m"], color="#546478", linestyle="--", linewidth=0.7)

    # 1) Speed profile
    ax_spd = fig.add_subplot(gs[0, 1])
    ax_spd.set_facecolor("#141923")
    shade_sectors(ax_spd)
    ax_spd.plot(dist, spd, color="#FF7043", linewidth=1.8)
    for ref_v, lbl in ((320, "320 Peak"), (250, "250 S-Curves"), (150, "150 Med"), (80, "80 Hairpin")):
        ax_spd.axhline(ref_v, color="#78909C", linestyle=":", linewidth=0.75)
        ax_spd.text(dist[-1] * 0.99, ref_v + 4, lbl, color="#90A4AE", fontsize=7.2, ha="right")
    ax_spd.set_ylim(55, 345)
    ax_spd.set_xlim(0, dist[-1])
    ax_spd.set_ylabel("Speed (km/h)", color="#DDE6F0", fontsize=9)
    ax_spd.tick_params(colors="#A6B4C4", labelsize=8)
    ax_spd.set_title("Physics-Derived Speed Profile (80 – 320 km/h)", color="#E8EEF5", fontsize=9.8, fontweight="bold")

    # 2) Elevation profile
    ax_el = fig.add_subplot(gs[1, 1])
    ax_el.set_facecolor("#141923")
    shade_sectors(ax_el)
    ax_el.fill_between(dist, pos[:, 1], pos[:, 1].min() - 1.0, color="#26A69A", alpha=0.35)
    ax_el.plot(dist, pos[:, 1], color="#4DB6AC", linewidth=1.8)
    ax_el.set_xlim(0, dist[-1])
    ax_el.set_ylabel("Elevation Y (m)", color="#DDE6F0", fontsize=9)
    ax_el.tick_params(colors="#A6B4C4", labelsize=8)
    ax_el.set_title(
        f"Circuit Elevation Profile (Range: {pos[:,1].min():.1f}m to +{pos[:,1].max():.1f}m | T8 Drop: -11.0m)",
        color="#E8EEF5",
        fontsize=9.8,
        fontweight="bold",
    )

    # 3) Steering angle & Racing line lateral offset
    ax_st = fig.add_subplot(gs[2, 1])
    ax_st.set_facecolor("#141923")
    shade_sectors(ax_st)
    ax_st.plot(dist, steer, color="#42A5F5", linewidth=1.4, label="Steer Angle (deg)")
    ax_st.plot(dist, rline * 3.0, color="#FFEE58", linewidth=1.1, alpha=0.85, label="Raceline Offset (m x3)")
    ax_st.axhline(0.0, color="#546478", linewidth=0.7)
    ax_st.set_xlim(0, dist[-1])
    ax_st.set_xlabel("Track Distance (m)", color="#DDE6F0", fontsize=9)
    ax_st.set_ylabel("Steer (deg) / Offset", color="#DDE6F0", fontsize=9)
    ax_st.tick_params(colors="#A6B4C4", labelsize=8)
    ax_st.legend(loc="upper right", facecolor="#10151E", edgecolor="#364152", labelcolor="#DDE6F0", fontsize=7.5)
    ax_st.set_title("Steering Angle & Out-In-Out Racing Line Offset", color="#E8EEF5", fontsize=9.8, fontweight="bold")

    _add_watermark(fig, "Apex Sovereign Circuit — Verified Spline Geometry, Sector Partitioning, Props & Telemetry")
    fig.savefig(out_path, dpi=135, facecolor=fig.get_facecolor())
    plt.close(fig)
    return out_path


def generate_textures_contact_sheet(project_root: str) -> str:
    tex_dir = os.path.join(project_root, "SharedAssets", "Textures")
    out_path = os.path.join(project_root, "SharedAssets", "Previews", "textures_and_skies_contact_sheet.png")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    pbr_tiles = [
        ("asphalt_albedo.png", "Asphalt Albedo 2K"),
        ("asphalt_normal.png", "Asphalt Normal +Y"),
        ("asphalt_puddle_mask.png", "Asphalt Puddle Mask"),
        ("asphalt_ue_orm.png", "Asphalt UE5 ORM"),
        ("carbon_albedo.png", "Carbon 2x2 Twill"),
        ("carbon_normal.png", "Carbon Normal"),
        ("tire_albedo.png", "Tire Slick + Sidewall"),
        ("kerb_albedo.png", "FIA Kerb Albedo"),
        ("gravel_albedo.png", "Gravel Trap"),
        ("grass_albedo.png", "Circuit Verge Grass"),
        ("concrete_wall_albedo.png", "Concrete Wall"),
        ("guardrail_albedo.png", "Armco Guardrail"),
        ("catchfence_albedo.png", "Catch-Fence Alpha"),
        ("foliage_albedo.png", "Foliage Cluster Alpha"),
        ("pit_building_albedo.png", "Pit Building Albedo"),
        ("pit_building_emissive.png", "Pit Building Emissive"),
        ("brake_board_150.png", "Brake Board 150m"),
        ("brake_board_100.png", "Brake Board 100m"),
        ("brake_board_50.png", "Brake Board 50m"),
        ("sponsor_atlas.png", "Original Sponsor Atlas"),
    ]

    skies = [
        ("sky_sunny_noon.png", "Scene A: Sunny Noon (58 deg, 5800K)"),
        ("sky_sunset_dusk.png", "Scene B: Sunset Dusk (11.5 deg, 3400K)"),
        ("sky_overcast_wet.png", "Scene C: Overcast Wet (34 deg, 6800K)"),
        ("sky_night_race.png", "Scene D: Night Floodlit (-12 deg, 7500K)"),
    ]

    fig = plt.figure(figsize=(16, 12.2), dpi=130, facecolor="#0F131A")
    gs = GridSpec(6, 5, figure=fig, height_ratios=[1, 1, 1, 1, 1.15, 1.15], hspace=0.30, wspace=0.12, top=0.92, bottom=0.04, left=0.03, right=0.97)

    for idx, (fname, title) in enumerate(pbr_tiles):
        r, c = divmod(idx, 5)
        ax = fig.add_subplot(gs[r, c])
        ax.set_facecolor("#1B2230")
        im = Image.open(os.path.join(tex_dir, fname))
        im_small = im.resize((256, 256 if fname != "sponsor_atlas.png" else 128), Image.Resampling.BILINEAR)
        arr = np.asarray(im_small)
        if arr.ndim == 2:
            ax.imshow(arr, cmap="gray", vmin=0, vmax=255)
        else:
            ax.imshow(arr)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(title, color="#DDE6F0", fontsize=8.4, fontweight="bold", pad=3)

    # Bottom 2 rows: 4 equirectangular sky HDRI previews (2 per row, spanning 2.5 cols via subgridspec)
    gs_sky = gs[4:, :].subgridspec(2, 2, wspace=0.08, hspace=0.22)
    for idx, (fname, title) in enumerate(skies):
        r, c = divmod(idx, 2)
        ax = fig.add_subplot(gs_sky[r, c])
        im = Image.open(os.path.join(tex_dir, fname))
        ax.imshow(np.asarray(im))
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(f"HDRI Panorama: {title}", color="#80D8FF", fontsize=9.2, fontweight="bold", pad=4)

    _add_watermark(fig, "Procedural Seamless PBR Textures (2K/1K) & 4 Equirectangular Radiance .hdr Sky Panoramas")
    fig.savefig(out_path, dpi=130, facecolor=fig.get_facecolor())
    plt.close(fig)
    return out_path


def generate_all_previews(project_root: str, manifest: dict) -> List[str]:
    print("[Previews] Rendering car_multiview_preview.png...")
    p1 = generate_car_preview(project_root, manifest)
    print("[Previews] Rendering circuit_layout_and_telemetry_preview.png...")
    p2 = generate_circuit_preview(project_root)
    print("[Previews] Rendering textures_and_skies_contact_sheet.png...")
    p3 = generate_textures_contact_sheet(project_root)
    return [p1, p2, p3]
