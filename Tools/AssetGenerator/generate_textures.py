"""
Procedural Seamless PBR Texture & Equirectangular Radiance HDRI Sky Generator.

Generates all 100% original textures into SharedAssets/Textures/:
- Asphalt 2048x2048 (albedo, normal, roughness, ao, puddle_mask, rubber_mask, unity_maskmap, ue_orm)
- Carbon Fiber 1024x1024 (albedo, normal, roughness, ao, unity_maskmap, ue_orm)
- Tire Slick & Sidewall 1024x1024 (albedo, normal, roughness, unity_maskmap, ue_orm)
- Kerbs, Gravel, Grass, Concrete Wall, Metal Guardrail (1024x1024)
- Catch-Fence & Foliage RGBA + Alpha masks (1024x1024)
- Pit Building PBR + Emissive (1024x1024)
- FIA Brake Boards 50 / 100 / 150 (512x512)
- Original Fictional Motorsport Sponsor Atlas (2048x1024)
- 4 Equirectangular Sky Panoramas (2048x1024) as true Radiance RGBE .hdr + ACES .png previews
"""

from __future__ import annotations

import json
import math
import os
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter


# ---------------------------------------------------------------------------
# Fast Seamless Tileable Noise & Height-to-Normal Utilities
# ---------------------------------------------------------------------------

def tileable_value_noise(size: int, grid_freq: int, rng: np.random.Generator) -> np.ndarray:
    """Smooth periodic bicubic-like (quintic Hermite) 2D tileable value noise in [0, 1]."""
    grid = rng.random((grid_freq, grid_freq), dtype=np.float32)
    coords = np.linspace(0.0, float(grid_freq), size, endpoint=False, dtype=np.float32)
    ix = np.floor(coords).astype(np.int32)
    fx = coords - ix
    # Quintic smoothstep
    sx = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0)
    ix0 = ix % grid_freq
    ix1 = (ix0 + 1) % grid_freq

    c00 = grid[ix0[:, None], ix0[None, :]]
    c10 = grid[ix0[:, None], ix1[None, :]]
    c01 = grid[ix1[:, None], ix0[None, :]]
    c11 = grid[ix1[:, None], ix1[None, :]]

    nx0 = c00 * (1.0 - sx[None, :]) + c10 * sx[None, :]
    nx1 = c01 * (1.0 - sx[None, :]) + c11 * sx[None, :]
    return nx0 * (1.0 - sx[:, None]) + nx1 * sx[:, None]


def tileable_fbm(
    size: int,
    freqs: Tuple[int, ...],
    weights: Tuple[float, ...],
    rng: np.random.Generator,
) -> np.ndarray:
    acc = np.zeros((size, size), dtype=np.float32)
    wsum = 0.0
    for f, w in zip(freqs, weights):
        acc += w * tileable_value_noise(size, f, rng)
        wsum += w
    return acc / max(wsum, 1e-6)


def tileable_fbm_rect(
    h: int,
    w: int,
    freqs_y: Tuple[int, ...],
    freqs_x: Tuple[int, ...],
    weights: Tuple[float, ...],
    rng: np.random.Generator,
) -> np.ndarray:
    """Periodic 2D fBM on rectangular (H, W) images (used for sky clouds & banners)."""
    acc = np.zeros((h, w), dtype=np.float32)
    wsum = 0.0
    for fy, fx, wt in zip(freqs_y, freqs_x, weights):
        grid = rng.random((fy, fx), dtype=np.float32)
        cy = np.linspace(0.0, float(fy), h, endpoint=False, dtype=np.float32)
        cx = np.linspace(0.0, float(fx), w, endpoint=False, dtype=np.float32)
        iy = np.floor(cy).astype(np.int32)
        ix = np.floor(cx).astype(np.int32)
        ty = cy - iy
        tx = cx - ix
        sy = ty * ty * ty * (ty * (ty * 6.0 - 15.0) + 10.0)
        sx = tx * tx * tx * (tx * (tx * 6.0 - 15.0) + 10.0)
        iy0, iy1 = iy % fy, (iy + 1) % fy
        ix0, ix1 = ix % fx, (ix + 1) % fx
        c00 = grid[iy0[:, None], ix0[None, :]]
        c10 = grid[iy0[:, None], ix1[None, :]]
        c01 = grid[iy1[:, None], ix0[None, :]]
        c11 = grid[iy1[:, None], ix1[None, :]]
        top = c00 * (1.0 - sx[None, :]) + c10 * sx[None, :]
        bot = c01 * (1.0 - sx[None, :]) + c11 * sx[None, :]
        acc += wt * (top * (1.0 - sy[:, None]) + bot * sy[:, None])
        wsum += wt
    return acc / max(wsum, 1e-6)


def height_to_normal_opengl(height: np.ndarray, strength: float = 2.0) -> np.ndarray:
    """
    Convert a seamless heightfield in [0, 1] to an OpenGL (+Y up) RGB normal map uint8.
    row=0 is top (+V), col=0 is left (-U).
    """
    h = height.astype(np.float32)
    dh_du = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 0.5 * strength
    dh_dv = (np.roll(h, 1, axis=0) - np.roll(h, -1, axis=0)) * 0.5 * strength
    nx = -dh_du
    ny = -dh_dv
    nz = np.ones_like(h)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-12)
    rgb = np.stack([nx * inv_len * 0.5 + 0.5, ny * inv_len * 0.5 + 0.5, nz * inv_len * 0.5 + 0.5], axis=-1)
    return np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)


def save_rgb(arr: np.ndarray, path: str) -> None:
    if arr.dtype != np.uint8:
        arr = np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8)
    Image.fromarray(arr, mode="RGB").save(path, compress_level=4)


def save_rgba(arr: np.ndarray, path: str) -> None:
    if arr.dtype != np.uint8:
        arr = np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8)
    Image.fromarray(arr, mode="RGBA").save(path, compress_level=4)


def save_gray(arr: np.ndarray, path: str) -> None:
    if arr.dtype != np.uint8:
        arr = np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8)
    Image.fromarray(arr, mode="L").save(path, compress_level=4)


def pack_unity_maskmap(
    metallic: np.ndarray, ao: np.ndarray, detail: np.ndarray, roughness: np.ndarray
) -> np.ndarray:
    """Unity HDRP/URP MaskMap: R=Metallic, G=AO, B=DetailMask, A=Smoothness (1-Roughness)."""
    smoothness = np.clip(1.0 - roughness, 0.0, 1.0)
    rgba = np.stack([metallic, ao, detail, smoothness], axis=-1)
    return np.clip(rgba * 255.0 + 0.5, 0, 255).astype(np.uint8)


def pack_ue_orm(ao: np.ndarray, roughness: np.ndarray, metallic: np.ndarray) -> np.ndarray:
    """Unreal Engine 5 ORM: R=AO, G=Roughness, B=Metallic."""
    rgb = np.stack([ao, roughness, metallic], axis=-1)
    return np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)


def _load_bold_font(size_px: int) -> ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\seguisb.ttf",
        r"C:\Windows\Fonts\calibrib.ttf",
        r"C:\Windows\Fonts\impact.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ]
    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size_px)
            except OSError:
                pass
    return ImageFont.load_default()


# ---------------------------------------------------------------------------
# Radiance RGBE (.hdr) Writer & Round-Trip Validator
# ---------------------------------------------------------------------------

def write_radiance_hdr(rgb_linear: np.ndarray, path: str) -> None:
    """
    Write linear float32 (H, W, 3) image to standard Radiance RGBE (.hdr) using
    new-style scanline RLE with 64-byte literal packets (100% compatible with
    Unity, UE5 FHdrLoadHelper, Blender, OpenCV, and Radiance tools).
    """
    h, w, c = rgb_linear.shape
    assert c == 3 and (w % 64 == 0) and (8 <= w <= 32767)
    rgb = np.maximum(rgb_linear.astype(np.float32), 0.0)
    max_val = np.max(rgb, axis=2)

    rgbe = np.zeros((h, w, 4), dtype=np.uint8)
    mask = max_val >= 1e-32
    mant, exp = np.frexp(max_val[mask])
    scale = (mant * 256.0) / max_val[mask]
    rgbe[mask, 0] = np.clip(np.floor(rgb[mask, 0] * scale), 0, 255).astype(np.uint8)
    rgbe[mask, 1] = np.clip(np.floor(rgb[mask, 1] * scale), 0, 255).astype(np.uint8)
    rgbe[mask, 2] = np.clip(np.floor(rgb[mask, 2] * scale), 0, 255).astype(np.uint8)
    rgbe[mask, 3] = np.clip(exp + 128, 0, 255).astype(np.uint8)

    header = (
        "#?RADIANCE\n"
        "# Formula-Racing-Benchmark Procedural Equirectangular Sky HDRI\n"
        "FORMAT=32-bit_rle_rgbe\n"
        "EXPOSURE=1.0000000000000\n\n"
        f"-Y {h} +X {w}\n"
    ).encode("ascii")

    # Vectorized RLE scanline packing: 4 channels, each split into (w // 64) chunks of 64 bytes
    chunks = w // 64
    # Reorder (H, W, 4) -> (H, 4, chunks, 64)
    ch_data = np.transpose(rgbe, (0, 2, 1)).reshape(h, 4, chunks, 64)
    lengths = np.full((h, 4, chunks, 1), 64, dtype=np.uint8)
    packed_ch = np.concatenate([lengths, ch_data], axis=3).reshape(h, 4 * chunks * 65)
    scan_hdr = np.tile(np.array([2, 2, (w >> 8) & 0xFF, w & 0xFF], dtype=np.uint8), (h, 1))
    full_body = np.concatenate([scan_hdr, packed_ch], axis=1)

    with open(path, "wb") as f:
        f.write(header)
        f.write(full_body.tobytes())


def validate_radiance_hdr(path: str) -> dict:
    """Round-trip decode Radiance RGBE .hdr and verify dimensions, finite values, and dynamic range."""
    with open(path, "rb") as f:
        raw = f.read()
    assert raw.startswith(b"#?RADIANCE"), f"Bad HDR signature: {path}"
    idx = raw.index(b"\n\n") + 2
    res_end = raw.index(b"\n", idx)
    res_line = raw[idx:res_end].decode("ascii").strip()
    parts = res_line.split()
    h = int(parts[1])
    w = int(parts[3])
    pos = res_end + 1
    rgbe = np.zeros((h, w, 4), dtype=np.uint8)
    for y in range(h):
        b0, b1, b2, b3 = raw[pos], raw[pos + 1], raw[pos + 2], raw[pos + 3]
        assert b0 == 2 and b1 == 2 and ((b2 << 8) | b3) == w, f"Invalid RLE header at row {y}"
        pos += 4
        for ch in range(4):
            x = 0
            while x < w:
                cnt = raw[pos]
                pos += 1
                if cnt > 128:
                    run = cnt - 128
                    val = raw[pos]
                    pos += 1
                    rgbe[y, x : x + run, ch] = val
                    x += run
                else:
                    rgbe[y, x : x + cnt, ch] = np.frombuffer(raw, dtype=np.uint8, count=cnt, offset=pos)
                    pos += cnt
                    x += cnt
    assert pos == len(raw), f"Trailing bytes in HDR {path}: {len(raw) - pos}"
    e = rgbe[..., 3].astype(np.int32)
    scale = np.where(e > 0, np.ldexp(1.0, e - 128 - 8), 0.0)
    rgb = rgbe[..., :3].astype(np.float32) * scale[..., None]
    assert np.all(np.isfinite(rgb)), f"Non-finite HDR values in {path}"
    return {
        "width": w,
        "height": h,
        "max_luminance": round(float(rgb.max()), 3),
        "mean_luminance": round(float(rgb.mean()), 4),
        "size_bytes": len(raw),
    }


def aces_filmic_tonemap(rgb_linear: np.ndarray, exposure: float = 1.0) -> np.ndarray:
    x = np.maximum(rgb_linear * exposure, 0.0)
    a, b, c, d, e = 2.51, 0.03, 2.43, 0.59, 0.14
    mapped = np.clip((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0)
    # Linear to sRGB
    srgb = np.where(mapped <= 0.0031308, mapped * 12.92, 1.055 * (mapped ** (1.0 / 2.4)) - 0.055)
    return np.clip(srgb * 255.0 + 0.5, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# Texture Generators
# ---------------------------------------------------------------------------

def generate_asphalt_set(out_dir: str, rng: np.random.Generator) -> List[str]:
    size = 2048
    # Multi-scale seamless aggregate heightfield
    macro = tileable_fbm(size, (4, 8, 16), (0.50, 0.30, 0.20), rng)
    mid = tileable_fbm(size, (32, 64, 128), (0.45, 0.35, 0.20), rng)
    # Fine high-frequency mineral gravel grit
    fine_raw = rng.random((size, size), dtype=np.float32)
    fine = gaussian_filter(fine_raw, sigma=0.75, mode="wrap")
    fine = (fine - fine.min()) / (fine.max() - fine.min() + 1e-6)
    pebble = tileable_value_noise(size, 256, rng)

    # Subtle sealed micro-cracks via ridged macro noise
    crack_field = tileable_fbm(size, (6, 12, 24), (0.55, 0.30, 0.15), rng)
    crack_ridge = 1.0 - np.abs(crack_field * 2.0 - 1.0)
    crack_mask = np.clip((crack_ridge - 0.945) / 0.055, 0.0, 1.0) ** 2

    # Combined height for normals and AO
    height = np.clip(0.18 * macro + 0.32 * mid + 0.32 * pebble + 0.18 * fine - 0.30 * crack_mask, 0.0, 1.0)

    # Albedo: dark charcoal bitumen + lighter mineral flecks (quartz/granite aggregate)
    stone_bright = np.clip((pebble * 0.65 + fine * 0.35 - 0.56) * 3.8, 0.0, 1.0)
    warm_fleck = tileable_value_noise(size, 128, rng)
    base_luma = 0.155 + 0.055 * macro + 0.045 * mid + 0.115 * stone_bright - 0.08 * crack_mask
    r = base_luma * (0.98 + 0.06 * warm_fleck)
    g = base_luma * (0.99 + 0.02 * warm_fleck)
    b = base_luma * (1.03 - 0.04 * warm_fleck)
    albedo = np.clip(np.stack([r, g, b], axis=-1), 0.05, 0.58)

    # Roughness: bitumen binder slightly smoother than rough mineral aggregate, cracks shiny tar
    roughness = np.clip(0.76 + 0.10 * stone_bright + 0.06 * (mid - 0.5) - 0.22 * crack_mask, 0.42, 0.94)
    ao = np.clip(0.55 + 0.45 * height - 0.25 * crack_mask, 0.25, 1.0)
    metallic = np.zeros((size, size), dtype=np.float32)

    # Puddle depression mask: smooth low-frequency basins
    puddle_noise = tileable_fbm(size, (2, 4, 8, 16), (0.45, 0.30, 0.17, 0.08), rng)
    puddle_mask = np.clip((0.54 - puddle_noise) * 3.4, 0.0, 1.0)
    puddle_mask = gaussian_filter(puddle_mask, sigma=4.0, mode="wrap")

    # Rubber skid & grain streak mask (stretched longitudinally along V / rows)
    streak = tileable_fbm_rect(size, size, (4, 8, 16), (32, 64, 128), (0.45, 0.35, 0.20), rng)
    rubber_mask = np.clip((streak - 0.35) * 1.9, 0.0, 1.0) * (0.75 + 0.25 * mid)

    normal = height_to_normal_opengl(height, strength=4.2)
    maskmap = pack_unity_maskmap(metallic, ao, np.clip(pebble, 0, 1), roughness)
    ue_orm = pack_ue_orm(ao, roughness, metallic)

    files = {
        "asphalt_albedo.png": (save_rgb, albedo),
        "asphalt_normal.png": (save_rgb, normal),
        "asphalt_roughness.png": (save_gray, roughness),
        "asphalt_ao.png": (save_gray, ao),
        "asphalt_puddle_mask.png": (save_gray, puddle_mask),
        "asphalt_rubber_mask.png": (save_gray, rubber_mask),
        "asphalt_unity_maskmap.png": (save_rgba, maskmap),
        "asphalt_ue_orm.png": (save_rgb, ue_orm),
    }
    written = []
    for fname, (fn, data) in files.items():
        p = os.path.join(out_dir, fname)
        fn(data, p)
        written.append(p)
    return written


def generate_carbon_set(out_dir: str, rng: np.random.Generator) -> List[str]:
    size = 1024
    # Crisp seamless 2x2 twill weave (repeats 32 times across 1024 -> 32 px per 4-tow cycle = 8 px per tow)
    cells = 128  # 128 tows across texture (32 full 2x2 twill periods)
    u = np.linspace(0.0, float(cells), size, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, float(cells), size, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    ix = np.floor(uu).astype(np.int32)
    iy = np.floor(vv).astype(np.int32)
    fx = uu - ix
    fy = vv - iy

    # 2x2 twill rule: warp over weft when ((ix + iy) % 4) < 2
    phase = (ix + iy) % 4
    is_warp = phase < 2

    # Smooth arched tow cross-section + micro filament fibers
    warp_arch = np.sin(math.pi * fx) * (0.72 + 0.28 * np.sin(math.pi * fy))
    weft_arch = np.sin(math.pi * fy) * (0.72 + 0.28 * np.sin(math.pi * fx))
    # Subtle micro-fiber striations along tow axis
    warp_fibers = 0.5 + 0.5 * np.sin(2.0 * math.pi * fx * 6.0)
    weft_fibers = 0.5 + 0.5 * np.sin(2.0 * math.pi * fy * 6.0)

    height = np.where(is_warp, 0.22 + 0.78 * warp_arch, 0.22 + 0.78 * weft_arch).astype(np.float32)
    # Dark narrow inter-tow crevice
    gap = np.minimum(np.sin(math.pi * fx), np.sin(math.pi * fy))
    height = np.clip(height * (0.65 + 0.35 * np.clip(gap * 2.5, 0.0, 1.0)), 0.0, 1.0)
    height = gaussian_filter(height, sigma=0.5, mode="wrap")

    # Anisotropic visual tonal contrast between warp and weft tows
    luma = np.where(
        is_warp,
        0.13 + 0.075 * warp_arch + 0.012 * warp_fibers,
        0.075 + 0.050 * weft_arch + 0.010 * weft_fibers,
    )
    albedo = np.stack([luma * 0.96, luma * 0.99, luma * 1.05], axis=-1)
    # Clearcoat carbon weave roughness
    roughness = np.where(is_warp, 0.28 + 0.08 * (1.0 - warp_arch), 0.36 + 0.08 * (1.0 - weft_arch)).astype(np.float32)
    ao = np.clip(0.45 + 0.55 * height, 0.25, 1.0)
    metallic = np.full((size, size), 0.08, dtype=np.float32)

    normal = height_to_normal_opengl(height, strength=3.0)
    maskmap = pack_unity_maskmap(metallic, ao, height, roughness)
    ue_orm = pack_ue_orm(ao, roughness, metallic)

    files = {
        "carbon_albedo.png": (save_rgb, albedo),
        "carbon_normal.png": (save_rgb, normal),
        "carbon_roughness.png": (save_gray, roughness),
        "carbon_ao.png": (save_gray, ao),
        "carbon_unity_maskmap.png": (save_rgba, maskmap),
        "carbon_ue_orm.png": (save_rgb, ue_orm),
    }
    written = []
    for fname, (fn, data) in files.items():
        p = os.path.join(out_dir, fname)
        fn(data, p)
        written.append(p)
    return written


def generate_tire_set(out_dir: str, rng: np.random.Generator) -> List[str]:
    """
    1024x1024 Tire Slick & Sidewall texture:
    - Bottom half in UV (v in [0.0, 0.5], image rows 512..1024): Tread contact surface (satin grained slick rubber)
    - Top half in UV (v in [0.5, 1.0], image rows 0..512): Sidewall strip with crisp racing compound ring & technical text
    """
    size = 1024
    grain = tileable_fbm(size, (16, 32, 64, 128), (0.35, 0.30, 0.20, 0.15), rng)
    micro = gaussian_filter(rng.random((size, size), dtype=np.float32), sigma=0.7, mode="wrap")
    # Circumferential scuff bands (horizontal along U)
    scuff = tileable_fbm_rect(size, size, (32, 64), (4, 8), (0.6, 0.4), rng)

    base = 0.068 + 0.025 * grain + 0.015 * micro + 0.028 * scuff
    albedo = np.stack([base * 0.98, base * 0.99, base * 1.03], axis=-1)
    height = np.clip(0.50 + 0.18 * (grain - 0.5) + 0.14 * (micro - 0.5) + 0.12 * (scuff - 0.5), 0.0, 1.0)
    roughness = np.clip(0.62 + 0.16 * grain - 0.10 * scuff, 0.42, 0.86)

    # Top half of image (rows 0..512, corresponding to v in [0.5, 1.0]): sidewall band
    # Add raised molded sidewall ridges and crisp red/white compound stripe (100% original)
    albedo_u8 = np.clip(albedo * 255.0 + 0.5, 0, 255).astype(np.uint8)
    img = Image.fromarray(albedo_u8, mode="RGB")
    draw = ImageDraw.Draw(img)

    # Clean rubber sidewall slightly smoother & darker
    draw.rectangle([0, 0, size, 512], fill=(20, 21, 23))
    # Subtle grain back over sidewall later via blending
    # Compound accent ring (crimson-red medium/soft racing stripe at mid-sidewall row 190..236)
    draw.rectangle([0, 188, size, 232], fill=(215, 28, 32))
    draw.rectangle([0, 232, size, 240], fill=(235, 235, 238))
    # Crisp sidewall technical stencil text repeated cleanly around circumference
    font_lg = _load_bold_font(44)
    font_sm = _load_bold_font(26)
    for x0 in (40, 552):
        draw.text((x0, 118), "APEX SLICK", fill=(232, 234, 238), font=font_lg)
        draw.text((x0 + 255, 128), "R18 PRO", fill=(220, 42, 42), font=font_sm)
        draw.text((x0 + 20, 268), "COMPOUND C3  //  18-INCH SPEC", fill=(185, 190, 198), font=font_sm)

    sidewall_painted = np.asarray(img, dtype=np.float32) / 255.0
    # Blend subtle rubber grain into sidewall
    albedo[:512] = np.clip(sidewall_painted[:512] * (0.88 + 0.24 * grain[:512, :, None]), 0.0, 1.0)
    # Tread wear center mold seam line at row 768
    height[764:772, :] -= 0.14
    # Sidewall mold shoulder rib at row 496..512 and 178..188
    height[178:188, :] += 0.18
    height[242:250, :] += 0.12
    roughness[:512, :] = np.clip(0.56 + 0.10 * grain[:512, :], 0.45, 0.72)
    roughness[188:240, :] = 0.40  # painted compound ring slightly glossier

    ao = np.clip(0.65 + 0.35 * height, 0.35, 1.0)
    metallic = np.zeros((size, size), dtype=np.float32)
    normal = height_to_normal_opengl(height, strength=2.6)
    maskmap = pack_unity_maskmap(metallic, ao, grain, roughness)
    ue_orm = pack_ue_orm(ao, roughness, metallic)

    files = {
        "tire_albedo.png": (save_rgb, albedo),
        "tire_normal.png": (save_rgb, normal),
        "tire_roughness.png": (save_gray, roughness),
        "tire_unity_maskmap.png": (save_rgba, maskmap),
        "tire_ue_orm.png": (save_rgb, ue_orm),
    }
    written = []
    for fname, (fn, data) in files.items():
        p = os.path.join(out_dir, fname)
        fn(data, p)
        written.append(p)
    return written


def generate_kerb_set(out_dir: str, rng: np.random.Generator) -> List[str]:
    size = 1024
    # Alternating FIA red & white rumble blocks along V (4 blocks = 2 red, 2 white per tile)
    y_idx = np.arange(size)[:, None]
    x_idx = np.arange(size)[None, :]
    block_h = size // 4
    is_red = ((y_idx // block_h) % 2) == 0
    # Bevel grooves between blocks
    in_block_y = (y_idx % block_h) / float(block_h)
    seam = np.minimum(in_block_y, 1.0 - in_block_y)
    bevel = np.clip(seam * 18.0, 0.0, 1.0)
    # Transverse serrated ridge profile along X (outer side raised)
    concrete = tileable_fbm(size, (16, 32, 64, 128), (0.35, 0.30, 0.20, 0.15), rng)
    height = np.clip(0.25 + 0.60 * bevel + 0.15 * concrete, 0.0, 1.0)

    red_col = np.array([0.74, 0.09, 0.09], dtype=np.float32)
    wht_col = np.array([0.86, 0.85, 0.82], dtype=np.float32)
    albedo = np.where(is_red[:, :, None], red_col[None, None, :], wht_col[None, None, :])
    # Tire rubber scuff marks across middle of kerb
    scuff_n = tileable_fbm(size, (8, 16, 32), (0.5, 0.3, 0.2), rng)
    scuff_band = np.exp(-(((x_idx / float(size)) - 0.45) / 0.28) ** 2) * np.clip((scuff_n - 0.42) * 2.2, 0.0, 0.55)
    albedo = albedo * (1.0 - scuff_band[:, :, None]) + np.array([0.11, 0.11, 0.12]) * scuff_band[:, :, None]
    albedo *= 0.88 + 0.20 * concrete[:, :, None]
    albedo *= 0.72 + 0.28 * bevel[:, :, None]

    roughness = np.clip(0.64 + 0.18 * concrete - 0.12 * scuff_band, 0.45, 0.88)
    normal = height_to_normal_opengl(height, strength=3.2)

    paths = [
        os.path.join(out_dir, "kerb_albedo.png"),
        os.path.join(out_dir, "kerb_normal.png"),
        os.path.join(out_dir, "kerb_roughness.png"),
    ]
    save_rgb(np.clip(albedo, 0.0, 1.0), paths[0])
    save_rgb(normal, paths[1])
    save_gray(roughness, paths[2])
    return paths


def generate_gravel_set(out_dir: str, rng: np.random.Generator) -> List[str]:
    size = 1024
    # Layered rounded pebbles + FIA gravel-trap rake lines
    macro = tileable_fbm(size, (8, 16, 32), (0.45, 0.35, 0.20), rng)
    p1 = tileable_value_noise(size, 96, rng)
    p2 = tileable_value_noise(size, 192, rng)
    fine = gaussian_filter(rng.random((size, size), dtype=np.float32), sigma=0.8, mode="wrap")
    # Subtle rake furrows along V
    u = np.linspace(0.0, 16.0 * math.pi, size, endpoint=False, dtype=np.float32)
    rake = 0.5 + 0.5 * np.sin(u)[None, :]

    pebble_h = np.maximum(p1, 0.85 * p2)
    height = np.clip(0.18 * rake + 0.48 * pebble_h + 0.22 * macro + 0.12 * fine, 0.0, 1.0)

    # Warm taupe & cool slate river pebbles
    tone = tileable_value_noise(size, 128, rng)
    base = 0.34 + 0.28 * pebble_h + 0.08 * macro
    r = base * (1.04 + 0.10 * (tone - 0.5))
    g = base * (0.99 + 0.04 * (tone - 0.5))
    b = base * (0.91 - 0.08 * (tone - 0.5))
    albedo = np.clip(np.stack([r, g, b], axis=-1), 0.12, 0.78)
    roughness = np.clip(0.84 + 0.12 * (1.0 - pebble_h), 0.72, 0.98)
    normal = height_to_normal_opengl(height, strength=4.8)

    paths = [
        os.path.join(out_dir, "gravel_albedo.png"),
        os.path.join(out_dir, "gravel_normal.png"),
        os.path.join(out_dir, "gravel_roughness.png"),
    ]
    save_rgb(albedo, paths[0])
    save_rgb(normal, paths[1])
    save_gray(roughness, paths[2])
    return paths


def generate_grass_set(out_dir: str, rng: np.random.Generator) -> List[str]:
    size = 1024
    macro = tileable_fbm(size, (4, 8, 16, 32), (0.40, 0.30, 0.20, 0.10), rng)
    blades = tileable_fbm_rect(size, size, (96, 192), (128, 256), (0.55, 0.45), rng)
    micro = gaussian_filter(rng.random((size, size), dtype=np.float32), sigma=0.65, mode="wrap")
    # Subtle mowing stripes
    u = np.linspace(0.0, 4.0 * math.pi, size, endpoint=False, dtype=np.float32)
    mow = 0.5 + 0.5 * np.sin(u)[None, :]

    height = np.clip(0.25 * macro + 0.45 * blades + 0.30 * micro, 0.0, 1.0)
    # Natural olive/meadow green + warm dry grass straw flecks (zero neon green!)
    dry = np.clip((macro - 0.56) * 2.4, 0.0, 1.0)
    r = (0.17 + 0.11 * blades + 0.14 * dry) * (0.94 + 0.08 * mow)
    g = (0.27 + 0.15 * blades + 0.04 * dry) * (0.94 + 0.08 * mow)
    b = (0.10 + 0.05 * blades + 0.02 * dry) * (0.94 + 0.08 * mow)
    albedo = np.clip(np.stack([r, g, b], axis=-1), 0.06, 0.58)
    roughness = np.clip(0.82 + 0.14 * (1.0 - blades), 0.72, 0.96)
    normal = height_to_normal_opengl(height, strength=3.4)

    paths = [
        os.path.join(out_dir, "grass_albedo.png"),
        os.path.join(out_dir, "grass_normal.png"),
        os.path.join(out_dir, "grass_roughness.png"),
    ]
    save_rgb(albedo, paths[0])
    save_rgb(normal, paths[1])
    save_gray(roughness, paths[2])
    return paths


def generate_concrete_wall_set(out_dir: str, rng: np.random.Generator) -> List[str]:
    size = 1024
    macro = tileable_fbm(size, (4, 8, 16, 32), (0.40, 0.30, 0.20, 0.10), rng)
    fine = tileable_fbm(size, (64, 128, 256), (0.45, 0.35, 0.20), rng)
    # Precast jersey barrier panel joints (4 vertical panels across U)
    x_idx = np.arange(size)[None, :]
    y_idx = np.arange(size)[:, None]
    panel_w = size // 4
    joint = ((x_idx % panel_w) < 6) | ((x_idx % panel_w) > (panel_w - 6))
    # Weathering grime gradient near bottom (rows near 1024) + subtle rubber rub band
    v_norm = y_idx / float(size)
    bottom_grime = np.clip((v_norm - 0.62) / 0.38, 0.0, 1.0) * (0.5 + 0.5 * macro)
    tire_rub = np.exp(-((v_norm - 0.76) / 0.09) ** 2) * np.clip((macro - 0.35) * 1.8, 0.0, 0.5)

    height = np.clip(0.55 + 0.20 * (macro - 0.5) + 0.20 * (fine - 0.5) - 0.35 * joint.astype(np.float32), 0.0, 1.0)
    luma = 0.54 + 0.12 * (macro - 0.5) + 0.08 * (fine - 0.5) - 0.16 * bottom_grime - 0.24 * tire_rub
    luma = np.where(joint, luma * 0.55, luma)
    albedo = np.clip(np.stack([luma * 1.01, luma * 1.00, luma * 0.96], axis=-1), 0.10, 0.78)
    roughness = np.clip(0.78 + 0.14 * (1.0 - fine) - 0.10 * tire_rub, 0.58, 0.95)
    normal = height_to_normal_opengl(height, strength=3.0)

    paths = [
        os.path.join(out_dir, "concrete_wall_albedo.png"),
        os.path.join(out_dir, "concrete_wall_normal.png"),
        os.path.join(out_dir, "concrete_wall_roughness.png"),
    ]
    save_rgb(albedo, paths[0])
    save_rgb(normal, paths[1])
    save_gray(roughness, paths[2])
    return paths


def generate_guardrail_set(out_dir: str, rng: np.random.Generator) -> List[str]:
    size = 1024
    # Corrugated galvanized Armco W-beam horizontal ribs along V
    v = np.linspace(0.0, 1.0, size, endpoint=False, dtype=np.float32)[:, None]
    # Double W-beam profile (2 waves per tile height)
    rib = 0.5 + 0.42 * np.sin(2.0 * math.pi * v * 3.0) + 0.12 * np.sin(2.0 * math.pi * v * 6.0)
    galv = tileable_fbm(size, (16, 32, 64, 128), (0.35, 0.30, 0.20, 0.15), rng)
    scratch = tileable_fbm_rect(size, size, (64, 128), (8, 16), (0.6, 0.4), rng)
    height = np.clip(0.72 * rib + 0.18 * galv + 0.10 * scratch, 0.0, 1.0)

    # Zinc-galvanized steel albedo with subtle brushed horizontal streaks
    luma = 0.56 + 0.14 * galv + 0.08 * (scratch - 0.5) + 0.08 * (rib - 0.5)
    albedo = np.clip(np.stack([luma * 0.98, luma * 1.00, luma * 1.04], axis=-1), 0.25, 0.85)
    roughness = np.clip(0.36 + 0.20 * (1.0 - galv) + 0.10 * scratch, 0.20, 0.68)
    metallic = np.clip(0.84 - 0.10 * (1.0 - galv), 0.68, 0.94)
    normal = height_to_normal_opengl(height, strength=4.0)

    paths = [
        os.path.join(out_dir, "guardrail_albedo.png"),
        os.path.join(out_dir, "guardrail_normal.png"),
        os.path.join(out_dir, "guardrail_roughness.png"),
        os.path.join(out_dir, "guardrail_metallic.png"),
    ]
    save_rgb(albedo, paths[0])
    save_rgb(normal, paths[1])
    save_gray(roughness, paths[2])
    save_gray(metallic, paths[3])
    return paths


def generate_catchfence_set(out_dir: str) -> List[str]:
    size = 1024
    # Crisp diamond chain-link wire mesh + horizontal steel retention cables
    u = np.linspace(0.0, 16.0, size, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 16.0, size, endpoint=False, dtype=np.float32)
    uu, vv = np.meshgrid(u, v)

    d1 = np.abs(((uu + vv) % 1.0) - 0.5)
    d2 = np.abs(((uu - vv) % 1.0) - 0.5)
    wire1 = np.clip((0.065 - d1) / 0.025, 0.0, 1.0)
    wire2 = np.clip((0.065 - d2) / 0.025, 0.0, 1.0)
    mesh_alpha = np.maximum(wire1, wire2)

    # 3 heavy horizontal FIA tension cables
    y_norm = np.linspace(0.0, 1.0, size, endpoint=False, dtype=np.float32)[:, None]
    cables = np.zeros((size, 1), dtype=np.float32)
    for cy in (0.20, 0.50, 0.80):
        cables = np.maximum(cables, np.clip((0.012 - np.abs(y_norm - cy)) / 0.004, 0.0, 1.0))

    alpha = np.clip(np.maximum(mesh_alpha, cables), 0.0, 1.0)
    # Dark steel wire with metallic highlight on cables
    shade = np.broadcast_to(np.where(cables > 0.5, 0.62, 0.42), (size, size))
    rgb = np.stack([shade * 0.98, shade * 1.00, shade * 1.04], axis=-1)
    rgba = np.concatenate([rgb, alpha[:, :, None]], axis=-1)

    p_alb = os.path.join(out_dir, "catchfence_albedo.png")
    p_alp = os.path.join(out_dir, "catchfence_alpha.png")
    save_rgba(rgba, p_alb)
    save_gray(alpha, p_alp)
    return [p_alb, p_alp]


def generate_foliage_set(out_dir: str, rng: np.random.Generator) -> List[str]:
    size = 1024
    img = Image.new("RGBA", (size, size), (42, 68, 30, 0))
    draw = ImageDraw.Draw(img)

    # Draw branching twigs from bottom center
    cx, cy = size // 2, size - 60
    draw.line([(cx, cy), (cx, 120)], fill=(78, 56, 38, 255), width=16)
    branches = [
        ((cx, 820), (210, 560)),
        ((cx, 800), (820, 550)),
        ((cx, 620), (160, 340)),
        ((cx, 600), (860, 330)),
        ((cx, 400), (260, 170)),
        ((cx, 390), (770, 175)),
    ]
    for p0, p1 in branches:
        draw.line([p0, p1], fill=(72, 52, 35, 255), width=10)

    # Dense organic leaf clusters along all twigs & crown
    centers = [(cx, 200), (cx, 340), (cx, 500), (cx, 660)]
    for p0, p1 in branches:
        for t in np.linspace(0.25, 1.0, 5):
            centers.append((int(p0[0] + t * (p1[0] - p0[0])), int(p0[1] + t * (p1[1] - p0[1]))))

    for bx, by in centers:
        for _ in range(36):
            ang = float(rng.uniform(0.0, 2.0 * math.pi))
            rad = float(rng.uniform(12.0, 135.0))
            lx = bx + math.cos(ang) * rad
            ly = by + math.sin(ang) * rad * 0.85
            if lx < 30 or lx > size - 30 or ly < 30 or ly > size - 40:
                continue
            lw = float(rng.uniform(18.0, 42.0))
            lh = float(rng.uniform(10.0, 24.0))
            leaf_ang = float(rng.uniform(0.0, math.pi))
            ca, sa = math.cos(leaf_ang), math.sin(leaf_ang)
            # Pointed oval leaf polygon
            pts = []
            for k in range(8):
                th = 2.0 * math.pi * k / 8.0
                px = math.cos(th) * lw
                py = math.sin(th) * lh * (0.85 + 0.15 * abs(math.cos(th)))
                pts.append((lx + px * ca - py * sa, ly + px * sa + py * ca))
            # Natural varied forest greens (brighter toward top of crown)
            top_boost = 1.0 - (ly / float(size)) * 0.35
            g_col = int(np.clip(rng.uniform(86, 132) * top_boost, 45, 155))
            r_col = int(np.clip(g_col * rng.uniform(0.55, 0.72), 26, 110))
            b_col = int(np.clip(g_col * rng.uniform(0.32, 0.48), 18, 72))
            draw.polygon(pts, fill=(r_col, g_col, b_col, 255))

    arr = np.asarray(img, dtype=np.uint8)
    alpha = arr[..., 3]
    p_alb = os.path.join(out_dir, "pit_tmp")  # unused
    p_alb = os.path.join(out_dir, "foliage_albedo.png")
    p_alp = os.path.join(out_dir, "foliage_alpha.png")
    Image.fromarray(arr, mode="RGBA").save(p_alb, optimize=True)
    Image.fromarray(alpha, mode="L").save(p_alp, optimize=True)
    return [p_alb, p_alp]


def generate_pit_building_set(out_dir: str, rng: np.random.Generator) -> List[str]:
    size = 1024
    # Modern FIA pit building facade atlas:
    # Lower half (rows 512..1024): 4 recessed open pit garage bays with warm overhead LED strips
    # Upper half (rows 0..512): Paddock Club tinted glass lounge + brushed aluminum cladding + red racing accent
    img_alb = Image.new("RGB", (size, size), (48, 52, 58))
    img_emi = Image.new("RGB", (size, size), (0, 0, 0))
    img_rgh = Image.new("L", (size, size), 125)
    img_hgt = Image.new("L", (size, size), 140)

    da = ImageDraw.Draw(img_alb)
    de = ImageDraw.Draw(img_emi)
    dr = ImageDraw.Draw(img_rgh)
    dh = ImageDraw.Draw(img_hgt)

    # Architectural horizontal cladding seams
    for y in range(0, 512, 32):
        da.line([(0, y), (size, y)], fill=(36, 40, 46), width=2)
        dh.line([(0, y), (size, y)], fill=90, width=2)

    # Racing red fascia band separating ground & upper floor (rows 464..512)
    da.rectangle([0, 464, size, 512], fill=(182, 26, 30))
    da.rectangle([0, 502, size, 512], fill=(230, 232, 236))
    dr.rectangle([0, 464, size, 512], fill=70)

    # Upper VIP Paddock Club panoramic glass windows (rows 110..390)
    for bay in range(4):
        x0 = bay * 256 + 22
        x1 = (bay + 1) * 256 - 22
        da.rectangle([x0 - 8, 102, x1 + 8, 398], fill=(30, 33, 38))
        da.rectangle([x0, 110, x1, 390], fill=(38, 56, 74))
        dr.rectangle([x0, 110, x1, 390], fill=28)  # glossy glass
        dh.rectangle([x0, 110, x1, 390], fill=95)
        # Warm interior lounge glow for night race
        de.rectangle([x0 + 6, 128, x1 - 6, 376], fill=(165, 132, 82))
        # Mullions
        for mx in range(x0 + 52, x1, 52):
            da.rectangle([mx - 3, 110, mx + 3, 390], fill=(26, 28, 32))
            de.rectangle([mx - 3, 110, mx + 3, 390], fill=(0, 0, 0))
            dh.rectangle([mx - 3, 110, mx + 3, 390], fill=165)

    # Lower pit garage bays (rows 555..1000)
    font = _load_bold_font(28)
    for bay in range(4):
        x0 = bay * 256 + 20
        x1 = (bay + 1) * 256 - 20
        # Concrete pillar frame
        da.rectangle([bay * 256, 512, bay * 256 + 20, size], fill=(125, 128, 132))
        da.rectangle([(bay + 1) * 256 - 20, 512, (bay + 1) * 256, size], fill=(125, 128, 132))
        # Garage bay interior
        da.rectangle([x0, 558, x1, 1004], fill=(28, 30, 34))
        dh.rectangle([x0, 558, x1, 1004], fill=55)
        # Overhead bright white pit bay light bar
        da.rectangle([x0 + 14, 570, x1 - 14, 594], fill=(245, 248, 255))
        de.rectangle([x0 + 14, 570, x1 - 14, 598], fill=(255, 248, 232))
        # Soft interior garage illumination on back wall
        de.rectangle([x0 + 18, 608, x1 - 18, 920], fill=(82, 92, 108))
        # Garage number sign above bay
        da.text((x0 + 78, 522), f"BOX {bay + 1:02d}", fill=(235, 236, 240), font=font)

    # Add subtle architectural noise
    n = tileable_fbm(size, (16, 32, 64), (0.5, 0.3, 0.2), rng)
    alb = np.clip((np.asarray(img_alb, dtype=np.float32) / 255.0) * (0.94 + 0.12 * n[:, :, None]), 0.0, 1.0)
    emi = np.asarray(img_emi, dtype=np.float32) / 255.0
    rgh = np.clip((np.asarray(img_rgh, dtype=np.float32) / 255.0) + 0.06 * (n - 0.5), 0.08, 0.92)
    hgt = np.asarray(img_hgt, dtype=np.float32) / 255.0 + 0.04 * (n - 0.5)
    nrm = height_to_normal_opengl(hgt, strength=2.6)

    paths = [
        os.path.join(out_dir, "pit_building_albedo.png"),
        os.path.join(out_dir, "pit_building_normal.png"),
        os.path.join(out_dir, "pit_building_roughness.png"),
        os.path.join(out_dir, "pit_building_emissive.png"),
    ]
    save_rgb(alb, paths[0])
    save_rgb(nrm, paths[1])
    save_gray(rgh, paths[2])
    save_rgb(emi, paths[3])
    return paths


def generate_brake_boards(out_dir: str) -> List[str]:
    written = []
    for dist in (50, 100, 150):
        w, h = 512, 512
        img = Image.new("RGB", (w, h), (244, 244, 242))
        draw = ImageDraw.Draw(img)
        # Heavy FIA outer black border + red top warning bar
        draw.rectangle([12, 12, w - 12, h - 12], outline=(18, 18, 20), width=16)
        draw.rectangle([28, 28, w - 28, 88], fill=(208, 24, 28))
        # Diagonal white stripes on bottom bar
        draw.rectangle([28, h - 76, w - 28, h - 28], fill=(24, 26, 30))
        for sx in range(36, w - 40, 48):
            draw.polygon([(sx, h - 28), (sx + 20, h - 28), (sx + 38, h - 76), (sx + 18, h - 76)], fill=(238, 238, 236))

        label = str(dist)
        font = _load_bold_font(220 if len(label) == 3 else 250)
        bbox = draw.textbbox((0, 0), label, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        tx = (w - tw) // 2 - bbox[0]
        ty = (h - th) // 2 - bbox[1] + 6
        draw.text((tx, ty), label, fill=(14, 15, 18), font=font)

        font_m = _load_bold_font(34)
        draw.text((196, 40), "BRAKE", fill=(250, 250, 250), font=font_m)

        p = os.path.join(out_dir, f"brake_board_{dist}.png")
        img.save(p, optimize=True)
        written.append(p)
    return written


def generate_sponsor_atlas(out_dir: str) -> str:
    """2048x1024 atlas with 4 horizontal 2048x256 banners for 100% original fictional sponsors."""
    w, h = 2048, 1024
    img = Image.new("RGB", (w, h), (16, 18, 22))
    draw = ImageDraw.Draw(img)

    font_title = _load_bold_font(118)
    font_sub = _load_bold_font(34)

    banners = [
        # (y0, bg, accent, text_col, title, subtitle)
        (0, (12, 26, 54), (24, 212, 232), (246, 250, 255), "AEROFLUX", "COMPUTATIONAL FLUID DYNAMICS"),
        (256, (176, 18, 26), (248, 248, 250), (255, 255, 255), "VELOCE DYNAMICS", "PRECISION POWERTRAIN SYSTEMS"),
        (512, (22, 24, 30), (242, 186, 36), (246, 246, 248), "KRONOS TELEMETRY", "SUB-MILLISECOND RACE ANALYTICS"),
        (768, (232, 92, 14), (16, 18, 22), (16, 18, 22), "SOLARIS FUEL", "SUSTAINABLE SYNTHETIC RACING ENERGY"),
    ]

    for y0, bg, accent, text_col, title, sub in banners:
        y1 = y0 + 256
        draw.rectangle([0, y0, w, y1], fill=bg)
        # Dynamic diagonal speed chevrons on left & right
        for k in range(3):
            ox = 50 + k * 54
            draw.polygon(
                [(ox, y1), (ox + 34, y1), (ox + 96, y0), (ox + 62, y0)],
                fill=accent,
            )
            rx = w - 160 - k * 54
            draw.polygon(
                [(rx, y1), (rx + 34, y1), (rx + 96, y0), (rx + 62, y0)],
                fill=accent,
            )
        # Thin border separator
        draw.rectangle([0, y0, w, y0 + 8], fill=accent)
        draw.rectangle([0, y1 - 8, w, y1], fill=accent)

        tb = draw.textbbox((0, 0), title, font=font_title)
        tw = tb[2] - tb[0]
        draw.text(((w - tw) // 2 - tb[0], y0 + 34 - tb[1]), title, fill=text_col, font=font_title)

        sb = draw.textbbox((0, 0), sub, font=font_sub)
        sw = sb[2] - sb[0]
        sub_col = accent if bg != (232, 92, 14) else (250, 246, 240)
        draw.text(((w - sw) // 2 - sb[0], y0 + 182 - sb[1]), sub, fill=sub_col, font=font_sub)

    p = os.path.join(out_dir, "sponsor_atlas.png")
    img.save(p, optimize=True)
    return p


def generate_sky_hdrs(out_dir: str, weather_cfg_path: str, rng: np.random.Generator) -> Tuple[List[str], Dict[str, dict]]:
    """
    Generate 4 physically plausible 2048x1024 equirectangular Radiance .hdr sky panoramas
    + ACES Filmic .png previews aligned to Configs/weather_presets.json.
    """
    with open(weather_cfg_path, "r", encoding="utf-8") as f:
        wcfg = json.load(f)["presets"]

    w, h = 2048, 1024
    # Equirectangular directions: phi in [0, 2pi) azimuth, theta in [+pi/2, -pi/2] elevation
    u = np.linspace(0.0, 1.0, w, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, 1.0, h, endpoint=False, dtype=np.float32)
    az = (u * 2.0 * math.pi)[None, :]  # (1, W)
    el = ((0.5 - v) * math.pi)[:, None]  # (H, 1), +pi/2 zenith, 0 horizon, -pi/2 nadir

    cos_el = np.cos(el)
    sin_el = np.sin(el)
    dx = cos_el * np.sin(az)
    dy = np.broadcast_to(sin_el, (h, w))
    dz = cos_el * np.cos(az)

    # Shared cloud noise field projected gently on sky hemisphere
    cloud_base = tileable_fbm_rect(h, w, (6, 12, 24, 48), (12, 24, 48, 96), (0.45, 0.28, 0.17, 0.10), rng)
    cloud_detail = tileable_fbm_rect(h, w, (16, 32, 64), (32, 64, 128), (0.50, 0.30, 0.20), rng)

    written = []
    hdr_stats: Dict[str, dict] = {}

    for key, preset in wcfg.items():
        sun_el = math.radians(float(preset["sun_elevation_deg"]))
        sun_az = math.radians(float(preset["sun_azimuth_deg"]))
        sx = math.cos(sun_el) * math.sin(sun_az)
        sy = math.sin(sun_el)
        sz = math.cos(sun_el) * math.cos(sun_az)

        sun_col = np.array(preset["sun_color_rgb"], dtype=np.float32)
        fog_col = np.array(preset["fog_color_rgb"], dtype=np.float32)
        amb_col = np.array(preset["ambient_color_rgb"], dtype=np.float32)
        coverage = float(preset["cloud_coverage"])

        cos_theta = np.clip(dx * sx + dy * sy + dz * sz, -1.0, 1.0)
        up_t = np.clip(dy, 0.0, 1.0)
        horizon_t = np.exp(-np.abs(dy) * 7.5)

        if key == "sunny_noon":
            zenith = np.array([0.16, 0.42, 0.98], dtype=np.float32) * 2.2
            horizon = fog_col * 2.8
            sky = zenith[None, None, :] * (up_t[:, :, None] ** 0.52) + horizon[None, None, :] * (
                1.0 - up_t[:, :, None] ** 0.52
            )
            # Mie forward scatter glow + crisp high-HDR solar disc
            mie = (np.maximum(cos_theta, 0.0) ** 14) * 3.8 + (np.maximum(cos_theta, 0.0) ** 180) * 18.0
            sun_disc = np.where(cos_theta > math.cos(math.radians(1.1)), 160.0, 0.0)
            sky += sun_col[None, None, :] * (mie + sun_disc)[:, :, None]
            # Bright sunlit cumulus wisps
            c_thresh = 1.0 - coverage * 1.45
            c_mask = np.clip((cloud_base * 0.72 + cloud_detail * 0.28 - c_thresh) * 3.4, 0.0, 1.0) * (up_t ** 0.35)
            c_lit = (2.6 + 2.4 * (np.maximum(cos_theta, 0.0) ** 2))[:, :, None] * sun_col[None, None, :] + 0.5 * amb_col[None, None, :]
            sky = sky * (1.0 - c_mask[:, :, None] * 0.85) + c_lit * (c_mask[:, :, None] * 0.85)
            ground = np.array([0.22, 0.25, 0.20], dtype=np.float32) * (0.45 + 0.55 * horizon_t[:, :, None])
            preview_exp = 0.45

        elif key == "sunset_dusk":
            zenith = np.array([0.08, 0.14, 0.38], dtype=np.float32) * 1.25
            mid_sky = np.array([0.55, 0.28, 0.36], dtype=np.float32) * 1.4
            horizon = np.array([1.25, 0.56, 0.22], dtype=np.float32) * 1.8
            sky = (
                zenith[None, None, :] * (up_t[:, :, None] ** 0.65)
                + mid_sky[None, None, :] * (np.exp(-((up_t - 0.18) / 0.18) ** 2)[:, :, None])
                + horizon[None, None, :] * (horizon_t[:, :, None] ** 0.9)
            )
            mie = (np.maximum(cos_theta, 0.0) ** 8) * 3.2 + (np.maximum(cos_theta, 0.0) ** 90) * 16.0
            sun_disc = np.where(cos_theta > math.cos(math.radians(1.4)), 95.0, 0.0)
            sky += sun_col[None, None, :] * (mie + sun_disc)[:, :, None]
            # Golden-lit underside clouds
            c_thresh = 0.52 - (coverage - 0.45) * 0.4
            c_mask = np.clip((cloud_base * 0.68 + cloud_detail * 0.32 - c_thresh) * 3.0, 0.0, 1.0) * (up_t ** 0.25)
            silver_lining = np.maximum(cos_theta, 0.0) ** 4
            c_col = (
                np.array([0.32, 0.20, 0.28], dtype=np.float32)[None, None, :]
                + sun_col[None, None, :] * (1.2 + 4.5 * silver_lining)[:, :, None]
            )
            sky = sky * (1.0 - c_mask[:, :, None] * 0.88) + c_col * (c_mask[:, :, None] * 0.88)
            ground = np.array([0.14, 0.11, 0.10], dtype=np.float32) * (0.4 + 0.6 * horizon_t[:, :, None])
            preview_exp = 0.65

        elif key == "overcast_wet":
            zenith = np.array([0.46, 0.50, 0.56], dtype=np.float32) * 1.45
            horizon = fog_col * 1.65
            sky = zenith[None, None, :] * (up_t[:, :, None] ** 0.45) + horizon[None, None, :] * (
                1.0 - up_t[:, :, None] ** 0.45
            )
            # Thick layered rain-cloud deck with soft diffused sun break
            c_deck = 0.68 + 0.52 * (cloud_base * 0.65 + cloud_detail * 0.35)
            sky *= c_deck[:, :, None]
            sun_diffuse = (np.maximum(cos_theta, 0.0) ** 6) * 1.6 + (np.maximum(cos_theta, 0.0) ** 32) * 2.2
            sky += sun_col[None, None, :] * sun_diffuse[:, :, None]
            ground = np.array([0.14, 0.15, 0.16], dtype=np.float32) * (0.5 + 0.5 * horizon_t[:, :, None])
            preview_exp = 0.72

        else:  # night_race
            zenith = np.array([0.008, 0.013, 0.028], dtype=np.float32)
            horizon = np.array([0.045, 0.058, 0.088], dtype=np.float32)
            sky = zenith[None, None, :] * (up_t[:, :, None] ** 0.55) + horizon[None, None, :] * (
                1.0 - up_t[:, :, None] ** 0.55
            )
            # Subtle warm-white stadium circuit light pollution dome along horizon
            stadium_glow = np.exp(-((dy - 0.04) / 0.11) ** 2) * (0.65 + 0.35 * np.cos(az * 3.0))
            sky += np.array([0.16, 0.15, 0.13], dtype=np.float32)[None, None, :] * stadium_glow[:, :, None]
            # Crisp subtle stars in upper sky where clouds are thin
            star_rng = rng.random((h, w), dtype=np.float32)
            stars = np.where((star_rng > 0.9991) & (dy > 0.12), rng.uniform(0.6, 2.8, (h, w)), 0.0)
            c_mask = np.clip((cloud_base - 0.55) * 3.0, 0.0, 0.75) * (up_t ** 0.3)
            sky += stars[:, :, None] * (1.0 - c_mask[:, :, None]) * np.array([0.85, 0.92, 1.0], dtype=np.float32)
            # Dim moonlight glow
            moon_glow = (np.maximum(cos_theta, 0.0) ** 12) * 0.06
            sky += sun_col[None, None, :] * moon_glow[:, :, None]
            ground = np.array([0.018, 0.020, 0.026], dtype=np.float32) * (0.4 + 0.6 * horizon_t[:, :, None])
            preview_exp = 6.5

        # Smoothly blend hemisphere above/below horizon
        below_blend = np.clip((-dy) / 0.06, 0.0, 1.0)[:, :, None]
        hdr_img = (sky * (1.0 - below_blend) + ground * below_blend).astype(np.float32)

        hdr_path = os.path.join(out_dir, f"sky_{key}.hdr")
        png_path = os.path.join(out_dir, f"sky_{key}.png")
        write_radiance_hdr(hdr_img, hdr_path)
        stats = validate_radiance_hdr(hdr_path)
        hdr_stats[f"sky_{key}.hdr"] = stats

        # Save half-res 1024x512 ACES preview PNG for crisp fast inspection
        preview = aces_filmic_tonemap(hdr_img[::2, ::2, :], exposure=preview_exp)
        Image.fromarray(preview, mode="RGB").save(png_path, optimize=True)
        written.extend([hdr_path, png_path])

    return written, hdr_stats


def generate_all_textures(project_root: str) -> dict:
    out_dir = os.path.join(project_root, "SharedAssets", "Textures")
    os.makedirs(out_dir, exist_ok=True)
    weather_cfg = os.path.join(project_root, "Configs", "weather_presets.json")
    rng = np.random.default_rng(20260401)

    all_files: List[str] = []
    print("[Textures] Generating 2048x2048 Asphalt PBR + Unity MaskMap + UE5 ORM...")
    all_files.extend(generate_asphalt_set(out_dir, rng))
    print("[Textures] Generating 1024x1024 Carbon Fiber 2x2 Twill PBR...")
    all_files.extend(generate_carbon_set(out_dir, rng))
    print("[Textures] Generating 1024x1024 Tire Slick & Sidewall PBR...")
    all_files.extend(generate_tire_set(out_dir, rng))
    print("[Textures] Generating Kerb / Gravel / Grass / Concrete / Guardrail PBR...")
    all_files.extend(generate_kerb_set(out_dir, rng))
    all_files.extend(generate_gravel_set(out_dir, rng))
    all_files.extend(generate_grass_set(out_dir, rng))
    all_files.extend(generate_concrete_wall_set(out_dir, rng))
    all_files.extend(generate_guardrail_set(out_dir, rng))
    print("[Textures] Generating Catch-Fence & Foliage Alpha Masks...")
    all_files.extend(generate_catchfence_set(out_dir))
    all_files.extend(generate_foliage_set(out_dir, rng))
    print("[Textures] Generating Pit Building PBR + Emissive...")
    all_files.extend(generate_pit_building_set(out_dir, rng))
    print("[Textures] Generating Brake Boards (50/100/150) & Sponsor Atlas...")
    all_files.extend(generate_brake_boards(out_dir))
    all_files.append(generate_sponsor_atlas(out_dir))
    print("[Textures] Generating 4 Equirectangular Radiance RGBE .hdr + ACES .png Skies...")
    sky_files, hdr_stats = generate_sky_hdrs(out_dir, weather_cfg, rng)
    all_files.extend(sky_files)

    return {
        "files": [os.path.relpath(p, project_root).replace("\\", "/") for p in all_files],
        "hdr_validation": hdr_stats,
        "count": len(all_files),
    }


if __name__ == "__main__":
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    res = generate_all_textures(root)
    print(f"[Textures] Generated {res['count']} files successfully.")
    for k, v in res["hdr_validation"].items():
        print(f"  HDR {k}: {v}")
