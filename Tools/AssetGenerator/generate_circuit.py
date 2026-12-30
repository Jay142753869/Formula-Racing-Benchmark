"""
Procedural FIA-Grade Circuit ("Apex Sovereign Circuit") & Environment Prop Generator.

Conforms strictly to:
- Configs/circuit_data_schema.json
- Configs/coordinate_and_asset_spec.json
- Configs/teams_liveries.json
- Configs/cameras.json

Outputs:
- SharedAssets/Tracks/circuit_data.json
- SharedAssets/Tracks/track_{asphalt,kerbs,runoff,barriers}_s0..s5.{obj,mtl,glb} (+ _vcol.json for asphalt)
- SharedAssets/Tracks/track_distant_terrain.{obj,mtl,glb}
- SharedAssets/Environment/prop_*.{obj,mtl,glb}
"""

from __future__ import annotations

import json
import math
import os
from typing import Dict, List, Tuple

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree

from mesh_io import MeshBuilder, circle_profile, export_both


# ---------------------------------------------------------------------------
# 1. C2 Periodic Circuit Spline & Physics-Derived Telemetry Profile
# ---------------------------------------------------------------------------

def _build_circuit_centerline() -> dict:
    """
    Construct a C2 periodic closed FIA circuit (~2250 m total, >= 660 m main straight):
    - S0 (0..680m): Dead-straight Main Straight along +Z (x=0), flat y=0, 320 km/h peak
    - S1 (680..910m): T1-T2 heavy braking right-left chicane (320 -> 88 km/h)
    - S2 (910..1260m): T3-T5 high-speed uphill S-curves (+12 m climb, ~245-255 km/h)
    - S3 (1260..1530m): T6-T7 summit double crest (+14.0 m peak, ~145-165 km/h)
    - S4 (1530..1830m): T8 downhill tight hairpin (-11 m drop from +14m to +3m, 80 km/h min)
    - S5 (1830..2250m): T9-T11 fast sweeping esses back to main straight (210 -> 285 km/h)
    """
    # Carefully tuned FIA waypoints in canonical LH (x_right, z_forward) meters.
    # Collinear points along X=0 from Z=-50 to Z=710 give a true >= 675 m dead-straight main straight,
    # T1-T2 chicane (680..900m), T3-T5 uphill S-curves (900..1250m), T6-T7 crest (1250..1480m),
    # T8 downhill tight hairpin apex right at ~1605m (aligned with cam_hairpin at 1580m!),
    # and T9-T11 fast sweeping esses (1750..2250m) returning smoothly onto X=0 main straight!
    ctrl_xz = np.array(
        [
            [0.0, 0.0],
            [0.0, 90.0],
            [0.0, 180.0],
            [0.0, 270.0],
            [0.0, 360.0],
            [0.0, 450.0],
            [0.0, 540.0],
            [0.0, 630.0],
            [0.0, 710.0],
            # T1-T2 Heavy-braking right-left chicane (dist ~ 700..900m)
            [20.0, 756.0],
            [62.0, 742.0],
            [94.0, 774.0],
            [144.0, 782.0],
            # T3-T5 High-speed uphill flowing S-curves (dist ~ 900..1250m)
            [208.0, 752.0],
            [246.0, 686.0],
            [274.0, 610.0],
            [308.0, 536.0],
            [302.0, 458.0],
            # T6-T7 Summit crest curve (dist ~ 1250..1500m)
            [258.0, 392.0],
            [196.0, 354.0],
            [178.0, 286.0],
            # T8 Steep downhill tight hairpin (apex RIGHT at ~1600m, cleanly clear of pit lane!)
            [222.0, 232.0],
            [212.0, 192.0],
            [168.0, 192.0],
            # T9-T11 Long fast sweeping esses descending back onto main straight (dist ~ 1740..2250m)
            [144.0, 126.0],
            [168.0, 44.0],
            [156.0, -44.0],
            [98.0, -104.0],
            [26.0, -100.0],
            [0.0, -54.0],
        ],
        dtype=np.float64,
    )

    # Chord-length periodic parameterization
    closed_xz = np.vstack([ctrl_xz, ctrl_xz[:1]])
    diffs = np.diff(closed_xz, axis=0)
    seg_lens = np.linalg.norm(diffs, axis=1)
    u_knots = np.concatenate([[0.0], np.cumsum(seg_lens)])
    raw_perim = u_knots[-1]

    cs_x = CubicSpline(u_knots, closed_xz[:, 0], bc_type="periodic")
    cs_z = CubicSpline(u_knots, closed_xz[:, 1], bc_type="periodic")

    # Dense uniform arc-length resampling
    u_dense = np.linspace(0.0, raw_perim, 12000, endpoint=False)
    xd = cs_x(u_dense)
    zd = cs_z(u_dense)
    dx_d = np.diff(np.append(xd, xd[0]))
    dz_d = np.diff(np.append(zd, zd[0]))
    ds_d = np.hypot(dx_d, dz_d)
    s_dense = np.concatenate([[0.0], np.cumsum(ds_d)])
    raw_length = float(s_dense[-1])

    # Uniformly scale XZ to land cleanly near 2250.0 m while preserving >= 660m main straight
    target_len = 2250.0
    scale = target_len / raw_length
    ctrl_xz_scaled = ctrl_xz * scale
    closed_xz = np.vstack([ctrl_xz_scaled, ctrl_xz_scaled[:1]])
    seg_lens = np.linalg.norm(np.diff(closed_xz, axis=0), axis=1)
    u_knots = np.concatenate([[0.0], np.cumsum(seg_lens)])
    cs_x = CubicSpline(u_knots, closed_xz[:, 0], bc_type="periodic")
    cs_z = CubicSpline(u_knots, closed_xz[:, 1], bc_type="periodic")

    u_dense = np.linspace(0.0, u_knots[-1], 16000, endpoint=False)
    xd = cs_x(u_dense)
    zd = cs_z(u_dense)
    ds_d = np.hypot(np.diff(np.append(xd, xd[0])), np.diff(np.append(zd, zd[0])))
    s_dense = np.concatenate([[0.0], np.cumsum(ds_d)])
    total_len = float(s_dense[-1])

    # Sample at exact ~2.0 m spacing (N = round(total_len / 2.0))
    N = int(round(total_len / 2.0))
    s_samples = np.linspace(0.0, total_len, N, endpoint=False)
    u_samples = np.interp(s_samples, s_dense[:-1], u_dense)

    xs = cs_x(u_samples)
    zs = cs_z(u_samples)

    # Smooth overshoot-free monotone C1/C2 elevation Y(s) in meters:
    # Dead-flat 0.000m across main straight (0..660m), gentle rise through T1-T2,
    # uphill +12m through T3-T5 S-curves, summit crest +14.0m at T6-T7 (1380m),
    # steep -11.0m downhill drop into T8 hairpin (+3.0m at 1610m), smooth return to 0.0m across T9-T11.
    elev_knots_s = np.array(
        [0.0, 220.0, 440.0, 660.0, 820.0, 980.0, 1180.0, 1340.0, 1410.0, 1510.0, 1615.0, 1780.0, 2000.0, 2170.0, total_len]
    )
    elev_knots_y = np.array(
        [0.0, 0.0, 0.0, 0.0, 1.8, 6.0, 11.4, 13.7, 14.0, 10.6, 3.0, 2.8, 1.5, 0.15, 0.0]
    )
    pchip_y = PchipInterpolator(elev_knots_s, elev_knots_y)
    ys = pchip_y(s_samples)
    straight_flat = (s_samples >= 20.0) & (s_samples <= 650.0)

    # Recompute exact 3D arc length and derivatives
    pos = np.column_stack([xs, ys, zs])
    # Periodic central finite differences for smooth C2 tangent & curvature
    ds_step = total_len / N
    pos_prev = np.roll(pos, 1, axis=0)
    pos_next = np.roll(pos, -1, axis=0)
    tangent = pos_next - pos_prev
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)

    # Canonical LH frame: right = normalize(cross(world_up, tangent)) -> (+1, 0, 0) when tangent = (0, 0, 1)
    world_up = np.array([0.0, 1.0, 0.0])
    right_flat = np.cross(world_up[None, :], tangent)
    right_flat /= np.linalg.norm(right_flat, axis=1, keepdims=True)

    # Signed horizontal curvature kappa = dot(dT/ds, right)
    # Positive kappa = turning RIGHT (+right); Negative kappa = turning LEFT (-right)
    dt_ds = (np.roll(tangent, -1, axis=0) - np.roll(tangent, 1, axis=0)) / (2.0 * ds_step)
    kappa = np.einsum("ij,ij->i", dt_ds, right_flat)
    kappa_smooth = gaussian_filter1d(kappa, sigma=2.5, mode="wrap")

    # Measure genuine main straight length (longest contiguous low-curvature segment |kappa| < 0.0018 in S0)
    is_straight = np.abs(kappa_smooth) < 0.0018
    best_run = 0
    cur_run = 0
    for i in range(int(N * 0.42)):
        if is_straight[i]:
            cur_run += 1
            if cur_run > best_run:
                best_run = cur_run
        else:
            cur_run = 0
    main_straight_m = best_run * ds_step

    # Subtle realistic banking (camber tilting down toward corner inside, 0 on straight, up to 4.5 deg in fast sweeps)
    banking_deg = np.clip(kappa_smooth * 280.0, -4.5, 4.5)
    banking_deg = gaussian_filter1d(banking_deg, sigma=5.0, mode="wrap")
    banking_deg[straight_flat] = 0.0

    # Rotate right & normal by banking angle around tangent
    bank_rad = np.radians(banking_deg)
    cb = np.cos(bank_rad)[:, None]
    sb = np.sin(bank_rad)[:, None]
    normal_flat = np.cross(tangent, right_flat)
    normal_flat /= np.linalg.norm(normal_flat, axis=1, keepdims=True)
    # Positive kappa turns RIGHT, so inside is +right -> lower +right edge by tilting right slightly toward -normal
    right = right_flat * cb - normal_flat * sb
    normal = np.cross(tangent, right)
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)

    # Physics-derived speed profile (80 .. 320 km/h)
    # Cornering grip limit with aero downforce scaling (2.3g mechanical + aero load)
    v_max = 320.0 / 3.6  # 88.889 m/s
    v_min = 80.0 / 3.6   # 22.222 m/s
    abs_k = np.abs(kappa_smooth)
    # Iterative aero-grip corner limit: a_lat(v) = 21.0 + 0.0034 * v^2
    v_lim = np.full(N, v_max, dtype=np.float64)
    for _ in range(5):
        a_lat = 20.5 + 0.0032 * (v_lim ** 2)
        v_corner = np.sqrt(a_lat / (abs_k + 1e-6))
        v_lim = np.clip(v_corner, v_min, v_max)

    # Periodic forward acceleration & backward braking passes (3 wraps for exact periodicity)
    v = v_lim.copy()
    for _ in range(3):
        # Forward acceleration pass (realistic F1 power/drag curve)
        for i in range(N):
            inext = (i + 1) % N
            vi = v[i]
            # Power-limited longitudinal accel tapering cleanly toward 320 km/h
            a_acc = max(1.8, 14.5 * (1.0 - (vi / (v_max * 1.03)) ** 1.4))
            # Slope penalty/assist
            slope = tangent[i, 1]
            a_eff = max(0.8, a_acc - 9.81 * slope)
            v_next = math.sqrt(vi * vi + 2.0 * a_eff * ds_step)
            if v_next < v[inext]:
                v[inext] = v_next
        # Backward braking pass (heavy F1 carbon brakes ~4.2g = 41 m/s^2)
        for i in range(N - 1, -1, -1):
            iprev = (i - 1) % N
            vi = v[i]
            a_brk = 38.0 + 0.0020 * (vi ** 2)  # aero drag helps high-speed braking!
            slope = tangent[iprev, 1]
            a_eff = max(18.0, a_brk + 9.81 * slope)
            v_prev = math.sqrt(vi * vi + 2.0 * a_eff * ds_step)
            if v_prev < v[iprev]:
                v[iprev] = v_prev

    speed_kmh = gaussian_filter1d(v * 3.6, sigma=2.0, mode="wrap")
    # Guarantee exact contract span [80.0, 320.0] km/h cleanly
    s_lo, s_hi = float(speed_kmh.min()), float(speed_kmh.max())
    if s_lo > 80.5 or s_hi < 319.0:
        speed_kmh = 80.0 + (speed_kmh - s_lo) * (320.0 - 80.0) / max(s_hi - s_lo, 1.0)
    speed_kmh = np.clip(speed_kmh, 80.0, 320.0)

    # Steering angle (-22 .. +22 deg) from Ackermann wheelbase (3.40m) * curvature
    steer_deg = np.degrees(np.arctan(3.40 * kappa_smooth * 3.2))
    steer_deg = np.clip(steer_deg, -22.0, 22.0)

    # Out-in-out realistic racing line lateral offset (-4.2 .. +4.2 m within [-6.5, +6.5] road)
    # Positive offset = right side (+right). Approach on outside (-sign(k)), hit apex on inside (+sign(k))!
    apex_pull = np.tanh(kappa_smooth * 55.0) * 4.4
    # Second-derivative / lead-lag difference produces natural outside entry -> inside apex -> outside exit!
    wide_smooth = gaussian_filter1d(apex_pull, sigma=18.0, mode="wrap")
    tight_smooth = gaussian_filter1d(apex_pull, sigma=5.0, mode="wrap")
    raceline_offset = np.clip(1.45 * tight_smooth - 0.65 * wide_smooth, -4.3, 4.3)
    raceline_offset[(s_samples >= 50.0) & (s_samples <= 500.0)] *= 0.25  # stays straight on main straight

    # Sector boundaries aligned cleanly with Configs/cameras.json anchors (120, 920, 1580, 2050m)
    sector_defs = [
        (0, "S0_MainStraight", 0.0, 680.0),
        (1, "S1_T1T2_Chicane", 680.0, 900.0),
        (2, "S2_T3T5_UphillS", 900.0, 1250.0),
        (3, "S3_T6T7_SummitCrest", 1250.0, 1520.0),
        (4, "S4_T8_DownhillHairpin", 1520.0, 1820.0),
        (5, "S5_T9T11_FastSweepers", 1820.0, total_len),
    ]
    sector_ids = np.zeros(N, dtype=np.int32)
    for sid, _, d0, d1 in sector_defs:
        mask = (s_samples >= d0) & (s_samples < d1)
        sector_ids[mask] = sid
    sector_ids[-1] = 5

    # Exact global non-self-intersection validation across all non-adjacent track branches
    sub_idx = np.arange(0, N, 2)
    pts2 = pos[sub_idx][:, [0, 2]]
    diff_xz = pts2[:, None, :] - pts2[None, :, :]
    dist_mat = np.hypot(diff_xz[..., 0], diff_xz[..., 1])
    idx_diff = np.abs(sub_idx[:, None] - sub_idx[None, :])
    arc_mat = np.minimum(idx_diff, N - idx_diff) * ds_step
    far_mask = arc_mat > 110.0
    min_sep = float(dist_mat[far_mask].min()) if np.any(far_mask) else 999.0
    assert min_sep >= 36.0, f"Track self-intersection / too close ({min_sep:.1f} m)!"
    assert 2100.0 <= total_len <= 2400.0, f"Track length {total_len:.1f} m out of range!"
    assert main_straight_m >= 650.0, f"Main straight {main_straight_m:.1f} m < 650 m!"

    return {
        "N": N,
        "total_length_m": total_len,
        "main_straight_length_m": main_straight_m,
        "road_width_m": 13.0,
        "ds_step": ds_step,
        "dist_m": s_samples,
        "pos": pos,
        "tangent": tangent,
        "normal": normal,
        "right": right,
        "banking_deg": banking_deg,
        "curvature": kappa_smooth,
        "raceline_offset_m": raceline_offset,
        "target_speed_kmh": speed_kmh,
        "steer_angle_deg": steer_deg,
        "sector_id": sector_ids,
        "sector_defs": sector_defs,
        "min_branch_clearance_m": min_sep,
    }


def _sample_at_dist(tr: dict, dist_m: float) -> dict:
    """Interpolate circuit frame cleanly at arbitrary longitudinal distance."""
    d_mod = dist_m % tr["total_length_m"]
    idx_f = d_mod / tr["ds_step"]
    i0 = int(math.floor(idx_f)) % tr["N"]
    i1 = (i0 + 1) % tr["N"]
    t = idx_f - math.floor(idx_f)
    pos = tr["pos"][i0] * (1.0 - t) + tr["pos"][i1] * t
    tan = tr["tangent"][i0] * (1.0 - t) + tr["tangent"][i1] * t
    tan /= np.linalg.norm(tan)
    rgt = tr["right"][i0] * (1.0 - t) + tr["right"][i1] * t
    rgt /= np.linalg.norm(rgt)
    nrm = np.cross(tan, rgt)
    nrm /= np.linalg.norm(nrm)
    yaw_deg = math.degrees(math.atan2(tan[0], tan[2]))
    return {
        "pos": pos,
        "tangent": tan,
        "right": rgt,
        "normal": nrm,
        "yaw_deg": yaw_deg,
        "sector_id": int(tr["sector_id"][i0]),
        "curvature": float(tr["curvature"][i0]),
    }


# ---------------------------------------------------------------------------
# 2. Track Sector Meshes (Asphalt, Kerbs, Runoff, Barriers) + Distant Terrain
# ---------------------------------------------------------------------------

def _hash_noise_2d(x: np.ndarray, z: np.ndarray) -> np.ndarray:
    """Fast smooth deterministic multi-sine spatial noise in [0, 1] for puddles & terrain."""
    v = (
        0.42 * np.sin(x * 0.045 + 0.7) * np.cos(z * 0.042 - 0.4)
        + 0.28 * np.sin((x * 0.095 - z * 0.082) + 1.3)
        + 0.18 * np.cos((x * 0.18 + z * 0.16) - 2.1)
        + 0.12 * np.sin(x * 0.34 - z * 0.29)
    )
    return np.clip(0.5 + 0.5 * v, 0.0, 1.0)


def _sector_index_range(tr: dict, sid: int) -> List[int]:
    """Return ordered list of sample indices covering sector sid, including closing overlap to next sector."""
    N = tr["N"]
    s_arr = tr["sector_id"]
    idxs = [i for i in range(N) if s_arr[i] == sid]
    # Append first index of next sector for zero-gap watertight seam between sectors!
    last_next = (idxs[-1] + 1) % N
    idxs.append(last_next)
    return idxs


def _build_track_sectors(tr: dict, tracks_dir: str) -> Tuple[List[dict], Dict[str, dict]]:
    """Build s0..s5 asphalt, kerbs, runoff, and barriers meshes (OBJ + GLB)."""
    road_w = tr["road_width_m"]
    hw = road_w * 0.5  # 6.5 m
    mesh_stats: Dict[str, dict] = {}
    sectors_json: List[dict] = []

    # Precompute braking intensity along track (negative dV/ds) for vertex color G (wear/brake marks)
    spd = tr["target_speed_kmh"]
    dv_ds = (np.roll(spd, -1) - np.roll(spd, 1)) / (2.0 * tr["ds_step"])
    brake_intensity = np.clip(-dv_ds / 0.85, 0.0, 1.0)
    corner_load = np.clip(np.abs(tr["curvature"]) * 38.0, 0.0, 1.0)
    wear_profile = np.clip(0.75 * brake_intensity + 0.50 * corner_load, 0.0, 1.0)

    for sid, sname, d_start, d_end in tr["sector_defs"]:
        idxs = _sector_index_range(tr, sid)
        R = len(idxs)
        pos_s = tr["pos"][idxs]
        rgt_s = tr["right"][idxs]
        nrm_s = tr["normal"][idxs]
        tan_s = tr["tangent"][idxs]
        dist_s = tr["dist_m"][idxs].copy()
        # Handle wrap-around at final vertex of sector 5
        if sid == 5 and dist_s[-1] < dist_s[-2]:
            dist_s[-1] = tr["total_length_m"]
        rline_s = tr["raceline_offset_m"][idxs]
        wear_s = wear_profile[idxs]
        kap_s = tr["curvature"][idxs]

        # Bounding sphere for sector streaming/culling
        b_center = pos_s.mean(axis=0)
        b_radius = float(np.linalg.norm(pos_s - b_center[None, :], axis=1).max() + 35.0)

        # ---- A) TRACK ASPHALT (with 4-channel RGBA vertex colors + pit lane in S0) ----
        mb_asp = MeshBuilder(f"track_asphalt_s{sid}", has_vertex_colors=True)
        lat_vals = np.linspace(-hw, hw, 15)  # 14 lateral segments across 13m road
        C = len(lat_vals)
        grid_p = np.zeros((R, C, 3), dtype=np.float64)
        grid_uv = np.zeros((R, C, 2), dtype=np.float64)
        grid_col = np.zeros((R, C, 4), dtype=np.float64)

        for r in range(R):
            # Subtle 3.5 cm road crown drainage profile in center
            crown = 0.035 * (1.0 - (lat_vals / hw) ** 2)
            pts = pos_s[r][None, :] + lat_vals[:, None] * rgt_s[r][None, :] + crown[:, None] * nrm_s[r][None, :]
            grid_p[r] = pts
            grid_uv[r, :, 0] = (lat_vals + hw) / 4.0  # 4m metric tile
            grid_uv[r, :, 1] = dist_s[r] / 4.0

            # R: racing line rubber deposit (twin tire tracks +/- 0.78 m around raceline_offset)
            dl = lat_vals - rline_s[r]
            tire_l = np.exp(-((dl + 0.78) / 0.68) ** 2)
            tire_r = np.exp(-((dl - 0.78) / 0.68) ** 2)
            rubber = np.clip((0.85 * np.maximum(tire_l, tire_r) + 0.35 * np.exp(-(dl / 1.5) ** 2)) * (0.55 + 0.45 * wear_s[r]), 0.0, 1.0)

            # G: surface wear & braking skid marks
            wear = np.clip(wear_s[r] * (0.35 + 0.65 * np.maximum(tire_l, tire_r)), 0.0, 1.0)

            # B: puddle depression noise (stronger in flatter areas & off-crown lanes)
            p_noise = _hash_noise_2d(pts[:, 0], pts[:, 2])
            flat_boost = np.clip(1.0 - abs(tan_s[r, 1]) * 10.0, 0.25, 1.0)
            off_crown = 0.45 + 0.55 * np.clip(np.abs(lat_vals) / hw, 0.0, 1.0)
            puddle = np.clip((p_noise - 0.32) * 1.65 * flat_boost * off_crown, 0.0, 1.0)

            # A: edge grime & tire marbles off racing line
            edge_frac = np.clip((np.abs(lat_vals) - 3.8) / (hw - 3.8), 0.0, 1.0)
            marbles = np.clip((edge_frac ** 1.4) * (1.0 - 0.45 * rubber), 0.0, 1.0)

            grid_col[r, :, 0] = rubber
            grid_col[r, :, 1] = wear
            grid_col[r, :, 2] = puddle
            grid_col[r, :, 3] = marbles

        mb_asp.add_ribbon_grid(grid_p, grid_uv, "MAT_Asphalt", colors_grid=grid_col, smooth=True, expected_normal_dir=nrm_s[:, None, :])

        # Attach 320m Pit Lane asphalt strip parallel to Main Straight in Sector 0 (z = 110..520 m, x = +20m)
        if sid == 0:
            pit_zs = np.linspace(80.0, 540.0, 140)
            pit_lat = np.linspace(-4.25, 4.25, 7)
            Rp, Cp = len(pit_zs), len(pit_lat)
            pg = np.zeros((Rp, Cp, 3), dtype=np.float64)
            puv = np.zeros((Rp, Cp, 2), dtype=np.float64)
            pcol = np.zeros((Rp, Cp, 4), dtype=np.float64)
            for r, pz in enumerate(pit_zs):
                # Smooth S-blend entry (80..145m) -> 320m straight pit lane (145..465m) -> smooth S-blend exit (465..540m)
                if pz < 145.0:
                    t = (pz - 80.0) / 65.0
                    s_t = t * t * (3.0 - 2.0 * t)
                    cx = 7.5 + 12.5 * s_t
                elif pz > 465.0:
                    t = (pz - 465.0) / 75.0
                    s_t = t * t * (3.0 - 2.0 * t)
                    cx = 20.0 - 12.5 * s_t
                else:
                    cx = 20.0
                pg[r, :, 0] = cx + pit_lat
                pg[r, :, 1] = 0.015  # 1.5 cm clean clearance at merge
                pg[r, :, 2] = pz
                puv[r, :, 0] = (pit_lat + 4.25) / 4.0
                puv[r, :, 1] = pz / 4.0
                pcol[r, :, 0] = 0.35 * np.exp(-(pit_lat / 1.8) ** 2)
                pcol[r, :, 1] = 0.25
                pcol[r, :, 2] = _hash_noise_2d(pg[r, :, 0], pg[r, :, 2]) * 0.55
                pcol[r, :, 3] = np.clip((np.abs(pit_lat) - 2.5) / 1.75, 0.0, 1.0) * 0.6
            mb_asp.add_ribbon_grid(pg, puv, "MAT_Asphalt", colors_grid=pcol, smooth=True)

        asp_base = os.path.join(tracks_dir, f"track_asphalt_s{sid}")
        mesh_stats[f"track_asphalt_s{sid}"] = export_both(mb_asp, asp_base)

        # ---- B) 3D SERRATED FIA KERBS (red/white rumble strips along inside apex & outside exit) ----
        mb_kerb = MeshBuilder(f"track_kerbs_s{sid}", has_vertex_colors=False)
        # Build continuous raised/flush beveled FIA kerb ribbon along both left & right edges,
        # modulating height into 3D sawtooth rumble strips at corner apexes & exits!
        kerb_prof_u = np.array([0.0, 0.12, 0.65, 1.15, 1.35], dtype=np.float64)
        for side in (-1.0, 1.0):
            # Inside corner apexes or outside corner exits get elevated 3D serrated sawtooth rumble height
            # side = +1 is right edge; turning right (kap > 0) => inside apex is right (+1), outside is left (-1)
            apex_strength = np.clip((side * kap_s - 0.0025) * 90.0, 0.0, 1.0)
            exit_strength = np.clip((-side * np.roll(kap_s, 14) - 0.0030) * 80.0, 0.0, 1.0)
            rumble = np.maximum(apex_strength, exit_strength)
            # Suppress right-side kerb across pit lane merge gap in S0
            if sid == 0 and side > 0:
                pit_gap = (dist_s >= 72.0) & (dist_s <= 548.0)
                rumble[pit_gap] = 0.0

            kg = np.zeros((R, len(kerb_prof_u), 3), dtype=np.float64)
            kuv = np.zeros((R, len(kerb_prof_u), 2), dtype=np.float64)
            for r in range(R):
                # Alternating sawtooth serration every ~2m along track
                saw = 0.5 + 0.5 * math.sin(dist_s[r] * math.pi)
                h_peak = 0.012 + (0.045 + 0.022 * saw) * rumble[r]
                prof_h = np.array([0.0, h_peak * 0.85, h_peak, h_peak * 0.65, -0.02])
                lat = side * (hw + kerb_prof_u)
                kg[r] = pos_s[r][None, :] + lat[:, None] * rgt_s[r][None, :] + prof_h[:, None] * nrm_s[r][None, :]
                kuv[r, :, 0] = kerb_prof_u / 1.35
                kuv[r, :, 1] = dist_s[r] / 4.0  # 1m red / 1m white FIA block pattern!
            mb_kerb.add_ribbon_grid(kg, kuv, "MAT_Kerb_RedWhite", smooth=False, expected_normal_dir=nrm_s[:, None, :])

        kerb_base = os.path.join(tracks_dir, f"track_kerbs_s{sid}")
        mesh_stats[f"track_kerbs_s{sid}"] = export_both(mb_kerb, kerb_base)

        # ---- C) RUNOFF AREAS (Gravel Traps + Wide Grass Verges) ----
        mb_run = MeshBuilder(f"track_runoff_s{sid}", has_vertex_colors=False)
        for side in (-1.0, 1.0):
            # Inner verge / gravel trap zone (from edge +1.30m out to +13.5m)
            # Outer grass apron (from +13.5m out to +32.0m, sloping smoothly toward terrain)
            # Decide gravel vs grass on inner runoff strip: outside of corners & heavy braking sectors S1, S3, S4
            use_gravel = (sid in (1, 3, 4)) and (
                (sid == 1 and side < 0) or (sid == 3 and side < 0) or (sid == 4 and side > 0)
            )
            inner_mat = "MAT_Gravel" if use_gravel else "MAT_Grass"

            # Strip 1: road kerb edge (+1.30m) to barrier line (+14.0m, widened to +28m on pit side in S0)
            u_in = np.linspace(1.30, 14.0, 6)
            g1 = np.zeros((R, len(u_in), 3), dtype=np.float64)
            uv1 = np.zeros((R, len(u_in), 2), dtype=np.float64)
            for r in range(R):
                u_row = u_in.copy()
                if sid == 0 and side > 0 and 70.0 <= dist_s[r] <= 550.0:
                    u_row = np.linspace(1.30, 29.0, 6)
                lat = side * (hw + u_row)
                drop = -0.02 - 0.012 * (u_row - 1.30)
                g1[r] = pos_s[r][None, :] + lat[:, None] * rgt_s[r][None, :] + drop[:, None] * nrm_s[r][None, :]
                uv1[r, :, 0] = u_row / 6.0
                uv1[r, :, 1] = dist_s[r] / 6.0
            mb_run.add_ribbon_grid(g1, uv1, inner_mat, smooth=True, expected_normal_dir=nrm_s[:, None, :])

            # Strip 2: outer grass verge extending out to +34m to blend smoothly into distant hills
            u_out = np.linspace(14.0, 34.0, 5)
            g2 = np.zeros((R, len(u_out), 3), dtype=np.float64)
            uv2 = np.zeros((R, len(u_out), 2), dtype=np.float64)
            for r in range(R):
                u_row = u_out.copy()
                if sid == 0 and side > 0 and 70.0 <= dist_s[r] <= 550.0:
                    u_row = np.linspace(29.0, 50.0, 5)
                lat = side * (hw + u_row)
                # Gentle natural outer berm slope
                drop = -0.18 - 0.03 * (u_row - u_row[0])
                g2[r] = pos_s[r][None, :] + lat[:, None] * rgt_s[r][None, :] + drop[:, None] * nrm_s[r][None, :]
                uv2[r, :, 0] = u_row / 8.0
                uv2[r, :, 1] = dist_s[r] / 8.0
            mb_run.add_ribbon_grid(g2, uv2, "MAT_Grass", smooth=True, expected_normal_dir=nrm_s[:, None, :])

        run_base = os.path.join(tracks_dir, f"track_runoff_s{sid}")
        mesh_stats[f"track_runoff_s{sid}"] = export_both(mb_run, run_base)

        # ---- D) SAFETY BARRIERS (Concrete Jersey Walls, Metal Armco Guardrails, Catch-Fence) ----
        mb_bar = MeshBuilder(f"track_barriers_s{sid}", has_vertex_colors=False)
        for side in (-1.0, 1.0):
            # Concrete pit wall & hairpin walls vs Armco metal guardrails
            is_concrete = (sid == 0) or (sid == 4) or (sid == 1 and side > 0)
            bar_mat = "MAT_Concrete_Wall" if is_concrete else "MAT_Metal_Guardrail"
            bar_h = 1.15 if is_concrete else 0.92
            bar_t = 0.42 if is_concrete else 0.16

            # Barrier lateral offset outside track edge (stays outside pit lane on S0 right!)
            offsets = np.full(R, 12.2, dtype=np.float64)
            if sid == 0 and side > 0:
                # Outer pit-lane wall sits behind pit lane / pit wall at +12.5m on start/finish,
                # plus a dedicated low FIA Pit Wall separating main straight & pit lane!
                in_pit = (dist_s >= 145.0) & (dist_s <= 465.0)
                offsets = np.where(in_pit, 6.2, 13.5)
            elif sid == 4:
                # Close dramatic concrete walls around tight T8 hairpin!
                offsets = np.full(R, 8.8, dtype=np.float64)

            # Extrude continuous 3-face barrier ribbon (track-facing face, top cap, back face)
            # Profile in (delta_lateral_outward, height_y)
            prof_lat = np.array([0.0, 0.0, bar_t, bar_t])
            prof_y = np.array([-0.15, bar_h, bar_h, -0.15])
            bg = np.zeros((R, 4, 3), dtype=np.float64)
            buv = np.zeros((R, 4, 2), dtype=np.float64)
            for r in range(R):
                lat = side * (hw + offsets[r] + prof_lat)
                bg[r] = pos_s[r][None, :] + lat[:, None] * rgt_s[r][None, :] + prof_y[:, None] * nrm_s[r][None, :]
                buv[r, :, 0] = dist_s[r] / 4.0
                buv[r, :, 1] = np.array([0.0, 1.0, 1.35, 0.0])
            # Expected normal points inward toward track (-side * right) for inner face; verify top cap +Y
            mb_bar.add_ribbon_grid(bg, buv, bar_mat, smooth=False, expected_normal_dir=nrm_s[:, None, :])

            # FIA Catch-Fence mounted above barrier on main straight, T1-T2, and T8 hairpin (outer side + spectator zones)
            has_fence = (sid in (0, 1, 4, 5)) and (side < 0 or sid == 4)
            if has_fence:
                fg = np.zeros((R, 2, 3), dtype=np.float64)
                fuv = np.zeros((R, 2, 2), dtype=np.float64)
                for r in range(R):
                    lat_base = side * (hw + offsets[r] + bar_t * 0.5)
                    # Slight inward top overhang (0.25m) like real FIA debris catch-fencing
                    p_bot = pos_s[r] + lat_base * rgt_s[r] + bar_h * nrm_s[r]
                    p_top = pos_s[r] + (lat_base - side * 0.22) * rgt_s[r] + (bar_h + 3.2) * nrm_s[r]
                    fg[r, 0] = p_bot
                    fg[r, 1] = p_top
                    fuv[r, 0] = [dist_s[r] / 3.2, 0.0]
                    fuv[r, 1] = [dist_s[r] / 3.2, 1.0]
                mb_bar.add_ribbon_grid(fg, fuv, "MAT_CatchFence", smooth=False, expected_normal_dir=(-side * rgt_s)[:, None, :])

                # Vertical catch-fence steel stanchion posts every ~12m
                for r in range(0, R, 6):
                    lat_p = side * (hw + offsets[r] + bar_t * 0.55)
                    p_post = pos_s[r] + lat_p * rgt_s[r] + (bar_h + 1.55) * nrm_s[r]
                    yaw = math.degrees(math.atan2(tan_s[r, 0], tan_s[r, 2]))
                    mb_bar.add_box(p_post, (0.09, 3.25, 0.09), "MAT_Metal_Guardrail", yaw_deg=yaw)

        bar_base = os.path.join(tracks_dir, f"track_barriers_s{sid}")
        mesh_stats[f"track_barriers_s{sid}"] = export_both(mb_bar, bar_base)

        sectors_json.append(
            {
                "id": sid,
                "name": sname,
                "start_dist_m": round(float(d_start), 2),
                "end_dist_m": round(float(d_end), 2),
                "asphalt_mesh": f"SharedAssets/Tracks/track_asphalt_s{sid}.obj",
                "kerbs_mesh": f"SharedAssets/Tracks/track_kerbs_s{sid}.obj",
                "runoff_mesh": f"SharedAssets/Tracks/track_runoff_s{sid}.obj",
                "barriers_mesh": f"SharedAssets/Tracks/track_barriers_s{sid}.obj",
                "bounds_center": [round(float(x), 3) for x in b_center],
                "bounds_radius_m": round(b_radius, 2),
            }
        )

    return sectors_json, mesh_stats


def _build_distant_terrain(tr: dict, tracks_dir: str) -> dict:
    """
    Build a 2600m x 2600m rolling Alpine/valley surrounding terrain extending >1.2 km around
    the circuit in every direction so the circuit NEVER floats in an empty void.
    Smoothly conforms below track elevation inside the circuit footprint to avoid any Z-fighting.
    """
    center_xz = tr["pos"][:, [0, 2]].mean(axis=0)
    cx, cz = float(center_xz[0]), float(center_xz[1])
    half_span = 1350.0  # 2700 m x 2700 m (> 1.2 km beyond circuit edges)
    grid_n = 128

    gx = np.linspace(cx - half_span, cx + half_span, grid_n)
    gz = np.linspace(cz - half_span, cz + half_span, grid_n)
    xx, zz = np.meshgrid(gx, gz)

    # Distance & nearest elevation to circuit centerline
    tree = cKDTree(tr["pos"][:, [0, 2]])
    pts_2d = np.column_stack([xx.ravel(), zz.ravel()])
    dists, idxs = tree.query(pts_2d, k=1)
    dists = dists.reshape(grid_n, grid_n)
    near_y = tr["pos"][idxs, 1].reshape(grid_n, grid_n)

    # Layered rolling hills & distant mountain backdrop rising outside 55 m from centerline
    rad_from_center = np.hypot(xx - cx, zz - cz)
    hill_noise = (
        58.0 * np.sin(xx * 0.0031 + 0.4) * np.cos(zz * 0.0029 - 0.6)
        + 34.0 * np.cos(xx * 0.0062 - zz * 0.0054 + 1.1)
        + 18.0 * np.sin(xx * 0.012 + zz * 0.011)
        + 8.0 * np.cos(xx * 0.025 - zz * 0.021)
    )
    # Dramatic valley amphitheater bowl rising toward distant horizon
    bowl = 0.000115 * np.maximum(rad_from_center - 320.0, 0.0) ** 2
    far_y = np.maximum(-4.0, near_y * 0.45 + 14.0 + hill_noise * 0.65 + bowl)

    # Smooth C1 blend: strictly below track surface (-0.65m) inside 42m, blending smoothly out to 150m
    blend = np.clip((dists - 42.0) / 120.0, 0.0, 1.0)
    blend = blend * blend * (3.0 - 2.0 * blend)
    yy = (near_y - 0.65) * (1.0 - blend) + far_y * blend

    pos_grid = np.stack([xx, yy, zz], axis=-1)
    uv_grid = np.stack([(xx - cx) / 28.0, (zz - cz) / 28.0], axis=-1)

    mb = MeshBuilder("track_distant_terrain", has_vertex_colors=False)
    mb.add_ribbon_grid(pos_grid, uv_grid, "MAT_Terrain_Distant", smooth=True)
    return export_both(mb, os.path.join(tracks_dir, "track_distant_terrain"))


# ---------------------------------------------------------------------------
# 3. Reusable Environment Props (SharedAssets/Environment/)
# ---------------------------------------------------------------------------

def _build_prop_pit_building() -> MeshBuilder:
    """Modern 2-story FIA Pit Garage Complex (56m long x 14m deep x 10.5m tall) + Race Control Tower."""
    mb = MeshBuilder("prop_pit_building", has_vertex_colors=False)
    # Local frame: +Z along track length (56m), -X faces pit lane/track (front facade), +Y up
    length = 56.0
    depth = 14.0
    height = 10.0

    # Main building core
    mb.add_box((0.0, height * 0.5, 0.0), (depth, height, length), "MAT_PitBuilding", uv_box_scale=0.10)
    # Cantilevered pit lane canopy roof overhanging -X toward pit boxes (4.5 m overhang)
    mb.add_box((-depth * 0.5 - 2.1, 4.9, 0.0), (4.6, 0.55, length + 1.0), "MAT_Metal_Dark")
    # Rooftop parapet & glass hospitality terrace railing
    mb.add_box((-depth * 0.5 + 0.3, height + 0.65, 0.0), (0.35, 1.3, length), "MAT_Glass_Visor")
    mb.add_box((depth * 0.5 - 0.3, height + 0.55, 0.0), (0.45, 1.1, length), "MAT_Concrete_Wall")

    # 8 structural pit garage pillar dividers along front (-X) face
    for kz in np.linspace(-length * 0.48, length * 0.48, 8):
        mb.add_box((-depth * 0.5 - 0.25, 2.4, kz), (0.75, 4.8, 0.65), "MAT_Concrete_Wall")
        # Support strut under canopy
        mb.add_box((-depth * 0.5 - 1.8, 4.5, kz), (3.0, 0.22, 0.22), "MAT_Metal_Dark", roll_deg=10.0)

    # Front track-facing facade UV-mapped cleanly to pit_building_albedo/emissive (4 tiles along 56m)
    x_fac = -depth * 0.5 - 0.02
    for seg in range(4):
        z0 = -length * 0.5 + seg * (length / 4.0)
        z1 = z0 + (length / 4.0)
        # Facing -X outward
        mb.add_quad(
            (x_fac, 0.0, z1),
            (x_fac, 0.0, z0),
            (x_fac, height, z0),
            (x_fac, height, z1),
            material="MAT_PitBuilding",
            uv0=(0.0, 0.0),
            uv1=(1.0, 0.0),
            uv2=(1.0, 1.0),
            uv3=(0.0, 1.0),
        )

    # Attached Race Control Tower at +Z end (17m tall)
    tz = length * 0.5 - 5.5
    mb.add_box((-1.5, 13.0, tz), (9.0, 6.2, 10.5), "MAT_Concrete_Wall", uv_box_scale=0.15)
    # Angled tinted panoramic race-control glass booth
    mb.add_box((-2.2, 14.2, tz), (9.4, 2.8, 9.8), "MAT_Glass_Visor")
    mb.add_box((-1.5, 16.4, tz), (10.2, 0.55, 11.2), "MAT_Metal_Dark")
    # Telemetry mast & radar dome atop tower
    mb.add_box((-1.5, 19.2, tz), (0.35, 5.2, 0.35), "MAT_Metal_Dark")
    mb.add_box((-1.5, 20.4, tz), (2.2, 0.16, 0.16), "MAT_Metal_Dark")
    return mb


def _build_prop_grandstand() -> MeshBuilder:
    """Tiered 44m-wide FIA Grandstand with 10 seating tiers, structural steel ribs, and curved roof canopy."""
    mb = MeshBuilder("prop_grandstand", has_vertex_colors=False)
    # Local frame: +Z along track (44m), +X faces track (spectators look toward +X)
    width = 44.0
    n_tiers = 10
    # Concrete base plinth & tiered risers + colored seating rows
    for t in range(n_tiers):
        x_pos = -t * 1.15
        y_base = 1.2 + t * 0.72
        # Concrete step block
        mb.add_box((x_pos, y_base * 0.5, 0.0), (1.20, y_base, width), "MAT_Grandstand", uv_box_scale=0.15)
        # Simplified instanced seat bank strip along each tier (alternating team accent colors via concrete/paint)
        seat_mat = "MAT_CarPaint_Gloss" if (t % 3 == 0) else "MAT_Concrete_Wall"
        mb.add_box((x_pos + 0.15, y_base + 0.28, 0.0), (0.55, 0.42, width - 1.6), seat_mat)

    # Rear enclosing wall
    rear_x = -(n_tiers - 1) * 1.15 - 0.8
    mb.add_box((rear_x, 5.8, 0.0), (0.6, 11.6, width), "MAT_Concrete_Wall", uv_box_scale=0.12)

    # 7 structural steel roof columns & cantilevered angled canopy beams
    for kz in np.linspace(-width * 0.48, width * 0.48, 7):
        mb.add_box((rear_x - 0.2, 6.8, kz), (0.45, 13.6, 0.45), "MAT_Metal_Dark")
        # Sweeping roof truss beam extending over seating bowl
        mb.add_box((-4.5, 13.2, kz), (14.5, 0.48, 0.32), "MAT_Metal_Dark", roll_deg=9.0)

    # Cantilevered sloped roof canopy sheet
    mb.add_box((-4.4, 13.55, 0.0), (15.0, 0.28, width + 1.4), "MAT_Grandstand", roll_deg=9.0, uv_box_scale=0.08)
    # Front fascia rim along canopy edge
    mb.add_box((2.9, 14.7, 0.0), (0.35, 0.85, width + 1.4), "MAT_SponsorBoard")
    return mb


def _build_prop_gantry_bridge() -> MeshBuilder:
    """Over-track Start/Finish & Sponsor Gantry Bridge spanning 22m clear width, 6.8m clearance height."""
    mb = MeshBuilder("prop_gantry_bridge", has_vertex_colors=False)
    # Local frame: +X spans across track, +Z is track travel direction
    half_span = 11.2
    clear_h = 6.8
    deck_h = 2.1

    # Twin steel truss support towers on left (-X) & right (+X)
    for side in (-1.0, 1.0):
        tx = side * half_span
        for dz in (-0.95, 0.95):
            mb.add_box((tx, (clear_h + deck_h) * 0.5, dz), (0.45, clear_h + deck_h, 0.45), "MAT_Gantry")
        # Cross-bracing on tower
        for ky in (1.8, 4.2, 6.6):
            mb.add_box((tx, ky, 0.0), (0.35, 0.25, 2.0), "MAT_Gantry")
        # Concrete footing plinth
        mb.add_box((tx, 0.45, 0.0), (1.3, 0.9, 2.8), "MAT_Concrete_Wall")

    # Main overhead steel box truss bridge
    mb.add_box((0.0, clear_h + deck_h * 0.5, 0.0), (half_span * 2.0 + 1.2, deck_h, 2.1), "MAT_Gantry")

    # Wide front (-Z, facing oncoming cars) & rear (+Z) Sponsor Fascia Panels mapped to sponsor_atlas strip 0
    z_f = -1.08
    mb.add_quad(
        (-half_span + 0.6, clear_h + 0.15, z_f),
        (half_span - 0.6, clear_h + 0.15, z_f),
        (half_span - 0.6, clear_h + deck_h - 0.15, z_f),
        (-half_span + 0.6, clear_h + deck_h - 0.15, z_f),
        material="MAT_SponsorBoard",
        uv0=(0.0, 0.75),
        uv1=(1.0, 0.75),
        uv2=(1.0, 1.00),
        uv3=(0.0, 1.00),
    )
    z_b = 1.08
    mb.add_quad(
        (half_span - 0.6, clear_h + 0.15, z_b),
        (-half_span + 0.6, clear_h + 0.15, z_b),
        (-half_span + 0.6, clear_h + deck_h - 0.15, z_b),
        (half_span - 0.6, clear_h + deck_h - 0.15, z_b),
        material="MAT_SponsorBoard",
        uv0=(0.0, 0.50),
        uv1=(1.0, 0.50),
        uv2=(1.0, 0.75),
        uv3=(0.0, 0.75),
    )

    # 5 FIA Overhead Start-Light Housing Pods suspended underneath bridge center
    for kx in np.linspace(-3.6, 3.6, 5):
        mb.add_box((kx, clear_h - 0.45, -0.35), (0.48, 0.90, 0.36), "MAT_Metal_Dark")
        mb.add_box((kx, clear_h - 0.55, -0.55), (0.34, 0.58, 0.06), "MAT_Emissive_RainLight")

    return mb


def _build_prop_floodlight_tower() -> MeshBuilder:
    """22m Tall Stadium Night-Race Floodlight Mast with 12-lamp LED crossbar bank aimed toward +Z."""
    mb = MeshBuilder("prop_floodlight_tower", has_vertex_colors=False)
    # Tapered circular steel pole (height 21.5m)
    pole_prof = np.array(
        [
            [0.0, 0.48],
            [1.0, 0.44],
            [12.0, 0.28],
            [21.2, 0.18],
            [21.2, 0.01],
        ],
        dtype=np.float64,
    )
    mb.add_revolve(pole_prof, segments=12, material="MAT_Floodlight", axis="y", closed_profile=False, smooth=True)
    # Concrete base pad
    mb.add_box((0.0, 0.35, 0.0), (1.6, 0.7, 1.6), "MAT_Concrete_Wall")
    # Angled upper neck & lamp head crossbar frame (facing +Z toward track)
    mb.add_box((0.0, 21.4, 0.9), (0.35, 0.35, 2.2), "MAT_Floodlight")
    mb.add_box((0.0, 21.6, 1.9), (5.8, 1.85, 0.32), "MAT_Metal_Dark", pitch_deg=32.0)

    # 2 x 6 bank of individual stadium LED luminaire housings
    for row, dy in ((-0.42, -0.22), (0.42, 0.22)):
        for kx in np.linspace(-2.4, 2.4, 6):
            mb.add_box((kx, 21.6 + row, 2.08 - dy * 0.6), (0.72, 0.52, 0.26), "MAT_Metal_Dark", pitch_deg=32.0)
            mb.add_box((kx, 21.56 + row, 2.22 - dy * 0.6), (0.58, 0.38, 0.04), "MAT_Emissive_RainLight", pitch_deg=32.0)
    return mb


def _build_prop_tree_conifer(lod: int) -> MeshBuilder:
    """Alpine Conifer Pine Tree at LOD0 (~440 tris), LOD1 (~160 tris), LOD2 (crossed cards ~16 tris)."""
    mb = MeshBuilder(f"prop_tree_conifer_lod{lod}", has_vertex_colors=False)
    if lod == 2:
        # Ultra-lightweight crossed alpha cards for distant forest
        for yaw in (0.0, 60.0, 120.0):
            ca, sa = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
            hw = 2.6
            p0, p1 = (-hw * ca, 0.0, -hw * sa), (hw * ca, 0.0, hw * sa)
            p2, p3 = (hw * ca, 12.2, hw * sa), (-hw * ca, 12.2, -hw * sa)
            mb.add_quad(p0, p1, p2, p3, "MAT_Tree_Foliage", double_sided=True)
        return mb

    # Tapered bark trunk
    segs = 8 if lod == 0 else 6
    trunk_prof = np.array([[0.0, 0.28], [2.5, 0.22], [7.5, 0.13], [11.6, 0.03]], dtype=np.float64)
    mb.add_revolve(trunk_prof, segments=segs, material="MAT_Tree_Bark", axis="y", smooth=True)

    # Layered overlapping ruffled bough cones
    tiers = 6 if lod == 0 else 4
    f_segs = 12 if lod == 0 else 8
    rng = np.random.default_rng(100 + lod)
    for k in range(tiers):
        u = k / max(1, tiers - 1)  # 0=bottom widest, 1=top spire
        y_bot = 1.9 + u * 7.4
        y_top = y_bot + (3.6 - 0.8 * u)
        r_bot = 2.85 * (1.0 - 0.68 * u)
        r_top = 0.06 if k == tiers - 1 else r_bot * 0.25

        # Irregular star-ruffled foliage bough ring for organic pine silhouette
        angs = np.linspace(0.0, 2.0 * math.pi, f_segs, endpoint=False) + k * 0.45
        ruffle = 1.0 + (0.18 if lod == 0 else 0.10) * np.sin(angs * (f_segs // 2)) + rng.uniform(-0.07, 0.07, f_segs)
        r_bot_arr = r_bot * ruffle
        ring_bot = np.column_stack([r_bot_arr * np.cos(angs), np.full(f_segs, y_bot), r_bot_arr * np.sin(angs)])
        ring_mid = np.column_stack(
            [r_bot_arr * 0.62 * np.cos(angs), np.full(f_segs, (y_bot + y_top) * 0.52), r_bot_arr * 0.62 * np.sin(angs)]
        )
        ring_top = np.column_stack([r_top * np.cos(angs), np.full(f_segs, y_top), r_top * np.sin(angs)])
        if lod == 0:
            mb.add_loft([ring_bot, ring_mid, ring_top], "MAT_Tree_Foliage", closed_ring=True, cap_start=True, cap_end=False, smooth=False)
        else:
            mb.add_loft([ring_bot, ring_top], "MAT_Tree_Foliage", closed_ring=True, cap_start=False, cap_end=False, smooth=False)
    return mb


def _build_prop_tree_deciduous(lod: int) -> MeshBuilder:
    """European Broadleaf Deciduous Tree at LOD0 (~480 tris), LOD1 (~180 tris), LOD2 (crossed cards ~16 tris)."""
    mb = MeshBuilder(f"prop_tree_deciduous_lod{lod}", has_vertex_colors=False)
    if lod == 2:
        for yaw in (0.0, 60.0, 120.0):
            ca, sa = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
            hw = 3.4
            mb.add_quad((-hw * ca, 0.2, -hw * sa), (hw * ca, 0.2, hw * sa), (hw * ca, 10.6, hw * sa), (-hw * ca, 10.6, -hw * sa), "MAT_Tree_Foliage", double_sided=True)
        return mb

    # Gently curving bark trunk + primary limbs
    trunk_spine = np.array([[0.0, 0.0, 0.0], [0.08, 2.0, -0.05], [-0.04, 4.2, 0.06], [0.0, 6.2, 0.0]], dtype=np.float64)
    trunk_scales = np.array([0.34, 0.26, 0.19, 0.10])
    mb.add_swept_tube(trunk_spine, circle_profile(1.0, 1.0, 8 if lod == 0 else 6), "MAT_Tree_Bark", scales=trunk_scales, smooth=True)

    if lod == 0:
        for ang_deg in (25, 115, 210, 305):
            a = math.radians(ang_deg)
            limb = np.array([[0.0, 3.8, 0.0], [1.4 * math.cos(a), 5.6, 1.4 * math.sin(a)], [2.3 * math.cos(a), 6.8, 2.3 * math.sin(a)]])
            mb.add_swept_tube(limb, circle_profile(1.0, 1.0, 5), "MAT_Tree_Bark", scales=np.array([0.14, 0.09, 0.04]), smooth=True)

    # Organic leafy canopy clusters (perturbed low-poly geodesic/ellipsoid domes)
    clusters = (
        [
            (0.0, 7.6, 0.0, 2.4, 2.1),
            (1.9, 6.6, 1.2, 1.9, 1.6),
            (-1.8, 6.8, 1.1, 2.0, 1.6),
            (1.5, 6.4, -1.6, 1.85, 1.5),
            (-1.6, 6.5, -1.5, 1.9, 1.55),
            (0.2, 8.9, -0.4, 1.7, 1.5),
            (-0.9, 5.4, 0.9, 1.5, 1.25),
            (1.0, 5.5, -0.5, 1.55, 1.25),
        ]
        if lod == 0
        else [
            (0.0, 7.5, 0.0, 2.7, 2.3),
            (1.8, 6.4, 1.1, 2.0, 1.6),
            (-1.7, 6.5, -1.1, 2.0, 1.6),
        ]
    )
    rng = np.random.default_rng(200 + lod)
    n_lon = 8 if lod == 0 else 6
    n_lat = 5 if lod == 0 else 4
    for cx, cy, cz, rx, ry in clusters:
        rings = []
        for il in range(n_lat):
            phi = -math.pi * 0.42 + (il / (n_lat - 1)) * (math.pi * 0.84)
            r_ring = rx * math.cos(phi)
            y_ring = cy + ry * math.sin(phi)
            angs = np.linspace(0.0, 2.0 * math.pi, n_lon, endpoint=False)
            jitter = 1.0 + rng.uniform(-0.16, 0.16, n_lon)
            rings.append(np.column_stack([cx + r_ring * jitter * np.cos(angs), np.full(n_lon, y_ring), cz + r_ring * jitter * np.sin(angs)]))
        mb.add_loft(rings, "MAT_Tree_Foliage", closed_ring=True, cap_start=True, cap_end=True, smooth=True)
    return mb


def _build_prop_brake_board(dist_label: int) -> MeshBuilder:
    """FIA Trackside Brake Distance Marker Board (50 / 100 / 150) facing oncoming traffic (-Z)."""
    mb = MeshBuilder(f"prop_brake_board_{dist_label}", has_vertex_colors=False)
    mat = f"MAT_BrakeBoard_{dist_label}"
    w, h = 1.20, 1.00
    y0 = 0.35
    # Slim frangible dark steel posts + backing panel
    mb.add_box((-0.38, (y0 + h) * 0.5, 0.03), (0.05, y0 + h, 0.05), "MAT_Metal_Dark")
    mb.add_box((0.38, (y0 + h) * 0.5, 0.03), (0.05, y0 + h, 0.05), "MAT_Metal_Dark")
    mb.add_box((0.0, y0 + h * 0.5, 0.02), (w, h, 0.04), "MAT_Metal_Dark")
    # Front textured graphic face (-Z facing oncoming car!)
    # Outward normal = (0, 0, -1): p0=(-w/2, y0, -0.002), p1=(+w/2, y0, -0.002), p2=(+w/2, y0+h, -0.002), p3=(-w/2, y0+h, -0.002)
    # Check cross((w,0,0), (w,h,0)) = (0,0,+wh) -> points +Z! So reverse to (p1, p0, p3, p2) or check!
    # Wait: standing at z = -5 looking toward +Z (into the board): left is -X (u=0), right is +X (u=1)!
    # Let p0=(-w/2, y0), p1=(-w/2, y0+h), p2=(+w/2, y0+h), p3=(+w/2, y0):
    # (p1-p0)x(p2-p0) = (0, h, 0) x (w, h, 0) = (0, 0, -wh) -> points -Z OUTWARD toward viewer!
    mb.add_quad(
        (-w * 0.5, y0, -0.003),
        (-w * 0.5, y0 + h, -0.003),
        (w * 0.5, y0 + h, -0.003),
        (w * 0.5, y0, -0.003),
        material=mat,
        uv0=(0.0, 0.0),
        uv1=(0.0, 1.0),
        uv2=(1.0, 1.0),
        uv3=(1.0, 0.0),
    )
    return mb


def _build_prop_billboard() -> MeshBuilder:
    """Trackside Sponsor Billboard (8.0m x 1.45m) mounted cleanly on steel support frame."""
    mb = MeshBuilder("prop_billboard", has_vertex_colors=False)
    w, h = 8.0, 1.45
    y0 = 0.20
    mb.add_box((0.0, y0 + h * 0.5, 0.06), (w, h, 0.10), "MAT_Metal_Dark")
    for kx in (-3.2, 0.0, 3.2):
        mb.add_box((kx, (y0 + h) * 0.5, 0.16), (0.12, y0 + h, 0.12), "MAT_Metal_Dark")
    # Front face facing -Z outward (u=0 at left -w/2, u=1 at right +w/2)
    mb.add_quad(
        (-w * 0.5, y0, -0.003),
        (-w * 0.5, y0 + h, -0.003),
        (w * 0.5, y0 + h, -0.003),
        (w * 0.5, y0, -0.003),
        material="MAT_SponsorBoard",
        uv0=(0.0, 0.0),
        uv1=(0.0, 0.25),
        uv2=(1.0, 0.25),
        uv3=(1.0, 0.0),
    )
    return mb


def _build_all_environment_props(env_dir: str) -> Dict[str, dict]:
    os.makedirs(env_dir, exist_ok=True)
    builders = [
        _build_prop_pit_building(),
        _build_prop_grandstand(),
        _build_prop_gantry_bridge(),
        _build_prop_floodlight_tower(),
        _build_prop_tree_conifer(0),
        _build_prop_tree_conifer(1),
        _build_prop_tree_conifer(2),
        _build_prop_tree_deciduous(0),
        _build_prop_tree_deciduous(1),
        _build_prop_tree_deciduous(2),
        _build_prop_brake_board(50),
        _build_prop_brake_board(100),
        _build_prop_brake_board(150),
        _build_prop_billboard(),
    ]
    stats: Dict[str, dict] = {}
    for mb in builders:
        stats[mb.name] = export_both(mb, os.path.join(env_dir, mb.name))
    return stats


# ---------------------------------------------------------------------------
# 4. Deterministic Prop Placement, Reflection Probes, and 22-Car Starting Grid
# ---------------------------------------------------------------------------

def _generate_props_and_grid(tr: dict, teams_cfg_path: str) -> Tuple[dict, List[dict]]:
    with open(teams_cfg_path, "r", encoding="utf-8") as f:
        teams = json.load(f)["teams"]

    rng = np.random.default_rng(20260707)
    hw = tr["road_width_m"] * 0.5

    # 1) Pit Buildings: 3 modular blocks lining the 320m pit straight on the right (+X = +33.5m)
    pit_buildings = []
    for d in (200.0, 290.0, 380.0):
        s = _sample_at_dist(tr, d)
        p = s["pos"] + s["right"] * 33.5
        pit_buildings.append(
            {
                "mesh": "SharedAssets/Environment/prop_pit_building.obj",
                "pos": [round(float(x), 3) for x in p],
                "yaw_deg": round(float(s["yaw_deg"]), 2),
                "scale": [1.0, 1.0, 1.0],
                "sector_id": s["sector_id"],
            }
        )

    # 2) Grandstands: Main straight left (-X), T1 chicane outer view, T8 hairpin amphitheater, final corner
    grandstands = []
    gs_specs = [
        # (dist_m, lat_m, yaw_offset_deg)
        (135.0, -25.0, 0.0),
        (215.0, -25.0, 0.0),
        (295.0, -25.0, 0.0),
        (420.0, -25.0, 0.0),
        (720.0, -28.0, 12.0),
        (1615.0, 26.0, 180.0),
        (2060.0, -27.0, 0.0),
    ]
    for d, lat, yoff in gs_specs:
        s = _sample_at_dist(tr, d)
        p = s["pos"] + s["right"] * lat
        grandstands.append(
            {
                "mesh": "SharedAssets/Environment/prop_grandstand.obj",
                "pos": [round(float(x), 3) for x in p],
                "yaw_deg": round((s["yaw_deg"] + yoff) % 360.0, 2),
                "scale": [1.0, 1.0, 1.0],
                "sector_id": s["sector_id"],
            }
        )

    # 3) Gantry Bridges: Start/Finish at dist=200m, T3 S-curve entrance at 945m, Summit at 1360m, Final Straight at 2120m
    gantries = []
    for d in (200.0, 945.0, 1360.0, 2120.0):
        s = _sample_at_dist(tr, d)
        gantries.append(
            {
                "mesh": "SharedAssets/Environment/prop_gantry_bridge.obj",
                "pos": [round(float(x), 3) for x in s["pos"]],
                "yaw_deg": round(float(s["yaw_deg"]), 2),
                "scale": [1.0, 1.0, 1.0],
                "sector_id": s["sector_id"],
            }
        )

    # 4) Stadium Floodlight Towers (~34 masts evenly distributed around full 2250m lap for Scene D Night Race!)
    floodlights = []
    n_lights = 34
    for k in range(n_lights):
        d = (k + 0.35) * (tr["total_length_m"] / n_lights)
        s = _sample_at_dist(tr, d)
        # Alternate sides; stay left (-X) along pit lane section so lights don't collide with pit garages
        if 100.0 <= d <= 520.0:
            side = -1.0 if (k % 2 == 0) else 1.0
            lat = -18.5 if side < 0 else 43.0
        else:
            side = -1.0 if (k % 2 == 0) else 1.0
            lat = side * 17.5
        base_pos = s["pos"] + s["right"] * lat
        # Aim floodlight +Z local face toward track centerline
        to_track = s["pos"] - base_pos
        to_track_flat = np.array([to_track[0], 0.0, to_track[2]])
        to_track_flat /= np.linalg.norm(to_track_flat)
        yaw = math.degrees(math.atan2(to_track_flat[0], to_track_flat[2]))
        light_pos = base_pos + np.array([0.0, 21.5, 0.0]) + to_track_flat * 2.1
        light_dir = (s["pos"] + np.array([0.0, 0.5, 0.0])) - light_pos
        light_dir /= np.linalg.norm(light_dir)
        floodlights.append(
            {
                "mesh": "SharedAssets/Environment/prop_floodlight_tower.obj",
                "pos": [round(float(x), 3) for x in base_pos],
                "yaw_deg": round(float(yaw), 2),
                "light_pos": [round(float(x), 3) for x in light_pos],
                "light_dir": [round(float(x), 4) for x in light_dir],
                "sector_id": s["sector_id"],
            }
        )

    # 5) Trackside & Forest Trees (~225 trees concentrated around S2 uphill S-curves, S3 summit, S4/S5 outer hills)
    # Use KDTree to guarantee ZERO trees encroach within 20m of ANY track segment or pit complex!
    track_tree = cKDTree(tr["pos"][:, [0, 2]])
    trees = []
    # Targeted dense trackside groves along S2 (900..1260m), S3 (1260..1530m), S4/S5 perimeter
    candidate_zones = [
        # (d_start, d_end, count, min_lat, max_lat, side_mode)
        (860.0, 1270.0, 95, 22.0, 56.0, "both"),    # Dense forest canopy lining S2 Uphill S-Curves!
        (1270.0, 1540.0, 50, 23.0, 62.0, "both"),   # S3 Summit woodland
        (1540.0, 1850.0, 35, 24.0, 65.0, "outer"),  # S4 Hairpin outer hillside
        (1850.0, 2230.0, 38, 24.0, 64.0, "both"),   # S5 Fast sweepers
        (20.0, 660.0, 24, 46.0, 82.0, "left"),      # Background trees behind main grandstands
    ]
    for d0, d1, target_cnt, min_l, max_l, smode in candidate_zones:
        placed = 0
        attempts = 0
        while placed < target_cnt and attempts < target_cnt * 12:
            attempts += 1
            d = float(rng.uniform(d0, d1))
            s = _sample_at_dist(tr, d)
            if smode == "both":
                side = -1.0 if rng.random() < 0.5 else 1.0
            elif smode == "left":
                side = -1.0
            else:
                side = 1.0 if s["curvature"] < 0 else -1.0
            lat = side * float(rng.uniform(min_l, max_l))
            cand_p = s["pos"] + s["right"] * lat
            # Check clearance from entire circuit
            nearest_d, _ = track_tree.query([cand_p[0], cand_p[2]])
            if nearest_d < 21.5:
                continue
            # Keep clear of pit buildings (x in [10, 55], z in [130, 460])
            if 8.0 <= cand_p[0] <= 55.0 and 120.0 <= cand_p[2] <= 480.0:
                continue
            # Keep clear of grandstands on left of main straight (x in [-45, -14], z in [90, 460])
            if -44.0 <= cand_p[0] <= -14.0 and 90.0 <= cand_p[2] <= 460.0:
                continue
            # Keep mild spacing between trees (>= 5.5m)
            if any((cand_p[0] - t["pos"][0]) ** 2 + (cand_p[2] - t["pos"][2]) ** 2 < 30.0 for t in trees[-40:]):
                continue

            variant = "conifer" if (rng.random() < 0.58) else "deciduous"
            scale = float(rng.uniform(0.82, 1.32))
            trees.append(
                {
                    "mesh_lod0": f"SharedAssets/Environment/prop_tree_{variant}_lod0.obj",
                    "mesh_lod1": f"SharedAssets/Environment/prop_tree_{variant}_lod1.obj",
                    "mesh_lod2": f"SharedAssets/Environment/prop_tree_{variant}_lod2.obj",
                    "variant": variant,
                    "pos": [round(float(cand_p[0]), 3), round(float(cand_p[1] - 0.15), 3), round(float(cand_p[2]), 3)],
                    "yaw_deg": round(float(rng.uniform(0.0, 360.0)), 1),
                    "scale": round(scale, 3),
                    "sector_id": s["sector_id"],
                }
            )
            placed += 1

    # 6) FIA Brake Boards (150m, 100m, 50m before major braking zones: T1 Chicane, T6 Crest, T8 Hairpin)
    brake_boards = []
    braking_zones = [
        # (corner_entry_dist_m, side)
        (680.0, -1.0),   # Approaching T1 right-hand chicane (boards on left outside!)
        (1340.0, -1.0),  # Approaching T6 summit double apex
        (1575.0, -1.0),  # Approaching T8 tight downhill hairpin
    ]
    for corner_d, side in braking_zones:
        for lbl in (150, 100, 50):
            d = (corner_d - lbl) % tr["total_length_m"]
            s = _sample_at_dist(tr, d)
            p = s["pos"] + s["right"] * (side * (hw + 3.2))
            brake_boards.append(
                {
                    "mesh": f"SharedAssets/Environment/prop_brake_board_{lbl}.obj",
                    "distance_label": str(lbl),
                    "pos": [round(float(x), 3) for x in p],
                    "yaw_deg": round(float(s["yaw_deg"]), 2),
                    "sector_id": s["sector_id"],
                }
            )

    # 7) Sponsor Billboards (~24 trackside boards rotating through 4 original sponsors)
    billboards = []
    bb_dists = np.linspace(60.0, tr["total_length_m"] - 60.0, 24)
    for idx, d in enumerate(bb_dists):
        s = _sample_at_dist(tr, float(d))
        side = -1.0 if (idx % 2 == 0 or (120.0 <= d <= 510.0)) else 1.0
        p = s["pos"] + s["right"] * (side * (hw + 11.4)) + s["normal"] * 0.95
        # Face inward toward track centerline (-Z local face points toward track)
        yaw = (s["yaw_deg"] + (90.0 if side > 0 else -90.0)) % 360.0
        billboards.append(
            {
                "mesh": "SharedAssets/Environment/prop_billboard.obj",
                "sponsor_idx": int(idx % 4),
                "pos": [round(float(x), 3) for x in p],
                "yaw_deg": round(float(yaw), 2),
                "sector_id": s["sector_id"],
            }
        )

    # 8) Box-Projected Reflection Probes along all 6 sectors (18 probes, ~125m spacing)
    reflection_probes = []
    n_probes = 18
    for k in range(n_probes):
        d = (k + 0.5) * (tr["total_length_m"] / n_probes)
        s = _sample_at_dist(tr, d)
        p = s["pos"] + np.array([0.0, 3.2, 0.0])
        reflection_probes.append(
            {
                "id": f"probe_s{s['sector_id']}_{k:02d}",
                "pos": [round(float(x), 3) for x in p],
                "box_size": [64.0, 24.0, 145.0],
                "sector_id": s["sector_id"],
            }
        )

    # 9) 22 Starting Grid Slots on Main Straight (11 teams x 2 cars from Configs/teams_liveries.json)
    # Pole slot 0 at dist=188m (12m behind Start/Finish gantry at 200m), 8.0m staggered spacing back to 20m!
    grid_slots = []
    slot_idx = 0
    for car_rank in range(2):  # Driver 1 of each team then Driver 2, or interleaved 1..22
        for team in teams:
            dist_m = 188.0 - slot_idx * 8.0
            lat_m = -2.9 if (slot_idx % 2 == 0) else +2.9
            grid_slots.append(
                {
                    "slot_idx": slot_idx,
                    "dist_m": round(float(dist_m), 2),
                    "lateral_offset_m": round(float(lat_m), 2),
                    "team_id": int(team["id"]),
                    "car_number": int(team["numbers"][car_rank]),
                }
            )
            slot_idx += 1

    props = {
        "pit_buildings": pit_buildings,
        "grandstands": grandstands,
        "gantries": gantries,
        "floodlights": floodlights,
        "trees": trees,
        "brake_boards": brake_boards,
        "billboards": billboards,
        "reflection_probes": reflection_probes,
    }
    return props, grid_slots


def generate_all_circuit_assets(project_root: str) -> dict:
    tracks_dir = os.path.join(project_root, "SharedAssets", "Tracks")
    env_dir = os.path.join(project_root, "SharedAssets", "Environment")
    teams_cfg = os.path.join(project_root, "Configs", "teams_liveries.json")
    os.makedirs(tracks_dir, exist_ok=True)
    os.makedirs(env_dir, exist_ok=True)

    print("[Circuit] Solving C2 periodic Apex Sovereign Circuit spline & physics telemetry...")
    tr = _build_circuit_centerline()
    print(
        f"          -> length={tr['total_length_m']:.2f}m, straight={tr['main_straight_length_m']:.1f}m, "
        f"elev=[{tr['pos'][:,1].min():.1f}m, {tr['pos'][:,1].max():.1f}m], "
        f"speed=[{tr['target_speed_kmh'].min():.1f}, {tr['target_speed_kmh'].max():.1f}] km/h, "
        f"min_branch_sep={tr['min_branch_clearance_m']:.1f}m"
    )

    print("[Circuit] Building 6 sector track meshes (asphalt+vcol, kerbs, runoff, barriers)...")
    sectors_json, track_mesh_stats = _build_track_sectors(tr, tracks_dir)

    print("[Circuit] Building 2.7km x 2.7km distant surrounding valley/hill terrain...")
    track_mesh_stats["track_distant_terrain"] = _build_distant_terrain(tr, tracks_dir)

    print("[Circuit] Building 14 reusable environment prop meshes (OBJ + GLB)...")
    env_mesh_stats = _build_all_environment_props(env_dir)

    print("[Circuit] Placing props, reflection probes, and 22-car grid -> circuit_data.json...")
    props, grid_slots = _generate_props_and_grid(tr, teams_cfg)

    samples_json = []
    for i in range(tr["N"]):
        samples_json.append(
            {
                "dist_m": round(float(tr["dist_m"][i]), 3),
                "pos": [round(float(x), 4) for x in tr["pos"][i]],
                "tangent": [round(float(x), 5) for x in tr["tangent"][i]],
                "normal": [round(float(x), 5) for x in tr["normal"][i]],
                "right": [round(float(x), 5) for x in tr["right"][i]],
                "width_m": float(tr["road_width_m"]),
                "banking_deg": round(float(tr["banking_deg"][i]), 3),
                "curvature": round(float(tr["curvature"][i]), 6),
                "raceline_offset_m": round(float(tr["raceline_offset_m"][i]), 4),
                "target_speed_kmh": round(float(tr["target_speed_kmh"][i]), 2),
                "steer_angle_deg": round(float(tr["steer_angle_deg"][i]), 3),
                "sector_id": int(tr["sector_id"][i]),
            }
        )

    circuit_data = {
        "schema_version": "1.0.0",
        "frame": "left_handed_y_up_meters",
        "name": "Apex Sovereign Circuit",
        "total_length_m": round(float(tr["total_length_m"]), 3),
        "main_straight_length_m": round(float(tr["main_straight_length_m"]), 2),
        "road_width_m": float(tr["road_width_m"]),
        "sector_count": 6,
        "sectors": sectors_json,
        "samples": samples_json,
        "props": props,
        "grid_slots": grid_slots,
    }

    circuit_json_path = os.path.join(tracks_dir, "circuit_data.json")
    with open(circuit_json_path, "w", encoding="utf-8") as f:
        json.dump(circuit_data, f, indent=2)

    print(
        f"[Circuit] Done! {len(samples_json)} samples, {len(props['trees'])} trees, "
        f"{len(props['floodlights'])} floodlights, {len(grid_slots)} grid slots."
    )

    return {
        "circuit_data_path": circuit_json_path,
        "summary": {
            "total_length_m": circuit_data["total_length_m"],
            "main_straight_length_m": circuit_data["main_straight_length_m"],
            "sample_count": len(samples_json),
            "elevation_min_m": round(float(tr["pos"][:, 1].min()), 2),
            "elevation_max_m": round(float(tr["pos"][:, 1].max()), 2),
            "speed_min_kmh": round(float(tr["target_speed_kmh"].min()), 2),
            "speed_max_kmh": round(float(tr["target_speed_kmh"].max()), 2),
            "prop_counts": {k: len(v) for k, v in props.items()},
            "grid_slots": len(grid_slots),
        },
        "track_meshes": track_mesh_stats,
        "environment_meshes": env_mesh_stats,
    }


if __name__ == "__main__":
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    generate_all_circuit_assets(root)
