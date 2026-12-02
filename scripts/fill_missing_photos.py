"""Step 3b (optional): fill in photos for shows that build_photos.py couldn't match.

traopia/vogue-runway has no photos for some seasons (almost none for 2004-2008, none for 2024-2025).
Every show in data/shows.json already links to its Vogue Runway page, and that page names a lead
runway photo (its og:image, the picture used for link previews). This script reads that link for each
show that has no photo and adds it to data/photos.json.

The page's link is a 16:9 crop that cuts the outfit off at the waist, so the script asks Vogue's image
server for the full head-to-toe image at 800 px wide instead (2:3, the same shape as the site's photo
boxes). Some older photos only exist at their original small size; Vogue serves those as they are.

Like build_photos.py, nothing is downloaded or re-hosted: photos.json only stores links to Vogue's servers.
It opens one page per show, one at a time, with a pause between pages.

Run:
    python scripts/fill_missing_photos.py --season spring-2006     # try one season first
    python scripts/fill_missing_photos.py                          # every show still missing a photo (~1 hour)
    python scripts/fill_missing_photos.py --limit 20               # just the first 20

It saves as it goes and skips shows it already filled or already tried, so it is safe to stop (Ctrl+C)
and run again. The first run backs up the original file to data/photos.before_fill.json.
Shows whose page had no usable photo are listed in data/photos_unfilled.json; --retry tries them again.
"""

import argparse
import json
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PHOTOS = DATA / "photos.json"
BACKUP = DATA / "photos.before_fill.json"
UNFILLED = DATA / "photos_unfilled.json"

PAUSE_SECONDS = 1.0
SAVE_EVERY = 25
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "text/html"}

OG_IMAGE = re.compile(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']'
                      r'|<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', re.I)
# https://assets.vogue.com/photos/<id>/<crop>/pass/<file>  ->  the full image, 800 px wide
VOGUE_PHOTO = re.compile(r"^(https://assets\.vogue\.com/photos/[0-9a-f]+)/.+?/pass/([^/?#]+)$")


def full_look(url):
    """Swap the 16:9 crop for the uncropped image at 800 px wide. Returns None for links that aren't Vogue photos."""
    m = VOGUE_PHOTO.match(url.split("?")[0])
    return f"{m.group(1)}/master/w_800,c_limit/pass/{m.group(2)}" if m else None


def lead_photo(page_url):
    """Return (photo url, None) or (None, reason it failed)."""
    try:
        req = urllib.request.Request(page_url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=20) as resp:
            html = resp.read(400_000).decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return None, f"page returned HTTP {e.code}"
    except Exception as e:  # timeouts, DNS, connection resets
        return None, f"page failed to load ({type(e).__name__})"
    m = OG_IMAGE.search(html)
    if not m:
        return None, "page has no lead photo"
    photo = full_look(m.group(1) or m.group(2))
    return (photo, None) if photo else (None, "lead photo isn't a Vogue runway photo")


def save(photos, unfilled):
    PHOTOS.write_text(json.dumps(photos))
    UNFILLED.write_text(json.dumps(unfilled, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--season", help="only this season, e.g. spring-2006")
    ap.add_argument("--limit", type=int, help="stop after this many shows")
    ap.add_argument("--retry", action="store_true", help="try again for shows listed in photos_unfilled.json")
    args = ap.parse_args()

    shows = json.loads((DATA / "shows.json").read_text())
    shows = shows if isinstance(shows, list) else list(shows.values())
    photos = json.loads(PHOTOS.read_text()) if PHOTOS.exists() else {}
    unfilled = json.loads(UNFILLED.read_text()) if UNFILLED.exists() else {}
    if PHOTOS.exists() and not BACKUP.exists():
        shutil.copyfile(PHOTOS, BACKUP)
        print(f"Backed up the original photos to {BACKUP.relative_to(ROOT)}")

    todo = [s for s in shows
            if str(s["record"]) not in photos
            and s.get("url")
            and (args.season is None or s["season_key"] == args.season)
            and (args.retry or str(s["record"]) not in unfilled)]
    if args.limit:
        todo = todo[:args.limit]
    if not todo:
        print("Nothing to do: every matching show already has a photo or was already tried (use --retry).")
        return
    print(f"{len(todo)} shows to look up, about {len(todo) * (PAUSE_SECONDS + 0.5) / 60:.0f} min. Ctrl+C stops safely.")

    found = 0
    try:
        for i, s in enumerate(todo, 1):
            rec = str(s["record"])
            photo, why = lead_photo(s["url"])
            if photo:
                photos[rec] = [{"url": photo, "tags": [], "aesthetic": None, "source": "vogue page"}]
                unfilled.pop(rec, None)
                found += 1
            else:
                unfilled[rec] = {"house": s["house"], "season": s["season_key"], "url": s["url"], "why": why}
            print(f"[{i}/{len(todo)}] {s['season_key']:<16} {s['house'][:32]:<32} {'ok' if photo else why}")
            if i % SAVE_EVERY == 0:
                save(photos, unfilled)
            time.sleep(PAUSE_SECONDS)
    except KeyboardInterrupt:
        print("\nStopped. Saving what was found so far.")
    save(photos, unfilled)

    total = len(shows)
    have = sum(str(s["record"]) in photos for s in shows)
    print(f"\nFound {found} new photos. {have} of {total} shows now have a photo ({100 * have / total:.0f}%).")
    print("Restart the server to see them.")


if __name__ == "__main__":
    sys.exit(main())
