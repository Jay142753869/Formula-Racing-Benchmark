#!/usr/bin/env python3
"""
Side-by-Side Screenshot Comparison Grid Composer for Formula-Racing-Benchmark.

Scans Results/Screenshots/<batch_id>/<engine>/ for the 10 unified shot IDs defined in
Configs/benchmark_matrix.json (01_sunny_cockpit .. 10_high_speed_320) and composes
labeled 3-column comparison PNGs (Unity URP | Unity HDRP | Unreal Engine 5) with
capture status, without attaching unrelated performance data.

Missing engine shots are rendered cleanly as "NOT_TESTED — No verified capture"
panels; no fake engine imagery or fabricated metrics are ever synthesized.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from Analysis.batch_evidence import Batch


ENGINE_SPECS = [
    {
        "key": "unity_urp",
        "label": "Unity 6 URP",
        "accent": (56, 189, 248),
    },
    {
        "key": "unity_hdrp",
        "label": "Unity 6 HDRP",
        "accent": (167, 139, 250),
    },
    {
        "key": "ue5",
        "label": "Unreal Engine 5",
        "accent": (245, 158, 11),
    },
]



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


def find_shot_file(directory: Path, shot_id: str, expected_size: tuple) -> Optional[Path]:
    """Only accept one exact, decodable PNG from the selected run."""
    candidates = {p for sub in ("", "Screenshots", "screenshots")
                  if (p := directory / sub / f"{shot_id}.png").is_file()}
    if len(candidates) != 1:
        return None
    path = candidates.pop()
    try:
        if directory.resolve() not in path.resolve().parents:
            return None
        with Image.open(path) as img:
            if img.format != "PNG" or img.size != expected_size:
                return None
            img.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    return path


def _verified_shots(batch: Batch, shots_dir: Path, cfg: dict) -> dict:
    runs = {}
    width, height = cfg["resolutions"]["primary"]
    for spec in ENGINE_SPECS:
        key = spec["key"]
        entries = batch.entries(key, "SCREENSHOT_BATCH")
        if len(entries) != 1:
            continue
        try:
            runs[key] = batch.check(shots_dir / key, entries[0], {
                "engine": key, "test_id": "SCREENSHOT_BATCH", "suite": "screenshots",
                "repeat": 1, "experiment": "Visual", "seed": cfg["rules"]["fixed_seed"],
            }, {
                "id": "SCREENSHOT_BATCH", "suite": "screenshots", "capture_shots": 1,
                "scenario": "showcase", "quality": "quality", "width": width, "height": height,
                "ablation": "none", "cpu_sim_load": 0, "repeats": 1,
                "camera": "tcam", "weather": "sunny_noon", "cars": 22,
            })
        except (OSError, KeyError, TypeError, ValueError) as exc:
            print(f"Excluded screenshot run {key}: {exc}", file=sys.stderr)
    return runs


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
    t2 = "No verified capture"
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
    runs: dict,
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

        run = runs.get(spec["key"])
        shot_file = None
        if run:
            cfg = run["config"]
            shot_file = find_shot_file(screenshots_dir / spec["key"], shot_id, (cfg["width"], cfg["height"]))
            hashes = run.get("sha256")
            if shot_file:
                expected = hashes.get(shot_file.name) if isinstance(hashes, dict) else None
                if hashlib.sha256(shot_file.read_bytes()).hexdigest() != str(expected).lower():
                    shot_file = None
        found = shot_file is not None

        # Panel header box
        draw.rectangle([px, hdr_y, px + panel_w, img_y], fill=(30, 41, 59))
        draw.rectangle([px, hdr_y, px + 6, img_y], fill=accent)
        draw.text((px + 18, hdr_y + 13), spec["label"], fill=(248, 250, 252), font=f_panel_hdr)

        badge_text = "CAPTURED" if found else "NOT_TESTED"
        badge_color = (134, 239, 172) if found else (251, 191, 36)

        bbox = draw.textbbox((0, 0), badge_text, font=f_badge)
        bw = bbox[2] - bbox[0]
        draw.text((px + panel_w - bw - 16, hdr_y + 17), badge_text, fill=badge_color, font=f_badge)

        if found and shot_file is not None:
            with Image.open(shot_file) as src_img:
                panel_img = fit_cover_or_contain(src_img, panel_w, panel_h)
            canvas.paste(panel_img, (px, img_y))
            engine_statuses[spec["key"]] = {"status": "FOUND", "run_id": run["run_id"], "source_path": str(shot_file)}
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
    batch_id: Optional[str] = None,
) -> Dict[str, object]:
    cfg_dir = configs_dir if configs_dir is not None else (repo_root / "Configs")
    shots_dir = screenshots_dir if screenshots_dir is not None else (repo_root / "Results" / "Screenshots")
    out_dir = output_dir if output_dir is not None else (shots_dir / "Comparisons")
    # master_csv remains accepted solely for compatibility with older launchers.
    batch = Batch(shots_dir.parent / "RawData", batch_id, cfg_dir)
    shots_dir = shots_dir / batch.id

    bench_cfg = json.loads((cfg_dir / "benchmark_matrix.json").read_text(encoding="utf-8"))
    shot_plan = bench_cfg.get("screenshot_capture_plan", [])
    runs = _verified_shots(batch, shots_dir, bench_cfg)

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
            runs=runs,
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
        "schema_version": "2.0.0",
        "batch_id": batch.id,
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
    parser.add_argument("--master-csv", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--batch-id", help="Select one screenshot batch (default latest)")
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
        batch_id=args.batch_id,
    )
    print(
        f"Composed {manifest['shots_total']} comparison grids "
        f"(Found panels: {manifest['panels_found']}, NOT_TESTED panels: {manifest['panels_not_tested']})."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
