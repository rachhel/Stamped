"""Step 1: turn my cleaned midterm CSV into the small JSON files the app reads.

Run:  python scripts/build_data.py data/fashiondb_vogue_reviews_clean.csv

Writes:
  data/shows.json    one entry per reviewed show (includes review text, so keep it out of a public repo)
  data/seasons.json  one entry per season: show counts and the share of reviews mentioning each theme
  data/cities.json   map data: fashion-week cities and how many reviewed shows each had per year and season

Run build_photos.py first if you can: it saves each show's real city (data/show_cities.json), which this uses.
"""

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from themes import MIN_SHOWS_PER_SEASON, THEME_KEYS  # noqa: E402
from cities import HUBS, house_home_cities  # noqa: E402

SEASON_ORDER = {"spring": 0, "resort": 1, "fall": 2, "pre-fall": 3}


def main(csv_path):
    df = pd.read_csv(csv_path)
    df["review_text"] = df["review_text"].fillna("").astype(str)
    df["season_key"] = df["season"] + "-" + df["year"].astype(str)          # e.g. fall-2016
    df["season_label"] = df["season"].str.title() + " " + df["year"].astype(str)  # e.g. Fall 2016

    out = ROOT / "data"
    out.mkdir(exist_ok=True)

    # Theme flags come in as True/False columns such as "theme_romance" and "theme_real-life dressing".
    for t in THEME_KEYS:
        df["theme_" + t] = df["theme_" + t].astype(str).str.lower().isin(["true", "1"])
    df["theme_list"] = df[["theme_" + t for t in THEME_KEYS]].apply(
        lambda row: [t for t in THEME_KEYS if row["theme_" + t]], axis=1)

    # City for each show: the real show city if build_photos.py saved it, else the house's home fashion week.
    real = {}
    if (out / "show_cities.json").exists():
        real = {int(k): v for k, v in json.loads((out / "show_cities.json").read_text()).items()}
    home = house_home_cities(zip(df["fashion_house"], df["review_text"]))
    df["city"] = [real.get(int(r), home.get(h)) for r, h in zip(df["record"], df["fashion_house"])]
    df["city_source"] = ["show" if int(r) in real else "house" for r in df["record"]]

    # Per-show records the agent searches through.
    shows = []
    for r in df.itertuples(index=False):
        shows.append({
            "record": int(r.record),
            "house": r.fashion_house,
            "season_key": r.season_key,
            "group": r.collection_group,
            "category": r.category if isinstance(r.category, str) else "",
            "url": r.show_url,
            "reviewer": r.reviewer if isinstance(r.reviewer, str) else "",
            "review": r.review_text,
            "themes": r.theme_list,
            "city": r.city if isinstance(r.city, str) else None,
        })

    # Per-season summary: counts and theme shares (% of the season's reviews that mention each theme).
    seasons = {}
    for key, g in df.groupby("season_key"):
        n = len(g)
        seasons[key] = {
            "key": key,
            "label": g["season_label"].iloc[0],
            "season": g["season"].iloc[0],
            "year": int(g["year"].iloc[0]),
            "n_shows": n,
            "n_houses": int(g["fashion_house"].nunique()),
            "groups": g["collection_group"].value_counts().to_dict(),
            "theme_count": {t: int(g["theme_" + t].sum()) for t in THEME_KEYS},
            "theme_share": {t: round(float(g["theme_" + t].mean() * 100), 1) for t in THEME_KEYS},
            "offered": n >= MIN_SHOWS_PER_SEASON,
        }
    seasons = dict(sorted(seasons.items(), key=lambda kv: (kv[1]["year"], SEASON_ORDER[kv[1]["season"]])))

    # Map data: shows per city per year (all season types) and per season.
    m = df.dropna(subset=["city"])
    cities = {
        "hubs": [{"key": k, **v, "n_shows": int((m["city"] == k).sum())} for k, v in HUBS.items() if (m["city"] == k).any()],
        "years": sorted(int(y) for y in m["year"].unique()),
        "by_year": {int(y): g["city"].value_counts().to_dict() for y, g in m.groupby("year")},
        "by_season": {k: g["city"].value_counts().to_dict() for k, g in m.groupby("season_key")},
        "source": {"show": int((m["city_source"] == "show").sum()), "house": int((m["city_source"] == "house").sum()),
                   "none": int(df["city"].isna().sum())},
    }
    (out / "cities.json").write_text(json.dumps(cities, ensure_ascii=False, indent=1))

    (out / "shows.json").write_text(json.dumps(shows, ensure_ascii=False))
    (out / "seasons.json").write_text(json.dumps(seasons, ensure_ascii=False, indent=1))
    offered = sum(s["offered"] for s in seasons.values())
    print(f"Cities: {cities['source']['show']} shows with their real city, {cities['source']['house']} estimated from the house, "
          f"{cities['source']['none']} without a city.")
    print(f"{len(shows)} shows, {len(seasons)} seasons ({offered} with {MIN_SHOWS_PER_SEASON}+ shows) -> data/")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ROOT / "data" / "fashiondb_vogue_reviews_clean.csv")
