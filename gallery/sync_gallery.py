#!/usr/bin/env python3
"""
Gallery manifest sync & auto-renamer for rwyn.app/gallery/

Usage examples:
  1) Sync newly added images (keeps all existing metadata untouched):
       python gallery/sync_gallery.py

  2) Auto-rename newly dropped screenshots for a specific game & add to manifest:
       python gallery/sync_gallery.py --game "Death Stranding" --rename
       python gallery/sync_gallery.py --game "Zenless Zone Zero" --uploader "Rwyn" --location "Sixth Street" --rename
"""

import argparse
import datetime
import json
import os
import re
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
IMG_DIR = ROOT / "assets" / "img" / "gallery_img"
DATA_FILE = ROOT / "gallery" / "gallery-data.js"
VALID_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def slugify_game(game: str) -> str:
    """'Arknights: Endfield' -> 'ArknightsEndfield'"""
    return "".join(re.findall(r"[A-Za-z0-9]+", game)) or "Shot"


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


def main():
    parser = argparse.ArgumentParser(description="Sync assets/img/gallery_img/ into gallery/gallery-data.js")
    parser.add_argument("--game", default="Arknights: Endfield", help="Game name for newly added screenshots")
    parser.add_argument("--uploader", default="Rwyn", help="Uploader name for newly added screenshots")
    parser.add_argument("--location", default="", help="Optional in-game location for newly added screenshots")
    parser.add_argument("--rename", action="store_true", help="Rename newly added files to GameName-XX.ext")
    args = parser.parse_args()

    IMG_DIR.mkdir(parents=True, exist_ok=True)
    existing = load_existing()

    # Map existing entries by filename (basename of src)
    by_name = {}
    ordered_kept = []
    disk_files = {p.name: p for p in sorted(IMG_DIR.iterdir()) if p.is_file() and p.suffix.lower() in VALID_EXTS}

    for entry in existing:
        fname = os.path.basename(entry.get("src", ""))
        if fname in disk_files:
            by_name[fname] = entry
            ordered_kept.append(entry)
        else:
            print(f"[removed missing] {fname}")

    new_files = [p for name, p in sorted(disk_files.items()) if name not in by_name]
    all_names = set(disk_files.keys())
    prefix = slugify_game(args.game)
    next_n = next_number_for_prefix(prefix, all_names)

    added = 0
    for p in new_files:
        orig_name = p.name
        date_str = extract_date(orig_name, p)
        target = p

        if args.rename:
            new_name = f"{prefix}-{next_n:02d}{p.suffix.lower()}"
            while new_name in all_names:
                next_n += 1
                new_name = f"{prefix}-{next_n:02d}{p.suffix.lower()}"
            target = IMG_DIR / new_name
            p.rename(target)
            all_names.discard(orig_name)
            all_names.add(new_name)
            next_n += 1
            print(f"[renamed] {orig_name} -> {new_name}")

        with Image.open(target) as im:
            w, h = im.size

        ordered_kept.append({
            "id": target.stem,
            "src": f"../assets/img/gallery_img/{target.name}",
            "uploader": args.uploader,
            "game": args.game,
            "location": args.location,
            "date": date_str,
            "res": f"{w}x{h}",
            "caption": ""
        })
        added += 1
        print(f"[added] {target.name} ({args.game}, {w}x{h}, {date_str})")

    js = (
        "// Gallery manifest — edit uploader, game, location, date or caption anytime.\n"
        "// Run: python gallery/sync_gallery.py  to auto-add newly dropped screenshots.\n"
        "window.GALLERY_SHOTS = " + json.dumps(ordered_kept, indent=2, ensure_ascii=False) + ";\n"
    )
    DATA_FILE.write_text(js, encoding="utf-8")
    print(f"Done. Total shots: {len(ordered_kept)} (added {added}).")


if __name__ == "__main__":
    main()
