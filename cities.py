"""Fashion-week cities for the map.

My review CSV has no city column, so each show gets a city in this order:
  1. the show's real city from traopia/vogue-runway, if build_photos.py has saved data/show_cities.json
  2. otherwise the house's home fashion week, estimated from its reviews: the hub city its reviews
     name most often across all its seasons (Chanel -> Paris, Prada -> Milan). Covers ~99.7% of shows.
OVERRIDES fixes houses where that vote is wrong (checked by hand).
"""

import re
from collections import Counter

HUBS = {
    "paris": {"name": "Paris", "lat": 48.86, "lon": 2.35},
    "milan": {"name": "Milan", "lat": 45.46, "lon": 9.19},
    "london": {"name": "London", "lat": 51.51, "lon": -0.13},
    "new-york": {"name": "New York", "lat": 40.71, "lon": -74.01},
    "tokyo": {"name": "Tokyo", "lat": 35.68, "lon": 139.69},
    "copenhagen": {"name": "Copenhagen", "lat": 55.68, "lon": 12.57},
    "seoul": {"name": "Seoul", "lat": 37.57, "lon": 126.98},
    "florence": {"name": "Florence", "lat": 43.77, "lon": 11.26},
    "berlin": {"name": "Berlin", "lat": 52.52, "lon": 13.40},
    "shanghai": {"name": "Shanghai", "lat": 31.23, "lon": 121.47},
    "los-angeles": {"name": "Los Angeles", "lat": 34.05, "lon": -118.24},
    "stockholm": {"name": "Stockholm", "lat": 59.33, "lon": 18.07},
    "madrid": {"name": "Madrid", "lat": 40.42, "lon": -3.70},
    "sydney": {"name": "Sydney", "lat": -33.87, "lon": 151.21},
}
NAME_TO_KEY = {v["name"].lower(): k for k, v in HUBS.items()}
_PATTERNS = {k: re.compile(r"\b" + re.escape(v["name"]) + r"\b") for k, v in HUBS.items()}

# House -> hub key, where the review vote picks the wrong city.
OVERRIDES = {"Miu Miu": "paris", "Thom Browne": "new-york", "Loewe": "paris", "Alexander Mcqueen": "paris",
             "Alejandra Alonso Rojas": "new-york", "Julien David": "paris", "M Missoni": "milan", "Bally": "milan",
             "Jill Stuart": "new-york", "Barbara Tfank": "new-york"}


def city_mentions(text):
    return Counter({k: len(p.findall(text)) for k, p in _PATTERNS.items() if p.search(text)})


def house_home_cities(shows):
    """shows: iterable of (house, review_text). Returns {house: hub_key}."""
    votes = {}
    for house, text in shows:
        votes.setdefault(house, Counter()).update(city_mentions(text or ""))
    out = {h: c.most_common(1)[0][0] for h, c in votes.items() if c}
    out.update(OVERRIDES)
    return out


def to_hub(city_name):
    """'New York' / 'new york' / 'Paris' -> hub key, or None."""
    return NAME_TO_KEY.get(str(city_name or "").strip().lower())
