#!/usr/bin/env python3
"""
smart gallery manifest sync & auto-renamer for rwyn.app/gallery/

How it detects the game automatically:
  1) if --game is passed explicitly, uses that for all newly added files
  2) otherwise, checks the filename prefix before "-01" / "_01" (e.g. ZenlessZoneZero-01.jpg -> "Zenless Zone Zero"
     DeathStranding-04.png -> "Death Stranding", ArknightsEndfield-01.jpg -> "Arknights: Endfield")
     - Known special titles/punctuation live in GAME_ALIASES below
     - Any unknown CamelCase/PascalCase name is automatically split into words (e.g. EldenRing-01 -> "Elden Ring")
  3) if the file is placed inside a subfolder (e.g. assets/img/gallery_img/Death Stranding/20261210_1.jpg)
     the folder name is used as the game name

usage examples:
  1) drop named files (e.g. ZenlessZoneZero-01.jpg, DeathStranding-01.png) and run:
       python gallery/sync_gallery.py

  2) drop raw steam screenshots/artowrks and auto-rename + tag them for a game:
       python gallery/sync_gallery.py --game "Death Stranding" --rename

  3) re-detect game names from filenames for existing entries (keeps location/caption/uploader):
       python gallery/sync_gallery.py --fix-games
"""

import argparse
import datetime
import hashlib
import html
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import quote, unquote
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
IMG_DIR = ROOT / "assets" / "img" / "gallery_img"
DATA_FILE = ROOT / "gallery" / "gallery-data.js"
SHARE_DIR = ROOT / "gallery" / "s"
FONTS_DIR = ROOT / "gallery" / "fonts"
FONT_AUTHOR = FONTS_DIR / "Sora-SemiBold.ttf"
FONT_URL = FONTS_DIR / "JetBrainsMono-Regular.ttf"
SITE_ORIGIN = "https://rwyn.app"
WM_URL_TEXT = "rwyn.app/gallery"
DEFAULT_WM_OPACITY = 0.75
DEFAULT_WM_PAD_X = 28
DEFAULT_WM_PAD_Y = 46
VALID_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

# doesnt necessarily need it, but works better for some games
GAME_ALIASES = {
    "arknightsendfield": "Arknights: Endfield",
    "endfield": "Arknights: Endfield",
    "zenlesszonezero": "Zenless Zone Zero",
    "zzz": "Zenless Zone Zero",
    "deathstranding": "Death Stranding",
    "deathstrandingdc": "Death Stranding",
    "dmc5": "Devil May Cry 5",
    "devilmaycry5": "Devil May Cry 5",
    "cyberpunk2077": "Cyberpunk 2077",
    "cp2077": "Cyberpunk 2077",
    "titanfall2": "Titanfall 2",
    "tf2": "Titanfall 2",
    "nikke": "Goddess of Victory: NIKKE",
    "fallout4": "Fallout 4",
    "battlefront2": "Star Wars Battlefront II",
}


def slugify_game(game: str) -> str:
    """'Arknights: Endfield' -> 'ArknightsEndfield'"""
    return "".join(re.findall(r"[A-Za-z0-9]+", game)) or "Shot"


def humanize_slug(raw: str) -> str:
    """Convert 'ZenlessZoneZero' or 'SilentHill2' or 'elden_ring' into a clean display title."""
    compact = re.sub(r"[^A-Za-z0-9]", "", raw).lower()
    if compact in GAME_ALIASES:
        return GAME_ALIASES[compact]

    # replace underscores/hyphens with spaces first
    s = re.sub(r"[_\-]+", " ", raw).strip()
    # split CamelCase : zenlesszone > zenless zone
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    s = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    s = re.sub(r"(?<=[A-Za-z])(?=\d)", " ", s)
    s = re.sub(r"(?<=\d)(?=[A-Za-z])", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s or "Screenshot"


def infer_game(path: Path) -> str:
    """Infer game title from filename prefix or parent subfolder."""
    # 1) check subfoldre (e.g. gallery_img/Death Stranding/20261210_1.jpg)
    rel_parts = path.relative_to(IMG_DIR).parts
    if len(rel_parts) > 1:
        folder_name = rel_parts[0]
        return humanize_slug(folder_name)

    stem = path.stem
    # 2) match "<GamePrefix>-<num>" or "<GamePrefix>_<num>" (ignore pure timestamp names like 20261208192616_1)
    m = re.match(r"^([A-Za-z][A-Za-z0-9 _]*?)[-_]\d+$", stem)
    if m:
        return humanize_slug(m.group(1))

    # 3) if filename itself is alphabetic words (e.g. "DeathStranding.png")
    if re.match(r"^[A-Za-z][A-Za-z0-9 _]*$", stem):
        return humanize_slug(stem)

    return "Other"


def load_existing() -> list:
    if not DATA_FILE.exists():
        return []
    text = DATA_FILE.read_text(encoding="utf-8")
    m = re.search(r"window\.GALLERY_SHOTS\s*=\s*(\[[\s\S]*\])\s*;?", text)
    if not m:
        return []
    return json.loads(m.group(1))


def extract_date(filename: str, path: Path) -> str:
    m = re.match(r"^(\d{4})(\d{2})(\d{2})", filename)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    ts = path.stat().st_mtime
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")


def next_number_for_prefix(prefix: str, existing_names: set) -> int:
    pat = re.compile(rf"^{re.escape(prefix)}-(\d+)\.", re.IGNORECASE)
    max_n = 0
    for name in existing_names:
        m = pat.match(name)
        if m:
            max_n = max(max_n, int(m.group(1)))
    return max_n + 1


def scan_disk_files() -> dict:
    """Return {relative_posix_path: Path} for all images inside IMG_DIR (including subfolders)."""
    found = {}
    for p in sorted(IMG_DIR.rglob("*")):
        if p.is_file() and p.suffix.lower() in VALID_EXTS:
            rel = p.relative_to(IMG_DIR).as_posix()
            found[rel] = p
    return found


def apply_watermark(img_path: Path, author: str = "Rwyn", opacity: float = DEFAULT_WM_OPACITY,
                    pad_x_1080: int = DEFAULT_WM_PAD_X, pad_y_1080: int = DEFAULT_WM_PAD_Y) -> None:
    """Stamp subtle Style-A watermark (Sora SemiBold + thin line + JetBrains Mono) in bottom-left corner."""
    opacity = max(0.05, min(1.0, float(opacity)))
    orig_format = None
    with Image.open(img_path) as src_im:
        orig_format = src_im.format
        base = src_im.convert("RGBA")

    W, H = base.size
    scale = H / 1080.0
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    f_auth = ImageFont.truetype(str(FONT_AUTHOR), max(12, int(20 * scale)))
    f_url = ImageFont.truetype(str(FONT_URL), max(9, int(11.5 * scale)))

    pad_x = int(pad_x_1080 * scale)
    pad_y = int(pad_y_1080 * scale)
    gap = max(3, int(6 * scale))

    b1 = d.textbbox((0, 0), author, font=f_auth)
    b2 = d.textbbox((0, 0), WM_URL_TEXT, font=f_url)
    h1, w1 = b1[3] - b1[1], b1[2] - b1[0]
    h2, w2 = b2[3] - b2[1], b2[2] - b2[0]
    line_w = max(w1, w2)

    y_url = H - pad_y - h2 - b2[1]
    y_line = H - pad_y - h2 - gap
    y_auth = y_line - gap - h1 - b1[1]

    a_auth = int(255 * opacity)
    a_line = int(110 * opacity)
    a_url = int(218 * opacity)
    a_sh = int(205 * opacity)

    d.text((pad_x, y_auth), author, font=f_auth, fill=(255, 255, 255, a_auth))
    d.line([(pad_x, y_line), (pad_x + line_w, y_line)], fill=(255, 255, 255, a_line), width=max(1, int(1 * scale)))
    d.text((pad_x, y_url), WM_URL_TEXT, font=f_url, fill=(235, 237, 248, a_url))

    alpha_ch = ov.split()[3]
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh.paste((0, 0, 0, a_sh), (0, max(1, int(1 * scale))), alpha_ch)
    sh = sh.filter(ImageFilter.GaussianBlur(max(2, int(4 * scale))))
    ov = Image.alpha_composite(sh, ov)

    final_rgb = Image.alpha_composite(base, ov).convert("RGB")
    ext = img_path.suffix.lower()
    if ext in (".jpg", ".jpeg"):
        final_rgb.save(img_path, format="JPEG", quality=93, subsampling=0)
    elif ext == ".webp":
        final_rgb.save(img_path, format="WEBP", quality=92)
    else:
        final_rgb.save(img_path, format=orig_format or "PNG")


def generate_share_pages(shots: list) -> int:
    """Generate lightweight SEO-safe (noindex, follow) per-shot share pages for Discord/X/Telegram embeds."""
    SHARE_DIR.mkdir(parents=True, exist_ok=True)
    active_ids = set()

    for shot in shots:
        shot_id = shot.get("id", "").strip()
        if not shot_id:
            continue
        active_ids.add(shot_id)

        game = shot.get("game") or "Screenshot"
        location = shot.get("location") or ""
        uploader = shot.get("uploader") or "Rwyn"
        res = (shot.get("res") or "").replace("x", "×")
        date = shot.get("date") or ""
        caption = shot.get("caption") or ""

        title_parts = [game]
        if location:
            title_parts.append(location)
        og_title = " · ".join(title_parts)

        desc_parts = [f"by {uploader}"]
        if res:
            desc_parts.append(res)
        if date:
            desc_parts.append(date)
        if caption:
            desc_parts.append(caption)
        og_desc = " · ".join(desc_parts)

        src = shot.get("src", "")
        if src.startswith(("http://", "https://")):
            img_url = src
        else:
            clean_src = src.lstrip("./")
            img_url = f"{SITE_ORIGIN}/{clean_src}"

        w_tag = h_tag = ""
        if "x" in (shot.get("res") or ""):
            w, h = shot["res"].split("x", 1)
            w_tag = f'<meta property="og:image:width" content="{html.escape(w)}">\n'
            h_tag = f'<meta property="og:image:height" content="{html.escape(h)}">\n'

        share_url = f"{SITE_ORIGIN}/gallery/s/{quote(shot_id)}/"
        redirect_target = f"../../#{quote(shot_id)}"

        page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{html.escape(og_title)} — Rwyn Gallery</title>
<meta name="robots" content="noindex, follow">
<meta name="theme-color" content="#9b6dff">
<link rel="canonical" href="{SITE_ORIGIN}/gallery/">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Rwyn's Gallery">
<meta property="og:url" content="{html.escape(share_url)}">
<meta property="og:title" content="{html.escape(og_title)}">
<meta property="og:description" content="{html.escape(og_desc)}">
<meta property="og:image" content="{html.escape(img_url)}">
{w_tag}{h_tag}<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{html.escape(og_title)}">
<meta name="twitter:description" content="{html.escape(og_desc)}">
<meta name="twitter:image" content="{html.escape(img_url)}">
<meta http-equiv="refresh" content="0;url={html.escape(redirect_target)}">
<script>location.replace({json.dumps(redirect_target)});</script>
</head>
<body style="background:#06050a;color:#e9e4ff;font-family:sans-serif;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;">
<p>Opening frame in <a href="{html.escape(redirect_target)}" style="color:#4fc3ff;">Rwyn's Gallery</a>…</p>
</body>
</html>
"""
        out_dir = SHARE_DIR / shot_id
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "index.html"
        if not out_file.exists() or out_file.read_text(encoding="utf-8") != page_html:
            out_file.write_text(page_html, encoding="utf-8")

    # Remove stale share folders for deleted shots
    for child in list(SHARE_DIR.iterdir()):
        if child.is_dir() and child.name not in active_ids:
            shutil.rmtree(child)
            print(f"[removed stale share page] gallery/s/{child.name}/")

    return len(active_ids)


def main():
    parser = argparse.ArgumentParser(description="Sync assets/img/gallery_img/ into gallery/gallery-data.js")
    parser.add_argument("--game", default=None, help="Explicit game name for newly added screenshots (auto-detected if omitted)")
    parser.add_argument("--uploader", default="Rwyn", help="Uploader name for newly added screenshots")
    parser.add_argument("--location", default="", help="Optional in-game location for newly added screenshots")
    parser.add_argument("--rename", action="store_true", help="Force-rename newly added root files too (subfolder files auto-rename by default)")
    parser.add_argument("--no-rename", action="store_true", help="Disable automatic renaming even inside game subfolders")
    parser.add_argument("--fix-games", action="store_true", help="Re-infer game names from filenames for existing entries")
    parser.add_argument("--no-watermark", action="store_true", help="Skip automatic watermarking of new images")
    parser.add_argument("--wm-opacity", type=float, default=DEFAULT_WM_OPACITY, help=f"Watermark opacity 0.05..1.0 (default: {DEFAULT_WM_OPACITY})")
    parser.add_argument("--wm-y", type=int, default=DEFAULT_WM_PAD_Y, help=f"Bottom offset in px @ 1080p (default: {DEFAULT_WM_PAD_Y})")
    args = parser.parse_args()

    IMG_DIR.mkdir(parents=True, exist_ok=True)
    existing = load_existing()
    disk_files = scan_disk_files()

    by_rel = {}
    ordered_kept = []
    fixed = 0

    for entry in existing:
        src = entry.get("src", "")
        rel = unquote(src.replace("../assets/img/gallery_img/", "").lstrip("/"))
        if rel in disk_files:
            if args.fix_games:
                detected = infer_game(disk_files[rel])
                if detected != "Other" and entry.get("game") != detected:
                    print(f"[fixed game] {rel}: {entry.get('game')} -> {detected}")
                    entry["game"] = detected
                    fixed += 1
            by_rel[rel] = entry
            ordered_kept.append(entry)
        else:
            print(f"[removed missing] {rel}")

    new_rels = [rel for rel in sorted(disk_files.keys()) if rel not in by_rel]
    all_basenames = {Path(rel).name for rel in disk_files.keys()}

    added = 0
    for rel in new_rels:
        p = disk_files[rel]
        orig_name = p.name
        date_str = extract_date(orig_name, p)
        game_name = args.game if args.game else infer_game(p)
        target = p
        in_subfolder = len(p.relative_to(IMG_DIR).parts) > 1
        prefix = slugify_game(game_name)
        already_named = bool(re.match(rf"^{re.escape(prefix)}-\d+\.", orig_name, re.IGNORECASE))

        should_rename = (not args.no_rename) and (args.rename or (in_subfolder and not already_named))
        if should_rename:
            next_n = next_number_for_prefix(prefix, all_basenames)
            new_name = f"{prefix}-{next_n:02d}{p.suffix.lower()}"
            while new_name in all_basenames:
                next_n += 1
                new_name = f"{prefix}-{next_n:02d}{p.suffix.lower()}"
            target = p.parent / new_name
            p.rename(target)
            all_basenames.discard(orig_name)
            all_basenames.add(new_name)
            rel = target.relative_to(IMG_DIR).as_posix()
            print(f"[renamed] {orig_name} -> {new_name}")

        with Image.open(target) as im:
            w, h = im.size

        encoded_rel = quote(rel, safe="/")
        ordered_kept.append({
            "id": target.stem,
            "src": f"../assets/img/gallery_img/{encoded_rel}",
            "uploader": args.uploader,
            "game": game_name,
            "location": args.location,
            "date": date_str,
            "res": f"{w}x{h}",
            "caption": ""
        })
        added += 1
        print(f"[added] {rel} -> game='{game_name}' ({w}x{h}, {date_str})")

    watermarked_now = 0
    if not args.no_watermark:
        for entry in ordered_kept:
            if entry.get("watermarked"):
                continue
            src = entry.get("src", "")
            if src.startswith(("http://", "https://")):
                continue
            rel = unquote(src.replace("../assets/img/gallery_img/", "").lstrip("/"))
            target_path = IMG_DIR / rel
            if not target_path.exists():
                continue
            author = entry.get("uploader") or "Rwyn"
            apply_watermark(target_path, author=author, opacity=args.wm_opacity, pad_y_1080=args.wm_y)
            entry["watermarked"] = True
            watermarked_now += 1
            if watermarked_now % 50 == 0:
                print(f"[watermarked] {watermarked_now} images...")

    js = (
        "// Gallery manifest — edit uploader, game, location, date or caption anytime.\n"
        "// Run: python gallery/sync_gallery.py  to auto-add newly dropped screenshots.\n"
        "window.GALLERY_SHOTS = " + json.dumps(ordered_kept, indent=2, ensure_ascii=False) + ";\n"
    )
    DATA_FILE.write_text(js, encoding="utf-8")

    # Auto cache-bust gallery-data.js reference in gallery/index.html so Cloudflare CDN never serves stale data
    data_hash = hashlib.md5(js.encode("utf-8")).hexdigest()[:8]
    index_html = ROOT / "gallery" / "index.html"
    if index_html.exists():
        idx_text = index_html.read_text(encoding="utf-8")
        new_idx = re.sub(
            r'src="gallery-data\.js(?:\?v=[^"]*)?"',
            f'src="gallery-data.js?v={data_hash}"',
            idx_text,
            count=1,
        )
        if new_idx != idx_text:
            index_html.write_text(new_idx, encoding="utf-8")
            print(f"[cache-bust] gallery/index.html -> gallery-data.js?v={data_hash}")

    share_count = generate_share_pages(ordered_kept)
    print(f"Done. Total shots: {len(ordered_kept)} (added {added}, fixed {fixed}, watermarked {watermarked_now}, share pages: {share_count}).")


if __name__ == "__main__":
    main()
