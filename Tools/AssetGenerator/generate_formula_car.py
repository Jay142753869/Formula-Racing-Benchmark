"""
Procedural 2026-Era Formula Racing Car Generator (LOD0, LOD1, LOD2).

Conforms strictly to Configs/coordinate_and_asset_spec.json:
- Length: 5.40 m (z in [-2.70, +2.70])
- Width: 1.90 m (x in [-0.95, +0.95])
- Height to T-Cam: 1.05 m
- Wheelbase: 3.40 m (front_axle_z = +1.70, rear_axle_z = -1.70)
- Wheel diameter: 0.72 m (radius = 0.36 m), front width 0.305 m, rear width 0.375 m
- Ground clearance: 0.035 m
- All 14 required aerodynamic & mechanical structural components sculpted with smooth
  lofted, revolved, and parallel-transport swept curved surfaces.
- Exact 8 material slot names from Configs/coordinate_and_asset_spec.json.
"""

from __future__ import annotations

import json
import math
import os
from typing import Dict, List, Tuple

import numpy as np

from mesh_io import (
    MeshBuilder,
    airfoil_profile_2d,
    circle_profile,
    export_both,
    superellipse_ring,
)


# Parametric tessellation presets calibrated to hit Configs/coordinate_and_asset_spec.json LOD budgets:
#   Body LOD0: [18000, 35000]  | Wheel LOD0: [2200, 4500]
#   Body LOD1: [ 6500, 13000]  | Wheel LOD1: [ 800, 1600]
#   Body LOD2: [ 1800,  4500]  | Wheel LOD2: [ 250,  600]
BODY_LOD_PARAMS = {
    0: {
        "nose_steps": 26,
        "nose_ring": 36,
        "cockpit_steps": 20,
        "cockpit_ring": 36,
        "engine_steps": 28,
        "engine_ring": 36,
        "sidepod_steps": 28,
        "sidepod_ring": 32,
        "wing_span": 30,
        "wing_chord": 14,
        "rwing_span": 22,
        "rwing_chord": 12,
        "halo_steps": 30,
        "halo_ring": 18,
        "tube_steps": 10,
        "tube_ring": 12,
        "floor_steps": 22,
        "diffuser_strakes": 5,
        "louvers": 7,
        "detail_level": 2,
    },
    1: {
        "nose_steps": 14,
        "nose_ring": 20,
        "cockpit_steps": 12,
        "cockpit_ring": 22,
        "engine_steps": 14,
        "engine_ring": 20,
        "sidepod_steps": 14,
        "sidepod_ring": 18,
        "wing_span": 16,
        "wing_chord": 8,
        "rwing_span": 12,
        "rwing_chord": 7,
        "halo_steps": 18,
        "halo_ring": 10,
        "tube_steps": 6,
        "tube_ring": 8,
        "floor_steps": 12,
        "diffuser_strakes": 5,
        "louvers": 4,
        "detail_level": 1,
    },
    2: {
        "nose_steps": 7,
        "nose_ring": 10,
        "cockpit_steps": 5,
        "cockpit_ring": 10,
        "engine_steps": 7,
        "engine_ring": 10,
        "sidepod_steps": 7,
        "sidepod_ring": 10,
        "wing_span": 6,
        "wing_chord": 4,
        "rwing_span": 5,
        "rwing_chord": 4,
        "halo_steps": 9,
        "halo_ring": 6,
        "tube_steps": 3,
        "tube_ring": 5,
        "floor_steps": 5,
        "diffuser_strakes": 3,
        "louvers": 0,
        "detail_level": 0,
    },
}

WHEEL_LOD_PARAMS = {
    0: {"radial_segs": 44, "tire_prof_detail": 2, "spokes": 10, "spoke_segs": 8, "has_caliper": True, "has_disc": True},
    1: {"radial_segs": 24, "tire_prof_detail": 1, "spokes": 8, "spoke_segs": 5, "has_caliper": True, "has_disc": True},
    2: {"radial_segs": 14, "tire_prof_detail": 0, "spokes": 0, "spoke_segs": 4, "has_caliper": False, "has_disc": False},
}


def _interp_curve(t: np.ndarray, knots_t: List[float], knots_v: List[float]) -> np.ndarray:
    """Smooth cubic-like monotone Hermite interpolation along normalized stations."""
    from scipy.interpolate import PchipInterpolator

    fn = PchipInterpolator(knots_t, knots_v)
    return fn(t)


def _add_nose_and_front_monocoque(mb: MeshBuilder, p: dict) -> None:
    """Sculpted tapered nose cone seamlessly transitioning into front monocoque bulkhead (z = +2.48 .. +0.62)."""
    z_knots = [0.62, 0.90, 1.25, 1.65, 2.05, 2.35, 2.48]
    rx_knots = [0.275, 0.255, 0.215, 0.168, 0.128, 0.088, 0.036]
    cy_knots = [0.345, 0.355, 0.340, 0.285, 0.215, 0.168, 0.150]
    ryt_knots = [0.210, 0.195, 0.165, 0.130, 0.088, 0.052, 0.022]
    ryb_knots = [0.235, 0.220, 0.190, 0.145, 0.085, 0.044, 0.018]
    n_knots = [2.8, 2.7, 2.6, 2.5, 2.4, 2.2, 2.0]

    zs = np.linspace(0.62, 2.48, p["nose_steps"])
    rxs = _interp_curve(zs, z_knots, rx_knots)
    cys = _interp_curve(zs, z_knots, cy_knots)
    ryts = _interp_curve(zs, z_knots, ryt_knots)
    rybs = _interp_curve(zs, z_knots, ryb_knots)
    ns = _interp_curve(zs, z_knots, n_knots)

    rings = []
    for z, rx, cy, ryt, ryb, ne in zip(zs, rxs, cys, ryts, rybs, ns):
        rings.append(superellipse_ring(0.0, cy, z, rx, ryt, ryb, n_exp=float(ne), segments=p["nose_ring"]))

    mb.add_loft(rings, material="MAT_CarPaint_Gloss", closed_ring=True, cap_start=True, cap_end=True, smooth=True)

    # Lower carbon aero keel & front wing twin mounting pylons (z = 2.05 .. 2.44)
    for side in (-1.0, 1.0):
        px = side * 0.068
        spine = np.array(
            [
                [px, 0.16, 2.26],
                [px * 1.15, 0.125, 2.34],
                [px * 1.25, 0.095, 2.42],
            ],
            dtype=np.float64,
        )
        prof = airfoil_profile_2d(0.022, 0.14, segments=max(6, p["tube_ring"]))
        mb.add_swept_tube(spine, prof, material="MAT_CarbonFiber", smooth=True, up_hint=(0, 0, 1))

    # Nose tip camera pods (LOD0 & LOD1)
    if p["detail_level"] >= 1:
        for side in (-1.0, 1.0):
            mb.add_box((side * 0.17, 0.30, 1.62), (0.075, 0.032, 0.13), "MAT_CarbonFiber", yaw_deg=side * 4.0)
            mb.add_box((side * 0.21, 0.30, 1.65), (0.025, 0.022, 0.035), "MAT_Metal_Dark")


def _add_cockpit_and_monocoque_tub(mb: MeshBuilder, p: dict) -> None:
    """
    Genuine recessed open cockpit tub (z = -0.15 .. +0.62) with rolled coaming lip,
    hollow carbon interior walls, contoured seat shell, headrest padding, and front aero screen.
    """
    zs = np.linspace(-0.15, 0.62, p["cockpit_steps"])
    # Open U-section cross-section traced clockwise from inner floor left -> inner wall ->
    # rolled top rim -> outer hull -> flat lower chassis belly -> outer right -> inner right -> floor
    outer_w_fn = lambda z: 0.285 - 0.015 * ((z + 0.15) / 0.77)
    rim_y_fn = lambda z: 0.66 - 0.105 * ((z + 0.15) / 0.77)  # slopes up from 0.555 front to 0.66 rear headrest
    inner_w_fn = lambda z: 0.205 - 0.020 * abs((z - 0.22) / 0.40)
    floor_y = 0.105
    tub_y = 0.155

    # Build sculpted outer monocoque U-shell + inner cockpit tub as two cleanly shaded surfaces
    # 1) Outer glossy monocoque sides & rolled top lip
    n_arc = max(12, p["cockpit_ring"] // 2)
    outer_rings = []
    inner_rings = []
    for z in zs:
        ow = outer_w_fn(z)
        ry = rim_y_fn(z)
        iw = inner_w_fn(z)
        # Closed C-ring representing cross section of the cockpit tub wall (solid thickness!)
        pts_ring = []
        # Bottom belly left -> right
        pts_ring.append((-ow * 0.85, floor_y, z))
        pts_ring.append((0.0, floor_y, z))
        pts_ring.append((ow * 0.85, floor_y, z))
        # Outer right hull curve up to rim
        for t in np.linspace(0.0, 1.0, max(4, n_arc // 3)):
            ang = -math.pi * 0.35 + t * (math.pi * 0.85)
            x = ow * (0.85 + 0.16 * math.sin(t * math.pi))
            y = floor_y + (ry - floor_y) * (0.5 - 0.5 * math.cos(t * math.pi))
            pts_ring.append((x, y, z))
        # Rolled right top lip into cockpit
        pts_ring.append(((ow + iw) * 0.5, ry + 0.015, z))
        pts_ring.append((iw, ry - 0.005, z))
        # Inner right wall down to tub floor
        pts_ring.append((iw * 0.96, (ry + tub_y) * 0.5, z))
        pts_ring.append((iw * 0.86, tub_y, z))
        # Inner tub floor across to left
        pts_ring.append((0.0, tub_y - 0.01, z))
        pts_ring.append((-iw * 0.86, tub_y, z))
        pts_ring.append((-iw * 0.96, (ry + tub_y) * 0.5, z))
        # Inner left wall up & rolled top lip
        pts_ring.append((-iw, ry - 0.005, z))
        pts_ring.append((-(ow + iw) * 0.5, ry + 0.015, z))
        # Outer left hull curve back down to bottom
        for t in np.linspace(1.0, 0.0, max(4, n_arc // 3)):
            x = -ow * (0.85 + 0.16 * math.sin(t * math.pi))
            y = floor_y + (ry - floor_y) * (0.5 - 0.5 * math.cos(t * math.pi))
            pts_ring.append((x, y, z))
        outer_rings.append(np.array(pts_ring, dtype=np.float64))

    mb.add_loft(outer_rings, material="MAT_CarPaint_Gloss", closed_ring=True, cap_start=True, cap_end=True, smooth=True)

    # Dark matte carbon cockpit rim collar & FIA U-shaped foam headrest surrounding driver helmet area
    hr_spine = []
    for t in np.linspace(-1.0, 1.0, max(9, p["cockpit_steps"])):
        ang = t * math.pi * 0.52
        x = 0.215 * math.sin(ang)
        z = -0.10 + 0.28 * (1.0 - math.cos(ang))
        y = 0.635 - 0.035 * abs(t)
        hr_spine.append([x, y, z])
    mb.add_swept_tube(
        np.array(hr_spine),
        circle_profile(0.036, 0.044, segments=max(6, p["tube_ring"])),
        material="MAT_CarPaint_Matte",
        smooth=True,
    )

    # Contoured carbon driver bucket seat reclining smoothly inside cockpit tub
    seat_zs = np.linspace(-0.08, 0.42, max(6, p["cockpit_steps"] // 2))
    seat_rings = []
    for z in seat_zs:
        u = (z + 0.08) / 0.50  # 0=shoulder backrest, 1=thigh support
        y_base = 0.52 * (1.0 - u) ** 1.6 + 0.165
        w = 0.165 - 0.02 * u
        ring = np.array(
            [
                [-w, y_base + 0.09, z],
                [-w * 0.85, y_base + 0.01, z],
                [0.0, y_base, z],
                [w * 0.85, y_base + 0.01, z],
                [w, y_base + 0.09, z],
                [w * 0.92, y_base + 0.10, z],
                [0.0, y_base + 0.018, z],
                [-w * 0.92, y_base + 0.10, z],
            ],
            dtype=np.float64,
        )
        seat_rings.append(ring)
    mb.add_loft(seat_rings, material="MAT_CarbonFiber", closed_ring=True, cap_start=True, cap_end=True, smooth=True)

    # Steering column shaft connecting cockpit bulkhead toward steering wheel hub [0, 0.50, 0.54]
    col_spine = np.array([[0.0, 0.46, 0.72], [0.0, 0.50, 0.55]], dtype=np.float64)
    mb.add_swept_tube(col_spine, circle_profile(0.018, 0.018, max(6, p["tube_ring"])), "MAT_Metal_Dark", smooth=True)

    # Curved tinted aero windscreen strip right ahead of cockpit opening (z = +0.60..+0.64)
    ws_spine = []
    for t in np.linspace(-1.0, 1.0, max(7, p["cockpit_steps"] // 2)):
        ws_spine.append([0.19 * t, 0.575 - 0.022 * t * t, 0.625 - 0.045 * t * t])
    mb.add_swept_tube(
        np.array(ws_spine),
        circle_profile(0.008, 0.024, max(6, p["tube_ring"] // 2 + 2)),
        material="MAT_Glass_Visor",
        smooth=True,
    )


def _add_halo(mb: MeshBuilder, p: dict) -> None:
    """Curved tubular 2026 Halo safety loop with central front titanium/carbon pylon & aero fairing."""
    # Main hoop from rear-left mount (-0.235, 0.675, -0.10) -> front apex (0, 0.725, +0.67) -> rear-right
    ts = np.linspace(-1.0, 1.0, p["halo_steps"])
    spine = []
    scales = []
    for t in ts:
        # Smooth horseshoe curve (clamp cos >= 0 to guarantee real coordinates)
        ang = t * math.pi * 0.49
        c_pos = max(0.0, math.cos(ang))
        x = 0.245 * math.sin(ang)
        z = -0.11 + 0.78 * (c_pos ** 0.85)
        y = 0.670 + 0.055 * (c_pos ** 1.1)
        spine.append([x, y, z])
        # Slightly wider aero cross-section along side cheeks
        scales.append([1.0 + 0.15 * abs(t), 0.92 + 0.12 * (1.0 - abs(t))])

    prof = airfoil_profile_2d(0.058, 0.036, segments=p["halo_ring"])
    mb.add_swept_tube(np.array(spine), prof, material="MAT_CarbonFiber", scales=np.array(scales), smooth=True)

    # Central front Halo pylon sweeping cleanly down to nose deck (z = +0.67 -> +0.76)
    pylon_spine = np.array(
        [
            [0.0, 0.722, 0.668],
            [0.0, 0.655, 0.712],
            [0.0, 0.585, 0.742],
            [0.0, 0.525, 0.758],
        ],
        dtype=np.float64,
    )
    pylon_prof = airfoil_profile_2d(0.022, 0.052, segments=max(6, p["halo_ring"]))
    mb.add_swept_tube(pylon_spine, pylon_prof, material="MAT_CarbonFiber", smooth=True, up_hint=(0, 0, 1))

    # Subtle matte aero fairing lip along top edge of Halo (LOD0 & LOD1)
    if p["detail_level"] >= 1:
        lip_spine = np.array(spine) + np.array([0.0, 0.022, -0.008])
        mb.add_swept_tube(
            lip_spine[2:-2],
            circle_profile(0.012, 0.007, max(6, p["halo_ring"] // 2)),
            material="MAT_CarPaint_Matte",
            smooth=True,
        )


def _add_airbox_engine_cover_sharkfin_tcam(mb: MeshBuilder, p: dict) -> None:
    """Overhead airbox roll hoop, sculpted tapered engine cover, shark fin, T-Cam pod (top y = 1.05m), and exhaust."""
    # Engine cover spine from behind cockpit (z = -0.14) back to rear crash/gearbox cannon (z = -2.42)
    # Smoothly sweeps upward from cockpit headrest (z=-0.06, y=0.66) to roll-hoop airbox peak (z=-0.26, y=0.96)
    # so there is no abrupt flat wall behind the driver's helmet!
    z_knots = [-2.42, -2.05, -1.60, -1.10, -0.60, -0.34, -0.22, -0.12, -0.05]
    rx_knots = [0.068, 0.095, 0.145, 0.215, 0.262, 0.274, 0.278, 0.275, 0.262]
    cy_knots = [0.400, 0.415, 0.445, 0.505, 0.555, 0.585, 0.580, 0.520, 0.435]
    ryt_knots = [0.095, 0.155, 0.235, 0.305, 0.355, 0.375, 0.365, 0.255, 0.185]  # peaks at y = 0.585+0.375 = 0.960 m
    ryb_knots = [0.165, 0.260, 0.330, 0.395, 0.445, 0.475, 0.470, 0.410, 0.325]
    n_knots = [2.2, 2.2, 2.3, 2.4, 2.5, 2.6, 2.6, 2.7, 2.8]

    zs = np.linspace(-2.42, -0.05, p["engine_steps"])
    rxs = _interp_curve(zs, z_knots, rx_knots)
    cys = _interp_curve(zs, z_knots, cy_knots)
    ryts = _interp_curve(zs, z_knots, ryt_knots)
    rybs = _interp_curve(zs, z_knots, ryb_knots)
    ns = _interp_curve(zs, z_knots, n_knots)

    rings = []
    for z, rx, cy, ryt, ryb, ne in zip(zs, rxs, cys, ryts, rybs, ns):
        # Taper upper dorsal ridge sharper toward rear for authentic F1 engine-cover shoulder
        ring = superellipse_ring(0.0, cy, z, rx, ryt, ryb, n_exp=float(ne), segments=p["engine_ring"])
        # Pinch top half narrower on rear half
        rear_t = np.clip((-0.40 - z) / 1.80, 0.0, 1.0)
        top_mask = ring[:, 1] > cy
        if np.any(top_mask):
            frac = np.clip((ring[top_mask, 1] - cy) / max(ryt, 0.05), 0.0, 1.0)
            ring[top_mask, 0] *= 1.0 - 0.48 * rear_t * (frac ** 1.3)
        rings.append(ring)

    mb.add_loft(rings, material="MAT_CarPaint_Gloss", closed_ring=True, cap_start=True, cap_end=True, smooth=True)

    # Recessed dark carbon airbox intake scoop face cleanly protruding forward at roll hoop peak (z = -0.17..-0.34)
    in_rings = [
        superellipse_ring(0.0, 0.855, -0.175, 0.105, 0.088, 0.072, n_exp=2.2, segments=max(10, p["engine_ring"] // 2)),
        superellipse_ring(0.0, 0.850, -0.225, 0.090, 0.074, 0.062, n_exp=2.2, segments=max(10, p["engine_ring"] // 2)),
        superellipse_ring(0.0, 0.840, -0.330, 0.060, 0.048, 0.046, n_exp=2.0, segments=max(10, p["engine_ring"] // 2)),
    ]
    mb.add_loft(in_rings, material="MAT_CarbonFiber", closed_ring=True, cap_start=False, cap_end=True, smooth=True)

    # Sculpted aerodynamic Shark Fin along engine cover dorsal spine (z = -0.45 .. -1.82)
    fin_zs = np.linspace(-1.82, -0.45, max(5, p["engine_steps"] // 3))
    fin_rings = []
    for z in fin_zs:
        u = (z + 1.82) / 1.37  # 0=rear tip, 1=front blend behind airbox
        y_top = 0.76 + 0.175 * (u ** 0.65)
        y_bot = 0.56 + 0.27 * u
        hw = 0.011 + 0.006 * u
        fin_rings.append(
            np.array(
                [
                    [-hw, y_bot, z],
                    [-hw * 0.45, y_top, z],
                    [hw * 0.45, y_top, z],
                    [hw, y_bot, z],
                ],
                dtype=np.float64,
            )
        )
    mb.add_loft(fin_rings, material="MAT_CarPaint_Matte", closed_ring=True, cap_start=True, cap_end=True, smooth=False)

    # T-Cam vertical aero pylon & horizontal T-Cam pod peaking at EXACT height_to_tcam = 1.050 m (z = -0.35)!
    pylon_spine = np.array([[0.0, 0.94, -0.35], [0.0, 1.032, -0.35]], dtype=np.float64)
    mb.add_swept_tube(
        pylon_spine,
        airfoil_profile_2d(0.016, 0.068, max(6, p["tube_ring"])),
        material="MAT_CarbonFiber",
        smooth=True,
        up_hint=(0, 0, 1),
    )
    # Horizontal T-Cam crossbar: y in [1.022, 1.050] -> exact 1.050 m top!
    tbar_spine = np.array([[-0.145, 1.036, -0.35], [0.0, 1.036, -0.35], [0.145, 1.036, -0.35]], dtype=np.float64)
    mb.add_swept_tube(
        tbar_spine,
        circle_profile(0.028, 0.014, max(6, p["tube_ring"])),
        material="MAT_CarPaint_Matte",
        smooth=True,
        up_hint=(0, 1, 0),
    )
    # Dual forward-facing camera lens bezels on T-Cam tips
    for side in (-1.0, 1.0):
        mb.add_box((side * 0.135, 1.036, -0.318), (0.022, 0.020, 0.016), "MAT_Metal_Dark")

    # Central titanium exhaust tailpipe & rear crash structure
    ex_prof = np.array(
        [
            [-2.35, 0.052],
            [-2.54, 0.050],
            [-2.54, 0.041],
            [-2.38, 0.041],
        ],
        dtype=np.float64,
    )
    mb.add_revolve(ex_prof, segments=max(10, p["tube_ring"] + 4), material="MAT_Metal_Dark", axis="z", center=(0.0, 0.44, 0.0))


def _add_sculpted_sidepods(mb: MeshBuilder, p: dict) -> None:
    """
    Deep-undercut 2026 downwash sidepods with crisp forward-facing radiator intake lip,
    deep sculpted lower undercut channel, wide smooth shoulders merging into engine cover,
    tight Coke-bottle rear downwash ramp, and cooling louver gills.
    """
    z_knots = [-1.62, -1.25, -0.80, -0.30, 0.12, 0.34, 0.43]
    cx_knots = [0.21, 0.28, 0.39, 0.45, 0.46, 0.45, 0.44]
    rx_knots = [0.07, 0.15, 0.25, 0.29, 0.28, 0.25, 0.21]
    cy_knots = [0.25, 0.31, 0.39, 0.45, 0.48, 0.50, 0.51]
    ryt_knots = [0.09, 0.14, 0.185, 0.185, 0.170, 0.145, 0.105]
    ryb_knots = [0.09, 0.15, 0.21, 0.21, 0.175, 0.115, 0.065]  # high undercut under front intake!

    zs = np.linspace(-1.62, 0.43, p["sidepod_steps"])
    cxs = _interp_curve(zs, z_knots, cx_knots)
    rxs = _interp_curve(zs, z_knots, rx_knots)
    cys = _interp_curve(zs, z_knots, cy_knots)
    ryts = _interp_curve(zs, z_knots, ryt_knots)
    rybs = _interp_curve(zs, z_knots, ryb_knots)

    for side in (-1.0, 1.0):
        rings = []
        for z, cx, rx, cy, ryt, ryb in zip(zs, cxs, rxs, cys, ryts, rybs):
            ring = superellipse_ring(side * cx, cy, z, rx, ryt, ryb, n_exp=3.0, segments=p["sidepod_ring"])
            # Sculpt concave lower outer undercut channel sweeping under intake back along floor edge
            undercut_zone = max(0.0, 1.0 - abs(z + 0.08) / 0.65)
            if undercut_zone > 0.0:
                lower_outer = (ring[:, 1] < cy - 0.01) & (side * ring[:, 0] > cx - 0.02)
                if np.any(lower_outer):
                    d_y = np.clip((cy - ring[lower_outer, 1]) / max(ryb, 0.05), 0.0, 1.0)
                    ring[lower_outer, 0] -= side * 0.135 * undercut_zone * (d_y ** 1.15)
            # Blend inner side deeply into monocoque centerline so sidepod shoulder merges seamlessly!
            if side > 0:
                ring[:, 0] = np.maximum(ring[:, 0], 0.14)
            else:
                ring[:, 0] = np.minimum(ring[:, 0], -0.14)
            rings.append(ring)

        mb.add_loft(rings, material="MAT_CarPaint_Gloss", closed_ring=True, cap_start=True, cap_end=False, smooth=True)

        # Forward-facing dark carbon radiator intake cowl & recessed throat (open at z = +0.445!)
        in_rings = [
            superellipse_ring(side * 0.45, 0.495, 0.445, 0.185, 0.088, 0.070, n_exp=3.0, segments=max(10, p["sidepod_ring"] // 2)),
            superellipse_ring(side * 0.45, 0.488, 0.360, 0.160, 0.074, 0.060, n_exp=2.8, segments=max(10, p["sidepod_ring"] // 2)),
            superellipse_ring(side * 0.44, 0.470, 0.220, 0.120, 0.054, 0.050, n_exp=2.4, segments=max(10, p["sidepod_ring"] // 2)),
        ]
        mb.add_loft(in_rings, material="MAT_CarbonFiber", closed_ring=True, cap_start=False, cap_end=True, smooth=True)

        # Upper overbite aero brow lip extending ahead of radiator intake (z = +0.52)
        brow_spine = np.array(
            [
                [side * 0.27, 0.575, 0.43],
                [side * 0.46, 0.590, 0.525],
                [side * 0.64, 0.562, 0.455],
            ],
            dtype=np.float64,
        )
        mb.add_swept_tube(
            brow_spine,
            airfoil_profile_2d(0.068, 0.016, max(6, p["tube_ring"])),
            material="MAT_CarPaint_Matte",
            smooth=True,
            up_hint=(0, 1, 0),
        )

        # Lower matte carbon sidepod undercut floor-seal skirt
        if p["detail_level"] >= 1:
            skirt_spine = np.array(
                [
                    [side * 0.52, 0.22, 0.28],
                    [side * 0.56, 0.19, -0.25],
                    [side * 0.44, 0.17, -0.90],
                    [side * 0.27, 0.18, -1.45],
                ],
                dtype=np.float64,
            )
            mb.add_swept_tube(skirt_spine, circle_profile(0.035, 0.055, max(6, p["tube_ring"])), "MAT_CarPaint_Matte", smooth=True)

        # Cooling louver gills along upper downwash deck (LOD0 & LOD1)
        if p["louvers"] > 0:
            for k in range(p["louvers"]):
                u = k / max(1, p["louvers"] - 1)
                lz = -0.20 - u * 0.85
                ly = 0.58 - u * 0.17
                lx = side * (0.45 - u * 0.13)
                mb.add_box(
                    (lx, ly, lz),
                    (0.145, 0.014, 0.042),
                    material="MAT_CarbonFiber",
                    pitch_deg=18.0,
                    yaw_deg=-side * 12.0,
                )


def _add_front_wing(mb: MeshBuilder, p: dict) -> None:
    """
    2026 Multi-element front wing (width exact 1.90 m, x in [-0.95, +0.95], leading edge z = +2.70):
    - Swept spoon mainplane
    - 3 cambered upper flap elements with real slot gaps
    - Sculpted curved endplates + footplates + outer S-curved diveplane winglets
    """
    xs = np.linspace(-0.922, 0.922, p["wing_span"])

    # Element 0: Mainplane (swept forward at center to exact z = +2.700 m, curving back to +2.45 at tips)
    st_main = []
    for x in xs:
        ax = abs(x) / 0.942
        z_le = 2.700 - 0.23 * (ax ** 1.65)
        y_base = 0.068 + 0.022 * (ax ** 1.4)  # subtle central spoon dip
        chord = 0.26 - 0.045 * (ax ** 1.5)
        st_main.append(
            {
                "x": x,
                "y": y_base,
                "z_le": z_le,
                "chord": chord,
                "thickness": 0.024,
                "camber": -0.018,
                "aoa_deg": 4.0 + 4.0 * ax,
            }
        )
    mb.add_airfoil_wing(st_main, material="MAT_CarbonFiber", chord_samples=p["wing_chord"], smooth=True)

    # Elements 1, 2, 3: Multi-element swept glossy/matte flaps stacked behind mainplane
    flap_defs = [
        # (z_offset, y_offset, chord_center, aoa_base, mat)
        (-0.20, 0.032, 0.145, 13.0, "MAT_CarPaint_Gloss"),
        (-0.33, 0.072, 0.125, 22.0, "MAT_CarPaint_Gloss"),
        (-0.44, 0.122, 0.105, 31.0, "MAT_CarPaint_Matte"),
    ]
    n_flaps = 3 if p["detail_level"] >= 1 else 2
    for fidx in range(n_flaps):
        z_off, y_off, c0, aoa0, mat = flap_defs[fidx]
        # Flaps split left and right of nose cone center (avoid slicing right through nose tip)
        for side in (-1.0, 1.0):
            f_xs = np.linspace(0.08, 0.918, max(5, p["wing_span"] // 2)) * side
            if side < 0:
                f_xs = f_xs[::-1]
            sts = []
            for x in f_xs:
                ax = abs(x) / 0.942
                z_le = 2.700 - 0.21 * (ax ** 1.55) + z_off
                # Subtle outwash drop near outer endplate tip
                tip_drop = 0.028 * (max(0.0, ax - 0.65) / 0.35) ** 1.5
                y_base = 0.068 + y_off + 0.018 * ax - tip_drop
                chord = c0 * (1.0 - 0.22 * (ax ** 1.8))
                sts.append(
                    {
                        "x": x,
                        "y": y_base,
                        "z_le": z_le,
                        "chord": chord,
                        "thickness": 0.015,
                        "camber": -0.014,
                        "aoa_deg": aoa0 - 7.0 * ax,
                    }
                )
            mb.add_airfoil_wing(sts, material=mat, chord_samples=max(5, p["wing_chord"] - 2), smooth=True)

    # Sculpted curved front wing endplates (exact outer boundary x = +/-0.950 m -> total width 1.900 m!)
    for side in (-1.0, 1.0):
        ep_steps = max(6, p["wing_span"] // 3)
        ep_rings = []
        for k in range(ep_steps):
            u = k / (ep_steps - 1)  # 0=leading edge, 1=trailing edge
            z = 2.48 - u * 0.56  # z = 2.48 -> 1.92 (stays outside front tire x > 0.935)
            # Swept curved endplate silhouette rising gracefully toward rear
            y_bot = 0.058 + 0.010 * u
            y_top = 0.145 + 0.225 * (u ** 0.72)
            # Subtle outward S-flare toward top edge
            x_bot = side * 0.934
            x_top = side * 0.950
            thick = 0.014
            ring = np.array(
                [
                    [x_bot - side * thick, y_bot, z],
                    [x_bot, y_bot, z],
                    [x_top, y_top, z],
                    [x_top - side * thick, y_top, z],
                ],
                dtype=np.float64,
            )
            ep_rings.append(ring)
        mb.add_loft(ep_rings, material="MAT_CarPaint_Gloss", closed_ring=True, cap_start=True, cap_end=True, smooth=False)

        # Lower carbon footplate & outer S-curved diveplane winglet (strictly within +/-0.950 m)
        fp_spine = np.array(
            [[side * 0.922, 0.062, 2.47], [side * 0.928, 0.065, 2.20], [side * 0.930, 0.072, 1.94]],
            dtype=np.float64,
        )
        mb.add_swept_tube(fp_spine, circle_profile(0.018, 0.008, max(6, p["tube_ring"])), "MAT_CarbonFiber", smooth=True)

        if p["detail_level"] >= 1:
            dp_spine = np.array(
                [
                    [side * 0.936, 0.125, 2.38],
                    [side * 0.938, 0.175, 2.22],
                    [side * 0.936, 0.245, 2.04],
                ],
                dtype=np.float64,
            )
            mb.add_swept_tube(
                dp_spine,
                airfoil_profile_2d(0.024, 0.009, max(6, p["tube_ring"])),
                material="MAT_CarbonFiber",
                smooth=True,
                up_hint=(0, 1, 0),
            )


def _add_floor_and_diffuser(mb: MeshBuilder, p: dict) -> None:
    """
    Stepped Venturi ground-effect floor (ground clearance exact 0.035 m), floor edge wings,
    Venturi tunnel inlet strakes, multi-strake rear diffuser (trailing edge z = -2.68), and FIA rain light.
    """
    # Floor planform stations z from -2.12 (ahead of diffuser ramp) to +0.86 (Venturi bib)
    z_knots = [-2.12, -1.65, -1.25, -1.05, -0.50, 0.25, 0.65, 0.86]
    # Narrow cleanly around rear tires (-1.25..-2.12) while spanning +/-0.80 m alongside sidepods
    w_knots = [0.50, 0.52, 0.55, 0.78, 0.80, 0.79, 0.72, 0.26]
    y_bot_knots = [0.042, 0.038, 0.035, 0.035, 0.035, 0.035, 0.045, 0.055]  # exact 0.035 m ground clearance!

    zs = np.linspace(-2.12, 0.86, p["floor_steps"])
    ws = _interp_curve(zs, z_knots, w_knots)
    ybs = _interp_curve(zs, z_knots, y_bot_knots)

    # Stepped floor cross-section (central reference plank at 0.035m, stepped outer Venturi tunnels at +0.055m)
    rings = []
    for z, hw, yb in zip(zs, ws, ybs):
        pw = min(0.24, hw * 0.5)
        y_step = yb + 0.032
        y_top = y_step + 0.028
        ring = np.array(
            [
                [-hw, y_step, z],
                [-pw, yb, z],
                [pw, yb, z],
                [hw, y_step, z],
                [hw, y_top, z],
                [pw, y_top + 0.015, z],
                [-pw, y_top + 0.015, z],
                [-hw, y_top, z],
            ],
            dtype=np.float64,
        )
        rings.append(ring)
    mb.add_loft(rings, material="MAT_CarbonFiber", closed_ring=True, cap_start=True, cap_end=True, smooth=False)

    # Rolled floor edge wing blades + Venturi inlet fences
    for side in (-1.0, 1.0):
        ew_spine = np.array(
            [
                [side * 0.75, 0.095, 0.58],
                [side * 0.815, 0.090, 0.10],
                [side * 0.818, 0.088, -0.55],
                [side * 0.795, 0.092, -1.02],
            ],
            dtype=np.float64,
        )
        mb.add_swept_tube(ew_spine, airfoil_profile_2d(0.050, 0.012, max(6, p["tube_ring"])), "MAT_CarbonFiber", smooth=True)

        # Curved Venturi inlet fence blades at front of floor (z = 0.42..0.76)
        if p["detail_level"] >= 1:
            for fx_off in (0.36, 0.54):
                fence_pts = np.array(
                    [
                        [side * (fx_off - 0.03), 0.155, 0.72],
                        [side * fx_off, 0.150, 0.58],
                        [side * (fx_off + 0.06), 0.135, 0.40],
                    ],
                    dtype=np.float64,
                )
                mb.add_swept_tube(
                    fence_pts,
                    circle_profile(0.006, 0.075, max(6, p["tube_ring"] // 2 + 2)),
                    material="MAT_CarbonFiber",
                    smooth=False,
                    up_hint=(0, 1, 0),
                )

    # Swept upward multi-strake Rear Diffuser (z = -2.05 -> -2.66, y ramps from 0.042 up to 0.31)
    diff_zs = np.linspace(-2.66, -2.05, max(6, p["floor_steps"] // 2))
    diff_rings = []
    for z in diff_zs:
        u = (-2.05 - z) / 0.61  # 0=front throat, 1=rear exit
        y_roof = 0.055 + 0.255 * (u ** 1.35)
        hw = 0.495 - 0.025 * u
        diff_rings.append(
            np.array(
                [
                    [-hw, y_roof - 0.025, z],
                    [0.0, y_roof, z],
                    [hw, y_roof - 0.025, z],
                    [hw, y_roof + 0.025, z],
                    [0.0, y_roof + 0.042, z],
                    [-hw, y_roof + 0.025, z],
                ],
                dtype=np.float64,
            )
        )
    mb.add_loft(diff_rings, material="MAT_CarbonFiber", closed_ring=True, cap_start=True, cap_end=True, smooth=False)

    # Vertical diffuser strakes & outer side skirts (strictly >= 0.035m ground clearance!)
    n_strakes = p["diffuser_strakes"]
    strake_xs = np.linspace(-0.46, 0.46, n_strakes)
    for sx in strake_xs:
        mb.add_box((sx, 0.165, -2.38), (0.014, 0.14, 0.50), "MAT_CarbonFiber", pitch_deg=-11.0)

    # Central rear crash impact attenuator housing + glowing vertical FIA Rain Light!
    mb.add_box((0.0, 0.34, -2.48), (0.11, 0.15, 0.30), "MAT_CarbonFiber")
    mb.add_box((0.0, 0.34, -2.635), (0.058, 0.125, 0.018), "MAT_Emissive_RainLight")


def _add_rear_wing(mb: MeshBuilder, p: dict) -> None:
    """
    2026 Rear wing assembly (trailing edge z = -2.700 m exact, span +/-0.50 m):
    - Curved spoon mainplane airfoil
    - Distinct upper DRS flap airfoil + DRS central actuator pod
    - Lower dual-element beam wing
    - Swept curved endplates seamlessly wrapping into mainplane tips
    - Dual curved swan-neck mounting pylons
    """
    xs = np.linspace(-0.49, 0.49, p["rwing_span"])

    # Mainplane (curved spoon dip in middle for high central downforce)
    st_main = []
    for x in xs:
        ax = abs(x) / 0.49
        y_base = 0.725 + 0.045 * (ax ** 2.0)
        chord = 0.255 - 0.035 * (ax ** 1.6)
        st_main.append(
            {
                "x": x,
                "y": y_base,
                "z_le": -2.26 + 0.02 * ax,
                "chord": chord,
                "thickness": 0.028,
                "camber": -0.026,
                "aoa_deg": 18.0 - 4.0 * ax,
            }
        )
    mb.add_airfoil_wing(st_main, material="MAT_CarbonFiber", chord_samples=p["rwing_chord"], smooth=True)

    # DRS upper flap (reaches exact rear length boundary z = -2.700 m!)
    st_drs = []
    for x in xs:
        ax = abs(x) / 0.49
        y_base = 0.855 + 0.022 * (ax ** 2.0)
        st_drs.append(
            {
                "x": x,
                "y": y_base,
                "z_le": -2.490,
                "chord": 0.230,  # rotated trailing edge lands cleanly at z = -2.700 m!
                "thickness": 0.018,
                "camber": -0.016,
                "aoa_deg": 24.0 - 3.0 * ax,
            }
        )
    mb.add_airfoil_wing(st_drs, material="MAT_CarPaint_Gloss", chord_samples=max(4, p["rwing_chord"] - 1), smooth=True)

    # Lower Beam Wing (feeds diffuser extraction, y = 0.40..0.48)
    st_beam = []
    for x in xs:
        ax = abs(x) / 0.49
        st_beam.append(
            {
                "x": x,
                "y": 0.42 + 0.025 * ax,
                "z_le": -2.30,
                "chord": 0.22,
                "thickness": 0.018,
                "camber": -0.018,
                "aoa_deg": 14.0,
            }
        )
    mb.add_airfoil_wing(st_beam, material="MAT_CarbonFiber", chord_samples=max(4, p["rwing_chord"] - 3), smooth=True)

    # Central DRS hydraulic actuator pod
    drs_rings = [
        superellipse_ring(0.0, 0.84, -2.23, 0.026, 0.055, 0.045, 2.2, max(8, p["tube_ring"])),
        superellipse_ring(0.0, 0.84, -2.42, 0.030, 0.062, 0.048, 2.2, max(8, p["tube_ring"])),
        superellipse_ring(0.0, 0.86, -2.56, 0.016, 0.035, 0.030, 2.0, max(8, p["tube_ring"])),
    ]
    mb.add_loft(drs_rings, material="MAT_CarbonFiber", closed_ring=True, cap_start=True, cap_end=True, smooth=True)

    # Swept 2026 Rear Wing Endplates (smooth tapering contour from upper wing down to beam wing)
    for side in (-1.0, 1.0):
        ep_ys = np.linspace(0.36, 0.94, max(6, p["rwing_span"] // 2))
        ep_rings = []
        for y in ep_ys:
            u = (y - 0.36) / 0.58  # 0=bottom beam wing, 1=top DRS tip
            z_front = -2.22 - 0.06 * (1.0 - u)
            z_back = -2.58 - 0.11 * (u ** 0.7)  # sweeps back toward -2.69 at top
            x_outer = side * (0.455 + 0.048 * (u ** 0.6))
            thick = 0.015
            ep_rings.append(
                np.array(
                    [
                        [x_outer - side * thick, y, z_front],
                        [x_outer, y, z_front],
                        [x_outer, y, z_back],
                        [x_outer - side * thick, y, z_back],
                    ],
                    dtype=np.float64,
                )
            )
        mb.add_loft(ep_rings, material="MAT_CarPaint_Gloss", closed_ring=True, cap_start=True, cap_end=True, smooth=False)

    # Dual curved Swan-Neck Mounting Pylons arching over mainplane leading edge
    for side in (-1.0, 1.0):
        px = side * 0.055
        swan = np.array(
            [
                [px, 0.44, -2.36],
                [px, 0.64, -2.28],
                [px, 0.79, -2.20],
                [px, 0.81, -2.30],
                [px, 0.76, -2.36],
            ],
            dtype=np.float64,
        )
        mb.add_swept_tube(
            swan,
            airfoil_profile_2d(0.014, 0.052, max(6, p["tube_ring"])),
            material="MAT_CarbonFiber",
            smooth=True,
            up_hint=(0, 0, 1),
        )


def _add_wing_mirrors(mb: MeshBuilder, p: dict) -> None:
    """Aerodynamic wing mirrors positioned at (+/-0.46, 0.60, +0.78) so visible inside Cockpit Eye FOV."""
    for side in (-1.0, 1.0):
        # Teardrop mirror housing lofted along X
        h_xs = np.linspace(0.40, 0.53, max(5, p["tube_steps"])) * side
        if side < 0:
            h_xs = h_xs[::-1]
        rings = []
        for x in h_xs:
            u = (abs(x) - 0.40) / 0.13
            env = math.sin(u * math.pi) ** 0.45 * 0.85 + 0.15
            # Cross-section in YZ plane
            ang = np.linspace(0.0, 2.0 * math.pi, max(8, p["tube_ring"]), endpoint=False)
            y = 0.60 + 0.026 * env * np.sin(ang)
            z = 0.78 + 0.058 * env * np.cos(ang)
            rings.append(np.column_stack([np.full_like(y, x), y, z]))
        mb.add_loft(rings, material="MAT_CarPaint_Gloss", closed_ring=True, cap_start=True, cap_end=True, smooth=True)

        # Reflective glass mirror lens facing driver (-Z)
        mb.add_box((side * 0.465, 0.60, 0.728), (0.105, 0.038, 0.008), "MAT_Glass_Visor", yaw_deg=-side * 12.0)

        # Primary chassis stalk + outer sidepod vertical stay
        stalk1 = np.array(
            [[side * 0.245, 0.525, 0.79], [side * 0.35, 0.555, 0.79], [side * 0.43, 0.592, 0.785]],
            dtype=np.float64,
        )
        mb.add_swept_tube(stalk1, airfoil_profile_2d(0.035, 0.010, max(6, p["tube_ring"])), "MAT_CarbonFiber", smooth=True)
        if p["detail_level"] >= 1:
            stalk2 = np.array([[side * 0.49, 0.555, 0.68], [side * 0.49, 0.590, 0.76]], dtype=np.float64)
            mb.add_swept_tube(stalk2, airfoil_profile_2d(0.028, 0.008, max(6, p["tube_ring"])), "MAT_CarbonFiber", smooth=True)


def _add_double_wishbone_suspension(mb: MeshBuilder, p: dict) -> None:
    """
    Front (z=+1.70) and rear (z=-1.70) double-wishbone airfoil suspension arms,
    pushrods/pullrods, tie-rods, brake duct scoops, and wheel hub uprights.
    """
    arm_prof = airfoil_profile_2d(0.044, 0.014, segments=max(6, p["tube_ring"]))
    rod_prof = circle_profile(0.012, 0.012, segments=max(6, p["tube_ring"]))

    def add_strut(p0, p1, prof, mat="MAT_CarbonFiber"):
        pts = np.linspace(np.array(p0, dtype=np.float64), np.array(p1, dtype=np.float64), max(2, p["tube_steps"] // 2))
        mb.add_swept_tube(pts, prof, material=mat, smooth=True)

    for side in (-1.0, 1.0):
        # --- FRONT SUSPENSION (front_axle_z = +1.70, upright x = +/-0.605) ---
        ux_f = side * 0.605
        # Upper wishbone (front & rear legs)
        add_strut((side * 0.16, 0.405, 1.90), (ux_f, 0.465, 1.71), arm_prof)
        add_strut((side * 0.18, 0.395, 1.38), (ux_f, 0.465, 1.69), arm_prof)
        # Lower wishbone (front & rear legs)
        add_strut((side * 0.14, 0.195, 1.88), (ux_f, 0.245, 1.71), arm_prof)
        add_strut((side * 0.16, 0.190, 1.34), (ux_f, 0.245, 1.69), arm_prof)
        # Diagonal pullrod & steering track-rod
        add_strut((side * 0.16, 0.215, 1.56), (ux_f, 0.455, 1.70), rod_prof, "MAT_CarbonFiber")
        add_strut((side * 0.15, 0.265, 1.74), (ux_f, 0.295, 1.74), rod_prof, "MAT_Metal_Dark")
        # Front wheel upright & carbon brake duct scoop
        mb.add_box((ux_f, 0.36, 1.70), (0.065, 0.23, 0.18), "MAT_Metal_Dark")
        if p["detail_level"] >= 1:
            mb.add_box((side * 0.565, 0.38, 1.76), (0.055, 0.14, 0.12), "MAT_CarbonFiber", yaw_deg=side * 8.0)

        # --- REAR SUSPENSION (rear_axle_z = -1.70, upright x = +/-0.575) ---
        ux_r = side * 0.575
        # Upper wishbone
        add_strut((side * 0.14, 0.435, -1.50), (ux_r, 0.475, -1.69), arm_prof)
        add_strut((side * 0.12, 0.415, -1.96), (ux_r, 0.475, -1.71), arm_prof)
        # Lower wishbone
        add_strut((side * 0.16, 0.220, -1.46), (ux_r, 0.235, -1.69), arm_prof)
        add_strut((side * 0.14, 0.215, -1.98), (ux_r, 0.235, -1.71), arm_prof)
        # Pushrod & half-shaft drive axle
        add_strut((side * 0.13, 0.440, -1.62), (ux_r, 0.245, -1.70), rod_prof, "MAT_CarbonFiber")
        add_strut((side * 0.14, 0.360, -1.70), (ux_r + side * 0.04, 0.360, -1.70), rod_prof, "MAT_Metal_Dark")
        # Rear upright & brake duct cake-tin fairing
        mb.add_box((ux_r, 0.36, -1.70), (0.070, 0.24, 0.20), "MAT_Metal_Dark")
        if p["detail_level"] >= 1:
            mb.add_box((side * 0.535, 0.39, -1.64), (0.055, 0.13, 0.11), "MAT_CarbonFiber", yaw_deg=-side * 6.0)


def build_formula_car_body(lod: int) -> MeshBuilder:
    """Build complete sculpted 2026 Formula Racing Car body at given LOD (0, 1, or 2)."""
    p = BODY_LOD_PARAMS[lod]
    mb = MeshBuilder(f"formula_car_body_lod{lod}", has_vertex_colors=False)
    _add_nose_and_front_monocoque(mb, p)
    _add_cockpit_and_monocoque_tub(mb, p)
    _add_halo(mb, p)
    _add_airbox_engine_cover_sharkfin_tcam(mb, p)
    _add_sculpted_sidepods(mb, p)
    _add_front_wing(mb, p)
    _add_floor_and_diffuser(mb, p)
    _add_rear_wing(mb, p)
    _add_wing_mirrors(mb, p)
    _add_double_wishbone_suspension(mb, p)
    return mb


def build_formula_wheel(width_m: float, radius_m: float, lod: int, tag: str) -> MeshBuilder:
    """
    Build independent 18-inch Formula wheel assembly centered at local (0, 0, 0),
    rotation axis = X, diameter = 0.72 m (radius = 0.36 m):
    - Profiled slick tire torus (mapped cleanly to tire_albedo.png sidewall + tread bands)
    - 18-inch alloy rim barrel + multi-spoke Y-spoke spider + recessed hub
    - Central anodized locking wheel nut
    - Ventilated carbon-ceramic brake disc + multi-piston brake caliper (LOD0 & LOD1)
    """
    p = WHEEL_LOD_PARAMS[lod]
    mb = MeshBuilder(f"formula_wheel_{tag}_lod{lod}", has_vertex_colors=False)

    hw = width_m * 0.5
    r_outer = radius_m  # 0.360 m
    r_rim = 0.228  # 18-inch rim outer bead radius (~0.2286 m)
    r_inner_barrel = 0.205
    segs = p["radial_segs"]

    # 1) Profiled slick tire cross-section [(axial_x, radius), ...] + explicit V coordinates
    # Outer face is +x (sidewall v in [0.56, 0.96]), tread crown (v in [0.05, 0.45]), inner face -x
    if p["tire_prof_detail"] == 2:
        # Smooth high-resolution rounded shoulder & bulged sidewall profile
        prof = [
            (hw * 0.86, r_rim, 0.55),
            (hw * 0.94, r_rim + 0.028, 0.65),
            (hw * 1.00, r_rim + 0.066, 0.79),  # mid sidewall (compound stripe!)
            (hw * 0.985, r_rim + 0.102, 0.90),
            (hw * 0.93, r_outer - 0.014, 0.97),
            (hw * 0.84, r_outer - 0.002, 0.05),
            (hw * 0.45, r_outer, 0.16),
            (0.0, r_outer, 0.25),
            (-hw * 0.45, r_outer, 0.34),
            (-hw * 0.84, r_outer - 0.002, 0.45),
            (-hw * 0.93, r_outer - 0.014, 0.97),
            (-hw * 0.985, r_rim + 0.102, 0.90),
            (-hw * 1.00, r_rim + 0.066, 0.79),
            (-hw * 0.94, r_rim + 0.028, 0.65),
            (-hw * 0.86, r_rim, 0.55),
            (hw * 0.86, r_rim, 0.55),
        ]
    elif p["tire_prof_detail"] == 1:
        prof = [
            (hw * 0.86, r_rim, 0.55),
            (hw * 1.00, r_rim + 0.066, 0.79),
            (hw * 0.92, r_outer - 0.012, 0.96),
            (hw * 0.78, r_outer, 0.08),
            (0.0, r_outer, 0.25),
            (-hw * 0.78, r_outer, 0.42),
            (-hw * 0.92, r_outer - 0.012, 0.96),
            (-hw * 1.00, r_rim + 0.066, 0.79),
            (-hw * 0.86, r_rim, 0.55),
            (hw * 0.86, r_rim, 0.55),
        ]
    else:
        prof = [
            (hw * 0.86, r_rim, 0.55),
            (hw * 1.00, r_rim + 0.070, 0.79),
            (hw * 0.84, r_outer, 0.08),
            (-hw * 0.84, r_outer, 0.42),
            (-hw * 1.00, r_rim + 0.070, 0.79),
            (-hw * 0.86, r_rim, 0.55),
            (hw * 0.86, r_rim, 0.55),
        ]

    prof_arr = np.array([[a, r] for a, r, _ in prof], dtype=np.float64)
    v_coords = np.array([v for _, _, v in prof], dtype=np.float64)
    mb.add_revolve(
        prof_arr,
        segments=segs,
        material="MAT_Rubber_Tire",
        axis="x",
        closed_profile=False,
        smooth=True,
        uv_v_coords=v_coords,
        uv_u_scale=2.0,
    )

    # 2) 18-inch Alloy Rim Barrel & Lip
    rim_prof = np.array(
        [
            [hw * 0.89, r_rim + 0.004],
            [hw * 0.89, r_inner_barrel],
            [hw * 0.42, r_inner_barrel],
            [hw * 0.36, 0.072],
            [hw * 0.56, 0.062],
            [hw * 0.56, 0.025],
            [-hw * 0.82, 0.025],
            [-hw * 0.82, r_inner_barrel],
            [-hw * 0.89, r_inner_barrel],
            [-hw * 0.89, r_rim + 0.004],
        ],
        dtype=np.float64,
    )
    mb.add_revolve(rim_prof, segments=segs, material="MAT_Rim_Alloy", axis="x", closed_profile=True, smooth=True)

    # 3) Multi-spoke alloy spider (LOD0 & LOD1)
    if p["spokes"] > 0:
        spoke_prof = circle_profile(0.011, 0.014, segments=p["spoke_segs"])
        for k in range(p["spokes"]):
            ang = 2.0 * math.pi * k / p["spokes"]
            cy, cz = math.cos(ang), math.sin(ang)
            if lod == 0:
                # Y-spoke split near outer barrel for authentic motorsport rim detail
                ang_a = ang - 0.12
                ang_b = ang + 0.12
                mid_r = 0.135
                sp_a = np.array(
                    [
                        [hw * 0.46, 0.065 * cy, 0.065 * cz],
                        [hw * 0.60, mid_r * cy, mid_r * cz],
                        [hw * 0.78, (r_inner_barrel + 0.005) * math.cos(ang_a), (r_inner_barrel + 0.005) * math.sin(ang_a)],
                    ],
                    dtype=np.float64,
                )
                sp_b = np.array(
                    [
                        [hw * 0.60, mid_r * cy, mid_r * cz],
                        [hw * 0.78, (r_inner_barrel + 0.005) * math.cos(ang_b), (r_inner_barrel + 0.005) * math.sin(ang_b)],
                    ],
                    dtype=np.float64,
                )
                mb.add_swept_tube(sp_a, spoke_prof, "MAT_Rim_Alloy", smooth=True, up_hint=(1, 0, 0))
                mb.add_swept_tube(sp_b, spoke_prof * 0.85, "MAT_Rim_Alloy", smooth=True, up_hint=(1, 0, 0))
            else:
                sp = np.array(
                    [
                        [hw * 0.46, 0.065 * cy, 0.065 * cz],
                        [hw * 0.76, (r_inner_barrel + 0.005) * cy, (r_inner_barrel + 0.005) * cz],
                    ],
                    dtype=np.float64,
                )
                mb.add_swept_tube(sp, spoke_prof, "MAT_Rim_Alloy", smooth=True, up_hint=(1, 0, 0))

    # 4) Central Anodized Locking Wheel Nut (outer +x side)
    nut_prof = np.array(
        [
            [hw * 0.54, 0.002],
            [hw * 0.54, 0.044],
            [hw * 0.74, 0.036],
            [hw * 0.74, 0.002],
        ],
        dtype=np.float64,
    )
    mb.add_revolve(nut_prof, segments=6 if lod < 2 else 6, material="MAT_CarPaint_Gloss", axis="x", closed_profile=True, smooth=False)

    # 5) Ventilated Carbon-Ceramic Brake Disc & Multi-Piston Caliper inside barrel (LOD0 & LOD1)
    if p["has_disc"]:
        disc_prof = np.array(
            [
                [-hw * 0.28, 0.085],
                [-hw * 0.28, 0.172],
                [-hw * 0.10, 0.172],
                [-hw * 0.10, 0.085],
            ],
            dtype=np.float64,
        )
        mb.add_revolve(disc_prof, segments=max(16, segs // 2), material="MAT_Metal_Dark", axis="x", closed_profile=True, smooth=False)

    if p["has_caliper"]:
        # Low-mounted 6-piston racing caliper along bottom-front arc of disc
        cal_spine = []
        for a in np.linspace(-0.75, 0.35, 5 if lod == 0 else 3):
            cal_spine.append([-hw * 0.19, 0.165 * math.sin(a) - 0.02, 0.165 * math.cos(a)])
        mb.add_swept_tube(
            np.array(cal_spine),
            circle_profile(0.034, 0.046, 8 if lod == 0 else 6),
            material="MAT_CarPaint_Gloss",
            smooth=False,
            up_hint=(1, 0, 0),
        )

    return mb


def build_steering_wheel() -> MeshBuilder:
    """
    Separate Formula Racing Steering Wheel centered at local (0, 0, 0), facing driver (-Z).
    Recommended car-local mount: pos = [0.0, 0.50, 0.54], pitch = -14.0 deg.
    Features: butterfly carbon faceplate, contoured rubber hand grips, recessed telemetry LCD,
    rotary switches, top shift-LED bar, dual carbon shift/clutch paddles, and quick-release hub.
    """
    mb = MeshBuilder("formula_steering_wheel", has_vertex_colors=False)

    # Central sculpted carbon faceplate body (width 0.24 m, height 0.145 m)
    mb.add_box((0.0, 0.0, 0.0), (0.210, 0.132, 0.024), "MAT_CarbonFiber")
    # Upper visor brow hood above display & LEDs
    mb.add_box((0.0, 0.072, -0.008), (0.175, 0.016, 0.036), "MAT_CarbonFiber")
    # Lower chin trim
    mb.add_box((0.0, -0.068, 0.0), (0.155, 0.016, 0.022), "MAT_CarbonFiber")

    # Ergonomic contoured left & right rubber hand grips (swept curves)
    for side in (-1.0, 1.0):
        grip_spine = np.array(
            [
                [side * 0.095, 0.068, -0.002],
                [side * 0.128, 0.048, -0.008],
                [side * 0.136, 0.000, -0.012],
                [side * 0.126, -0.048, -0.008],
                [side * 0.092, -0.066, -0.002],
            ],
            dtype=np.float64,
        )
        mb.add_swept_tube(grip_spine, circle_profile(0.017, 0.021, 12), "MAT_Rubber_Tire", smooth=True, up_hint=(0, 0, 1))

    # Recessed central telemetry LCD screen (cleanly in front of faceplate -0.012, zero Z-fighting!)
    mb.add_box((0.0, 0.024, -0.016), (0.106, 0.056, 0.004), "MAT_Glass_Visor")
    # Top shift-light LED array (5 glowing pods across brow)
    for k in range(-2, 3):
        mb.add_box((k * 0.022, 0.060, -0.017), (0.014, 0.008, 0.004), "MAT_Emissive_RainLight")

    # 3 central rotary mode dials + 6 thumb pushbuttons
    for dx in (-0.042, 0.0, 0.042):
        dial_prof = np.array([[-0.012, 0.013], [-0.024, 0.011], [-0.024, 0.001]], dtype=np.float64)
        mb.add_revolve(dial_prof, 10, "MAT_Metal_Dark", axis="z", center=(dx, -0.032, 0.0), smooth=False)
    for side in (-1.0, 1.0):
        for by in (0.036, 0.008, -0.022):
            mb.add_box((side * 0.084, by, -0.016), (0.014, 0.014, 0.010), "MAT_CarPaint_Gloss")

    # Dual rear carbon shift paddles + lower clutch paddles (+Z back side)
    for side in (-1.0, 1.0):
        mb.add_box((side * 0.072, 0.018, 0.028), (0.075, 0.026, 0.006), "MAT_CarbonFiber", yaw_deg=side * 12.0)
        mb.add_box((side * 0.066, -0.026, 0.030), (0.062, 0.018, 0.006), "MAT_CarbonFiber", yaw_deg=side * 14.0)

    # Rear metallic quick-release column hub (+Z side)
    hub_prof = np.array([[0.012, 0.032], [0.046, 0.026], [0.046, 0.002]], dtype=np.float64)
    mb.add_revolve(hub_prof, 14, "MAT_Metal_Dark", axis="z", center=(0.0, 0.0, 0.0), smooth=True)

    return mb


def generate_all_car_assets(project_root: str) -> dict:
    spec_path = os.path.join(project_root, "Configs", "coordinate_and_asset_spec.json")
    with open(spec_path, "r", encoding="utf-8") as f:
        spec = json.load(f)["formula_car_spec"]

    dims = spec["dimensions_m"]
    cars_dir = os.path.join(project_root, "SharedAssets", "Cars")
    os.makedirs(cars_dir, exist_ok=True)

    results: Dict[str, dict] = {}

    # 1) Formula Car Body LOD0, LOD1, LOD2
    for lod in (0, 1, 2):
        print(f"[Car] Sculpting formula_car_body_lod{lod}...")
        mb = build_formula_car_body(lod)
        base = os.path.join(cars_dir, f"formula_car_body_lod{lod}")
        stats = export_both(mb, base)
        lo, hi = spec["lod_targets"][f"LOD{lod}"]["body_tris_target"]
        tris = stats["triangles"]
        print(f"      -> {tris:,} tris (target [{lo:,}, {hi:,}]), dims={stats['dimensions_m']}")
        assert lo <= tris <= hi, f"body_lod{lod} tris {tris} outside target [{lo}, {hi}]!"
        results[f"body_lod{lod}"] = stats

    # 2) Front & Rear Wheels LOD0, LOD1, LOD2
    for tag, width_key in (("front", "front_tire_width"), ("rear", "rear_tire_width")):
        w_m = float(dims[width_key])
        r_m = float(dims["wheel_radius"])
        for lod in (0, 1, 2):
            print(f"[Car] Sculpting formula_wheel_{tag}_lod{lod} (w={w_m}m, r={r_m}m)...")
            mb = build_formula_wheel(w_m, r_m, lod, tag)
            base = os.path.join(cars_dir, f"formula_wheel_{tag}_lod{lod}")
            stats = export_both(mb, base)
            lo, hi = spec["lod_targets"][f"LOD{lod}"]["wheel_tris_target"]
            tris = stats["triangles"]
            print(f"      -> {tris:,} tris (target [{lo:,}, {hi:,}]), dims={stats['dimensions_m']}")
            assert lo <= tris <= hi, f"wheel_{tag}_lod{lod} tris {tris} outside target [{lo}, {hi}]!"
            results[f"wheel_{tag}_lod{lod}"] = stats

    # 3) Independent Formula Steering Wheel
    print("[Car] Sculpting formula_steering_wheel...")
    sw = build_steering_wheel()
    sw_stats = export_both(sw, os.path.join(cars_dir, "formula_steering_wheel"))
    print(f"      -> {sw_stats['triangles']:,} tris, dims={sw_stats['dimensions_m']}")
    results["steering_wheel"] = sw_stats

    return results


if __name__ == "__main__":
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    res = generate_all_car_assets(root)
    print(f"[Car] Generated {len(res)} car asset meshes successfully.")
