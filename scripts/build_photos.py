"""Step 3 (optional): match runway photos from traopia/vogue-runway to my reviewed shows.

Run on your own computer (VS Code terminal) or in Colab:
    pip install datasets pandas
    python scripts/build_photos.py

Writes data/photos.json:  {"<record>": [{"url", "tags", "aesthetic"}, ...]}  (best photos first)
and    data/show_cities.json: {"<record>": "<hub key>"}  each show's real city, for the map.
       Then run build_data.py again so the map uses the real cities.
and prints the match rate, which decides how many seasons can show real photos.
Photos are NOT downloaded: the app shows them from Vogue's own servers with a credit and a link back.
"""

import json
import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cities import to_hub  # noqa: E402

PHOTOS_PER_SHOW = 6
MIN_WIDTH = 600          # skip the tiny early thumbnails (some are 240 px wide)
GENERIC_TAGS = {"Clothing", "Apparel", "Person", "Human", "Female", "Male", "Woman", "Man", "Fashion", "Runway",
                "Face", "Hair", "Skin", "Teen", "Girl", "Boy", "Kid", "Child", "Blonde", "Crowd", "Audience"}
# Two-word tags that are clothing, not people's names
KEEP_PHRASES = {"Evening Dress", "Long Sleeve", "High Heel", "Trench Coat", "Military Uniform", "Wedding Gown", "Cocktail Dress"}


# Same house, different spelling in the two datasets. Add to this after reading the "unmatched" list.
ALIASES = {"diormen": "christiandior", "diorhomme": "christiandior", "dior": "christiandior"}


def norm_name(name):
    """'Dolce & Gabbana' and 'Dolce Gabbana' -> 'dolcegabbana';  'Chloé' -> 'chloe'."""
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\band\b|&", " ", s)
    s = re.sub(r"[^a-z0-9]", "", s)
    return ALIASES.get(s, s)


def clean_tags(tags):
    """Keep clothing words. Drop generic tags and auto-detected people's names (often wrong)."""
    out = []
    for t in tags if tags is not None else []:
        if t in GENERIC_TAGS:
            continue
        if re.fullmatch(r"[A-ZÀ-Ý][\w'’.-]+(?: [A-ZÀ-Ý][\w'’.-]+)+", t) and t not in KEEP_PHRASES:
            continue  # looks like "Firstname Lastname"
        out.append(t)
    return out


def show_key(house, season, year, category):
    cat = "" if season in ("resort", "pre-fall") else str(category or "").lower()
    return (norm_name(house), season, int(year), cat)


def main():
    from datasets import load_dataset  # only needed for this script

    shows = pd.read_csv(ROOT / "data" / "fashiondb_vogue_reviews_clean.csv", usecols=["record", "fashion_house", "season", "year", "category"])
    shows["key"] = [show_key(h, s, y, c if isinstance(c, str) else "") for h, s, y, c in
                    zip(shows.fashion_house, shows.season, shows.year, shows.category)]
    want = dict(zip(shows["key"], shows["record"]))

    # Only the columns we need, so 1.7M rows fit easily in memory.
    ds = load_dataset("traopia/vogue-runway", split="train")
    ds = ds.select_columns(["designer", "season", "year", "category", "section", "width", "aesthetic", "tags", "url", "city"])
    ph = ds.to_pandas()
    ph = ph[(ph["section"] == "Collection") & (ph["width"] >= MIN_WIDTH)].copy()
    ph["season_l"] = ph["season"].str.lower()
    ph["key"] = [show_key(d, s, y, c if isinstance(c, str) else "") for d, s, y, c in
                 zip(ph.designer, ph.season_l, ph.year, ph.category)]
    ph["record"] = ph["key"].map(want)
    matched = ph.dropna(subset=["record"]).sort_values("aesthetic", ascending=False)

    out = {}
    for rec, g in matched.groupby("record"):
        out[str(int(rec))] = [{"url": r.url, "tags": clean_tags(list(r.tags)), "aesthetic": round(float(r.aesthetic), 2)}
                              for r in g.head(PHOTOS_PER_SHOW).itertuples()]
    # Keep photos that fill_missing_photos.py added from Vogue pages for shows this dataset doesn't cover.
    old_path = ROOT / "data" / "photos.json"
    if old_path.exists():
        kept = 0
        for rec, v in json.loads(old_path.read_text()).items():
            if rec not in out and v and v[0].get("source") == "vogue page":
                out[rec] = v
                kept += 1
        if kept:
            print(f"Kept {kept:,} photos added earlier by fill_missing_photos.py.")
    old_path.write_text(json.dumps(out))

    # Real show city (most common city among the show's photos), only for the map's hub cities.
    cities = {}
    for rec, g in ph.dropna(subset=["record"]).groupby("record"):
        hub = to_hub(g["city"].mode().iloc[0]) if g["city"].notna().any() else None
        if hub:
            cities[str(int(rec))] = hub
    (ROOT / "data" / "show_cities.json").write_text(json.dumps(cities))
    print(f"Real show cities saved for {len(cities):,} shows -> data/show_cities.json. Now run: python3 scripts/build_data.py")

    n_shows = len(shows)
    print(f"Runway photos kept: {len(ph):,}. Shows with at least one photo: {len(out):,} of {n_shows:,} ({len(out)/n_shows:.0%}).")
    unmatched = shows[~shows["record"].astype(str).isin(out)]
    print("Houses most often unmatched (check spelling differences):")
    print(unmatched["fashion_house"].value_counts().head(15).to_string())


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        assert norm_name("Dolce & Gabbana") == norm_name("Dolce Gabbana") == "dolcegabbana"
        assert norm_name("Chloé") == norm_name("Chloe")
        assert norm_name("Dior Men") == norm_name("Christian Dior")
        assert clean_tags(["Devon Windsor", "Evening Dress", "Clothing", "Gown", "Long Sleeve"]) == ["Evening Dress", "Gown", "Long Sleeve"]
        assert show_key("Louis Vuitton", "resort", 2016, "") == show_key("Louis Vuitton", "resort", 2016, "nan")[:3] + ("",)
        print("self-test passed")
    else:
        main()
