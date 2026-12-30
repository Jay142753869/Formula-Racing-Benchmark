#!/usr/bin/env python3
"""
Side-by-Side Screenshot Comparison Grid Composer for Formula-Racing-Benchmark.

Scans Results/Screenshots/<engine>/ for the 10 unified shot IDs defined in
Configs/benchmark_matrix.json (01_sunny_cockpit .. 10_high_speed_320) and composes
labeled 3-column comparison PNGs (Unity URP | Unity HDRP | Unreal Engine 5) with
title banners and metric badges.

Missing engine shots are rendered cleanly as "NOT_TESTED — Engine Build Pending"
panels; no fake engine imagery or fabricated metrics are ever synthesized.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

ENGINE_SPECS = [
    {
        "key": "unity_urp",
        "label": "Unity 6 URP",
        "aliases": ["unity_urp", "Unity-URP", "UnityURP", "urp"],
        "accent": (56, 189, 248),
    },
    {
        "key": "unity_hdrp",
        "label": "Unity 6 HDRP",
        "aliases": ["unity_hdrp", "Unity-HDRP", "UnityHDRP", "hdrp"],
        "accent": (167, 139, 250),
    },
    {
        "key": "ue5",
        "label": "Unreal Engine 5",
        "aliases": ["ue5", "UE5", "Unreal-Engine", "UnrealEngine5"],
        "accent": (245, 158, 11),
    },
]

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".webp")


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = []
    if bold:
        candidates.extend([
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/calibrib.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ])
    else:
        candidates.extend([
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/calibri.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ])
    for font_path in candidates:
        if Path(font_path).exists():
            try:
                return ImageFont.truetype(font_path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def find_shot_file(screenshots_dir: Path, aliases: List[str], shot_id: str) -> Optional[Path]:
    """
    Locate an existing engine screenshot for shot_id across canonical folder aliases.
    Checks direct <engine_dir>/<shot_id>.<ext> first, then nested <engine_dir>/Screenshots/
    and <engine_dir>/screenshots/ fallbacks so captured shots are never missed.
    """
    candidate_dirs: List[Path] = []
    for alias in aliases:
        eng_dir = screenshots_dir / alias
        if not eng_dir.is_dir():
            continue
        candidate_dirs.append(eng_dir)
        for sub_name in ("Screenshots", "screenshots"):
            sub_dir = eng_dir / sub_name
            if sub_dir.is_dir():
                candidate_dirs.append(sub_dir)

    for search_dir in candidate_dirs:
        for ext in IMAGE_EXTS:
            direct = search_dir / f"{shot_id}{ext}"
            if direct.is_file() and direct.stat().st_size > 0:
                return direct
        # Fallback: prefix match (e.g., 01_sunny_cockpit_1920x1200.png)
        for p in sorted(search_dir.iterdir()):
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS and p.stem.lower().startswith(shot_id.lower()):
                if p.stat().st_size > 0:
                    return p
    return None


def load_metric_badges(master_csv: Optional[Path]) -> Dict[Tuple[str, str], str]:
    """
    Build optional (engine_key, weather) -> badge string from REAL COMPLETED rows
    in benchmark_master_table.csv. Unexecuted rows are ignored.
    """
    badges: Dict[Tuple[str, str], str] = {}
    if master_csv is None or not master_csv.is_file():
        return badges
    try:
        with master_csv.open("r", encoding="utf-8", newline="") as fp:
            reader = csv.DictReader(fp)
            for row in reader:
                if (row.get("status") or "").strip().upper() != "COMPLETED":
                    continue
                eng = (row.get("engine") or "").strip()
                weather = (row.get("weather") or "").strip()
                fps = (row.get("avg_fps_mean") or "").strip()
                low1 = (row.get("fps_1pct_low_mean") or "").strip()
                vram = (row.get("vram_peak_mb_mean") or "").strip()
                if not eng or not weather or not fps:
                    continue
                key = (eng, weather)
                if key not in badges:
                    parts = [f"Avg {float(fps):.1f} FPS"]
                    if low1:
                        parts.append(f"1% Low {float(low1):.1f}")
                    if vram:
                        parts.append(f"VRAM {float(vram):.0f} MB")
                    badges[key] = " | ".join(parts)
    except (OSError, ValueError):
        return {}
    return badges


def fit_cover_or_contain(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Letterbox-resize screenshot preserving exact aspect ratio without distorting visuals."""
    canvas = Image.new("RGB", (target_w, target_h), (15, 23, 42))
    src = img.convert("RGB")
    scale = min(target_w / src.width, target_h / src.height)
    new_w = max(1, int(round(src.width * scale)))
    new_h = max(1, int(round(src.height * scale)))
    resized = src.resize((new_w, new_h), Image.Resampling.LANCZOS)
    off_x = (target_w - new_w) // 2
    off_y = (target_h - new_h) // 2
    canvas.paste(resized, (off_x, off_y))
    return canvas


def render_not_tested_panel(
    panel_w: int,
    panel_h: int,
    engine_label: str,
    shot_id: str,
    accent: Tuple[int, int, int],
) -> Image.Image:
    """Render a clean dark placeholder panel explicitly labeled NOT_TESTED."""
    img = Image.new("RGB", (panel_w, panel_h), (22, 30, 46))
    draw = ImageDraw.Draw(img)

    # Subtle diagonal hatching pattern for immediate visual distinction
    step = 32
    hatch_color = (30, 41, 59)
    for x in range(-panel_h, panel_w + panel_h, step):
        draw.line([(x, 0), (x + panel_h, panel_h)], fill=hatch_color, width=1)

    # Center card
    card_w = int(panel_w * 0.78)
    card_h = int(panel_h * 0.42)
    cx0 = (panel_w - card_w) // 2
    cy0 = (panel_h - card_h) // 2
    cx1 = cx0 + card_w
    cy1 = cy0 + card_h
    draw.rectangle([cx0, cy0, cx1, cy1], fill=(15, 23, 42), outline=accent, width=2)

    f_title = _load_font(28, bold=True)
    f_sub = _load_font(20, bold=False)
    f_meta = _load_font(16, bold=False)

    t1 = "NOT_TESTED"
    t2 = "Engine Build Pending"
    t3 = f"{engine_label}  |  {shot_id}.png"

    for text, font, color, y_frac in [
        (t1, f_title, accent, 0.24),
        (t2, f_sub, (226, 232, 240), 0.54),
        (t3, f_meta, (148, 163, 184), 0.78),
    ]:
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        tx = cx0 + (card_w - tw) // 2
        ty = cy0 + int(card_h * y_frac) - (bbox[3] - bbox[1]) // 2
        draw.text((tx, ty), text, fill=color, font=font)

    return img


def compose_single_shot_grid(
    shot_meta: Dict[str, object],
    screenshots_dir: Path,
    out_path: Path,
    metric_badges: Dict[Tuple[str, str], str],
    panel_w: int = 960,
    panel_h: int = 600,
) -> Dict[str, object]:
    """Compose a 3-panel comparison PNG (URP | HDRP | UE5) for a single unified shot."""
    shot_id = str(shot_meta["id"])
    weather = str(shot_meta.get("weather", ""))
    camera = str(shot_meta.get("camera", ""))
    cars = int(shot_meta.get("cars", 1))
    track_dist = float(shot_meta.get("track_dist_m", 0.0))

    margin = 20
    gap = 18
    banner_h = 84
    panel_hdr_h = 54
    footer_h = 34

    total_w = margin * 2 + panel_w * 3 + gap * 2
    total_h = banner_h + panel_hdr_h + panel_h + footer_h + margin

    canvas = Image.new("RGB", (total_w, total_h), (11, 17, 32))
    draw = ImageDraw.Draw(canvas)

    # Top title banner
    draw.rectangle([0, 0, total_w, banner_h], fill=(15, 23, 42))
    draw.line([(0, banner_h - 1), (total_w, banner_h - 1)], fill=(51, 65, 85), width=2)

    f_banner_title = _load_font(28, bold=True)
    f_banner_sub = _load_font(18, bold=False)
    f_panel_hdr = _load_font(21, bold=True)
    f_badge = _load_font(16, bold=False)
    f_footer = _load_font(15, bold=False)

    title_text = f"SHOT {shot_id}  —  Cross-Engine Visual Comparison"
    sub_text = (
        f"Weather: {weather}   |   Camera: {camera}   |   "
        f"Cars: {cars}   |   Track Distance: {track_dist:.1f} m"
    )
    draw.text((margin, 14), title_text, fill=(248, 250, 252), font=f_banner_title)
    draw.text((margin, 50), sub_text, fill=(148, 163, 184), font=f_banner_sub)

    engine_statuses: Dict[str, Dict[str, object]] = {}

    for idx, spec in enumerate(ENGINE_SPECS):
        px = margin + idx * (panel_w + gap)
        hdr_y = banner_h + 8
        img_y = hdr_y + panel_hdr_h
        accent = spec["accent"]

        shot_file = find_shot_file(screenshots_dir, spec["aliases"], shot_id)
        found = shot_file is not None

        # Panel header box
        draw.rectangle([px, hdr_y, px + panel_w, img_y], fill=(30, 41, 59))
        draw.rectangle([px, hdr_y, px + 6, img_y], fill=accent)
        draw.text((px + 18, hdr_y + 13), spec["label"], fill=(248, 250, 252), font=f_panel_hdr)

        badge_text = metric_badges.get((spec["key"], weather))
        if not badge_text:
            badge_text = "CAPTURED (No Perf CSV)" if found else "Status: NOT_TESTED"
        badge_color = (134, 239, 172) if found else (251, 191, 36)

        bbox = draw.textbbox((0, 0), badge_text, font=f_badge)
        bw = bbox[2] - bbox[0]
        draw.text((px + panel_w - bw - 16, hdr_y + 17), badge_text, fill=badge_color, font=f_badge)

        if found and shot_file is not None:
            with Image.open(shot_file) as src_img:
                panel_img = fit_cover_or_contain(src_img, panel_w, panel_h)
            canvas.paste(panel_img, (px, img_y))
            engine_statuses[spec["key"]] = {"status": "FOUND", "source_path": str(shot_file)}
        else:
            placeholder = render_not_tested_panel(panel_w, panel_h, spec["label"], shot_id, accent)
            canvas.paste(placeholder, (px, img_y))
            engine_statuses[spec["key"]] = {"status": "NOT_TESTED", "source_path": None}

        draw.rectangle([px, hdr_y, px + panel_w, img_y + panel_h], outline=(51, 65, 85), width=2)

    footer_text = (
        "Formula-Racing-Benchmark Phase 0 | Unified SharedAssets & Vertical FOV Contract | "
        "Missing panels explicitly marked NOT_TESTED"
    )
    draw.text((margin, total_h - footer_h + 6), footer_text, fill=(100, 116, 139), font=f_footer)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", optimize=True)

    return {
        "shot_id": shot_id,
        "weather": weather,
        "camera": camera,
        "cars": cars,
        "track_dist_m": track_dist,
        "output_png": str(out_path),
        "engines": engine_statuses,
    }


def compose_contact_sheet(
    shot_records: List[Dict[str, object]],
    out_path: Path,
    thumb_w: int = 1280,
) -> None:
    """Stack resized thumbnails of all 10 comparison strips into one overview contact sheet."""
    if not shot_records:
        return

    thumbs: List[Image.Image] = []
    for rec in shot_records:
        p = Path(str(rec["output_png"]))
        if p.is_file():
            with Image.open(p) as im:
                scale = thumb_w / im.width
                th = max(1, int(round(im.height * scale)))
                thumbs.append(im.convert("RGB").resize((thumb_w, th), Image.Resampling.LANCZOS))

    if not thumbs:
        return

    header_h = 64
    gap = 12
    total_h = header_h + sum(t.height for t in thumbs) + gap * (len(thumbs) + 1)
    sheet = Image.new("RGB", (thumb_w + 24, total_h), (11, 17, 32))
    draw = ImageDraw.Draw(sheet)
    f_hdr = _load_font(24, bold=True)
    draw.text(
        (16, 18),
        "Formula-Racing-Benchmark | Complete 10-Shot Cross-Engine Contact Sheet",
        fill=(248, 250, 252),
        font=f_hdr,
    )

    y = header_h + gap
    for t in thumbs:
        sheet.paste(t, (12, y))
        y += t.height + gap

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)


def run_compose(
    repo_root: Path,
    configs_dir: Optional[Path] = None,
    screenshots_dir: Optional[Path] = None,
    output_dir: Optional[Path] = None,
    master_csv: Optional[Path] = None,
    panel_w: int = 960,
    panel_h: int = 600,
) -> Dict[str, object]:
    cfg_dir = configs_dir if configs_dir is not None else (repo_root / "Configs")
    shots_dir = screenshots_dir if screenshots_dir is not None else (repo_root / "Results" / "Screenshots")
    out_dir = output_dir if output_dir is not None else (shots_dir / "Comparisons")
    csv_path = master_csv if master_csv is not None else (repo_root / "Results" / "CSV" / "benchmark_master_table.csv")

    bench_cfg = json.loads((cfg_dir / "benchmark_matrix.json").read_text(encoding="utf-8"))
    shot_plan = bench_cfg.get("screenshot_capture_plan", [])
    metric_badges = load_metric_badges(csv_path)

    records: List[Dict[str, object]] = []
    found_total = 0
    not_tested_total = 0

    for shot in shot_plan:
        shot_id = str(shot["id"])
        out_png = out_dir / f"{shot_id}_comparison.png"
        rec = compose_single_shot_grid(
            shot_meta=shot,
            screenshots_dir=shots_dir,
            out_path=out_png,
            metric_badges=metric_badges,
            panel_w=panel_w,
            panel_h=panel_h,
        )
        for eng_info in rec["engines"].values():
            if eng_info["status"] == "FOUND":
                found_total += 1
            else:
                not_tested_total += 1
        records.append(rec)

    contact_sheet_path = out_dir / "00_all_shots_contact_sheet.png"
    compose_contact_sheet(records, contact_sheet_path)

    manifest = {
        "schema_version": "1.0.0",
        "shots_total": len(records),
        "panels_found": found_total,
        "panels_not_tested": not_tested_total,
        "contact_sheet": str(contact_sheet_path),
        "comparisons": records,
    }
    manifest_path = out_dir / "comparison_manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Compose labeled URP | HDRP | UE5 side-by-side screenshot comparisons")
    parser.add_argument("--repo-root", default=None, help="Repository root directory")
    parser.add_argument("--configs-dir", default=None, help="Override Configs/ directory")
    parser.add_argument("--screenshots-dir", default=None, help="Override Results/Screenshots/ directory")
    parser.add_argument("--output-dir", default=None, help="Override output directory for comparison PNGs")
    parser.add_argument("--master-csv", default=None, help="Optional benchmark_master_table.csv for metric badges")
    parser.add_argument("--panel-width", type=int, default=960, help="Width per engine panel (default: 960)")
    parser.add_argument("--panel-height", type=int, default=600, help="Height per engine panel (default: 600)")
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve() if args.repo_root else Path(__file__).resolve().parents[2]
    manifest = run_compose(
        repo_root=repo_root,
        configs_dir=Path(args.configs_dir) if args.configs_dir else None,
        screenshots_dir=Path(args.screenshots_dir) if args.screenshots_dir else None,
        output_dir=Path(args.output_dir) if args.output_dir else None,
        master_csv=Path(args.master_csv) if args.master_csv else None,
        panel_w=args.panel_width,
        panel_h=args.panel_height,
    )
    print(
        f"Composed {manifest['shots_total']} comparison grids "
        f"(Found panels: {manifest['panels_found']}, NOT_TESTED panels: {manifest['panels_not_tested']})."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
