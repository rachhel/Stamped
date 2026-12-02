"""The agent behind Stamped: The Runway Passport.

run_looks()   season + theme  ->  looks from different houses, each with a checked caption
run_wrapped() season + theme  ->  the season summary ("Wrapped"), with ML results and a checked headline
route_vibe()  free text       ->  a suggested season + theme to start from

run_looks is a fixed multi-step pipeline with two decision points (coverage, verification) and a retry:
  1 Validate the request
  2 Check coverage          -> too few matching shows? route to nearby seasons (from K-Means distances) and stop
  3 Retrieve evidence       -> sentences in each matching review that use the theme's words
  4 Select looks            -> one show per house, strongest evidence first, photos preferred, mixed collection types
  5 Write captions (LLM)    -> structured JSON: one caption + one exact supporting quote per look
  6 Verify                  -> JSON valid? records allowed? quote really in that review? caption short? no invented numbers?
  7 Retry or fall back      -> keep captions that passed; one retry for the rest with the errors listed;
                               anything still failing shows the review quote instead
Every step is written to a trace that the website shows under "How this was made".
"""

import json
import random
import re
import time
import unicodedata
from pathlib import Path

import llm
from themes import MIN_SHOWS_PER_THEME, THEME_KEYS, THEMES, theme_regex

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

SEASONS = json.loads((DATA / "seasons.json").read_text())
ML = json.loads((DATA / "season_ml.json").read_text())
SHOWS = json.loads((DATA / "shows.json").read_text())
CITIES = json.loads((DATA / "cities.json").read_text()) if (DATA / "cities.json").exists() else {"hubs": []}
HUB_NAMES = {h["key"]: h["name"] for h in CITIES["hubs"]}
PHOTOS = json.loads((DATA / "photos.json").read_text()) if (DATA / "photos.json").exists() else {}
BY_SEASON = {}
for _s in SHOWS:
    BY_SEASON.setdefault(_s["season_key"], []).append(_s)

N_LOOKS = 4
MAX_CAPTION_WORDS = 30

CAPTION_SYSTEM = """You write short captions for a fashion website that explains how Vogue Runway reviews described a season.
Use ONLY the review sentences you are given. Do not add facts, designers' intentions, numbers or details that are not in them.
For each look return a caption of at most 25 words in plain, editorial English, and an evidence_quote that is copied
EXACTLY (word for word) from that look's sentences and supports the caption.
Reply with JSON only, in this shape:
{"theme_summary": "<one sentence on how this theme showed up across these looks>",
 "looks": [{"record": <number>, "caption": "<caption>", "evidence_quote": "<exact words from the sentences>"}]}"""


class Trace:
    def __init__(self):
        self.steps, self.t0 = [], time.time()

    def add(self, name, detail, decision=None, ok=True):
        self.steps.append({"step": len(self.steps) + 1, "name": name, "detail": detail,
                           "decision": decision, "ok": ok, "ms": int((time.time() - self.t0) * 1000)})


def norm(text):
    """Lower-case, straighten quotes, drop accents and collapse spaces, for the exact-quote check."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


def sentences_with(review, theme, limit=2):
    """The first `limit` sentences of a review that use the theme's words."""
    pat = theme_regex(theme)
    # Some reviews lost the space after a full stop ("dreams.What"), so also split before a capital letter.
    sents = re.split(r"(?<=[.!?])\s+|(?<=[a-z][.!?])(?=[A-Z“\"])", review)
    hits = [s.strip() for s in sents if pat.search(s)]
    return [h if len(h) < 420 else h[:420].rsplit(" ", 1)[0] + "…" for h in hits[:limit]], len(hits)


def nearby_with_theme(season_key, theme, n=3):
    """Closest seasons (K-Means feature space) where the theme has enough shows."""
    out = []
    for cand in ML["seasons"].get(season_key, {}).get("nearest", []) + [
            {"key": k, "distance": None} for k in ML["seasons"] if k != season_key]:
        k = cand["key"]
        if any(o["key"] == k for o in out):
            continue
        if SEASONS[k]["theme_count"][theme] >= MIN_SHOWS_PER_THEME * 3:
            out.append({"key": k, "label": SEASONS[k]["label"], "count": SEASONS[k]["theme_count"][theme]})
        if len(out) == n:
            break
    return out


def season_info(key, city=None):
    """Theme shares for a season, optionally only the shows in one city (for the map popup and theme screen)."""
    s = SEASONS.get(key)
    if not s:
        return None
    pool = [x for x in BY_SEASON.get(key, []) if not city or x["city"] == city]
    n = len(pool)
    themes = []
    for t in THEMES:
        c = sum(t in x["themes"] for x in pool)
        themes.append({"key": t, "label": THEMES[t]["label"], "count": c, "share": round(100 * c / n, 1) if n else 0.0,
                       "enough": c >= MIN_SHOWS_PER_THEME})
    return {"key": key, "label": s["label"], "city": city, "city_name": HUB_NAMES.get(city), "n_shows": n,
            "n_houses": len({x["house"] for x in pool}), "offered": s["offered"],
            "themes": sorted(themes, key=lambda x: x["share"], reverse=True)}


def run_looks(season_key, theme, use_llm=True, city=None):
    tr = Trace()

    # 1 Validate
    if season_key not in SEASONS or theme not in THEMES or (city and city not in HUB_NAMES):
        tr.add("Validate request", f"Unknown season '{season_key}', theme '{theme}' or city '{city}'.", "stop", ok=False)
        return {"status": "error", "message": "That season, theme or city isn't in the archive.", "trace": tr.steps}
    season = SEASONS[season_key]
    where = f" in {HUB_NAMES[city]}" if city else ""
    pool = [s for s in BY_SEASON.get(season_key, []) if not city or s["city"] == city]
    tr.add("Validate request", f"{season['label']}{where} · {THEMES[theme]['label']} ({len(pool)} reviewed shows).")

    # 2 Coverage check -> route
    matches = [s for s in pool if theme in s["themes"]]
    if len(matches) < MIN_SHOWS_PER_THEME:
        alt = nearby_with_theme(season_key, theme)
        everywhere = sum(theme in s["themes"] for s in BY_SEASON.get(season_key, [])) if city else 0
        tr.add("Check coverage", f"Only {len(matches)} reviews{where} mention {THEMES[theme]['label'].lower()} (need {MIN_SHOWS_PER_THEME}).",
               "route: offer every city this season" + (" or nearby seasons" if alt else "") + " instead of guessing", ok=False)
        return {"status": "thin", "season": season["label"], "season_key": season_key, "theme": THEMES[theme]["label"],
                "theme_key": theme, "city": city, "city_name": HUB_NAMES.get(city), "count": len(matches),
                "all_cities_count": everywhere if everywhere >= MIN_SHOWS_PER_THEME else 0,
                "suggestions": alt, "trace": tr.steps,
                "message": f"Only {len(matches)} {season['label']} reviews{where} talk about this theme, which is too few to show different takes."}
    tr.add("Check coverage", f"{len(matches)} of {len(pool)} reviews{where} mention it.", "continue")

    # 3 Retrieve evidence sentences
    cands = []
    for s in matches:
        sents, n_hits = sentences_with(s["review"], theme)
        if sents:
            cands.append({**s, "evidence": sents, "hits": n_hits, "photos": PHOTOS.get(str(s["record"]), [])})
    tr.add("Retrieve evidence", f"Pulled the sentences that use the theme's words from {len(cands)} reviews.")

    # 4 Select looks: one per house, strongest evidence first, photos preferred, mix of collection types
    cands.sort(key=lambda c: (bool(c["photos"]), c["hits"], len(c["review"])), reverse=True)
    chosen, houses, groups = [], set(), {}
    for c in cands:
        if c["house"] in houses or groups.get(c["group"], 0) >= 2:
            continue
        chosen.append(c)
        houses.add(c["house"])
        groups[c["group"]] = groups.get(c["group"], 0) + 1
        if len(chosen) == N_LOOKS:
            break
    with_photos = sum(bool(c["photos"]) for c in chosen)
    tr.add("Select looks", f"Picked {len(chosen)} houses: " + ", ".join(c["house"] for c in chosen) +
           f". {with_photos} have matched runway photos.", "one show per house, at most two per collection type")

    looks = [{"record": c["record"], "house": c["house"], "group": c["group"], "url": c["url"],
              "photos": c["photos"][:2], "evidence": c["evidence"], "caption": None, "quote": c["evidence"][0],
              "source": "quote"} for c in chosen]

    # 5-7 Caption with the LLM, verify, retry once, fall back
    summary = None
    st = llm.status()
    if not use_llm or st["mode"] == "off":
        tr.add("Write captions", "LLM is off, so each look shows a sentence from its review instead of a caption.", "fallback", ok=False)
    else:
        # Keep every caption that passes; the retry only asks again for the ones that failed.
        errors, verified, pending = None, {}, list(chosen)
        for attempt in (1, 2):
            text = build_caption_prompt(season, theme, pending)
            if errors:
                text += "\n\nYour last answer had these problems; fix them:\n- " + "\n- ".join(errors)
            try:
                reply = llm.complete(CAPTION_SYSTEM, text, task="captions")
                data = llm.parse_json(reply)
                new_ok, errors = verify_captions(data, pending)
                verified.update(new_ok)
                s_ = data.get("theme_summary") if isinstance(data.get("theme_summary"), str) else None
                if s_ and re.search(r"\d", s_):
                    errors.append("theme_summary contains a number, which isn't allowed")
                    s_ = None
                summary = summary or s_
            except llm.LLMError as e:
                errors = [f"model call failed: {e}"]
            kept = len(chosen) - len(pending)
            tr.add(f"Write captions (attempt {attempt})",
                   f"Asked {st['model']} for {len(pending)} caption{'s' if len(pending) != 1 else ''} with supporting quotes."
                   + (f" Kept the {kept} that already passed." if kept else ""))
            tr.add(f"Verify (attempt {attempt})",
                   f"{len(verified)} of {len(chosen)} captions passed." + (" Problems: " + "; ".join(errors[:4]) if errors else ""),
                   "accept" if not errors else ("retry the ones that failed, with the problems listed" if attempt == 1 else "fall back for the ones that failed"),
                   ok=not errors)
            pending = [c for c in chosen if c["record"] not in verified]
            if not errors or not pending:
                break
        for lk in looks:
            v = verified.get(lk["record"])
            if v:
                lk.update(caption=v["caption"], quote=v["quote"], source="llm")

    return {"status": "ok", "season": season["label"], "season_key": season_key, "theme": THEMES[theme]["label"],
            "theme_key": theme, "city": city, "city_name": HUB_NAMES.get(city), "count": len(matches),
            "share": round(100 * len(matches) / len(pool), 1),
            "summary": summary, "looks": looks, "llm": st, "trace": tr.steps}


def build_caption_prompt(season, theme, chosen):
    lines = [f"Season: {season['label']}. Theme: {THEMES[theme]['label']} (words like: {', '.join(THEMES[theme]['words'][:5])}).",
             "Here are the review sentences for each look:"]
    for c in chosen:
        lines.append(f"\nrecord {c['record']} — {c['house']} ({c['group']}):")
        for s in c["evidence"]:
            lines.append(f'  - "{s}"')
    return "\n".join(lines)


def verify_captions(data, chosen):
    """Check every caption against its source. Returns (verified dict, list of problems)."""
    allowed = {c["record"]: c for c in chosen}
    verified, problems = {}, []
    items = data.get("looks") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return {}, ["'looks' is missing or not a list"]
    for it in items:
        try:
            rec = int(it.get("record"))
        except (TypeError, ValueError, AttributeError):
            problems.append("a look has no valid record number")
            continue
        if rec not in allowed:
            problems.append(f"record {rec} was not one of the looks given")
            continue
        cap, quote = str(it.get("caption", "")).strip(), str(it.get("evidence_quote", "")).strip()
        src = allowed[rec]
        if not cap or not quote:
            problems.append(f"record {rec}: caption or evidence_quote is empty")
        elif norm(quote) not in norm(src["review"]):
            problems.append(f"record {rec}: the evidence_quote is not in that review word for word")
        elif len(cap.split()) > MAX_CAPTION_WORDS:
            problems.append(f"record {rec}: caption is longer than {MAX_CAPTION_WORDS} words")
        elif re.search(r"\d", cap) and not re.search(r"\d", " ".join(src["evidence"])):
            problems.append(f"record {rec}: caption has a number that isn't in the sentences")
        else:
            verified[rec] = {"caption": cap, "quote": quote}
    missing = [r for r in allowed if r not in verified and not any(f"record {r}" in p for p in problems)]
    problems += [f"record {r}: no caption returned" for r in missing]
    return verified, problems


# ---------------------------------------------------------------------------------------------
def run_wrapped(season_key, theme=None, use_llm=True):
    tr = Trace()
    if season_key not in SEASONS:
        return {"status": "error", "message": "Unknown season.", "trace": tr.steps}
    s = SEASONS[season_key]
    shares = s["theme_share"]
    ranked = sorted(THEME_KEYS, key=lambda t: shares[t], reverse=True)
    tr.add("Season stats", f"{s['n_shows']} shows from {s['n_houses']} houses; top theme {THEMES[ranked[0]]['label']} ({shares[ranked[0]]}%).")

    # Change vs the same season a year earlier
    prev_key = f"{s['season']}-{s['year'] - 1}"
    prev = SEASONS.get(prev_key)
    changes = None
    if prev and prev["n_shows"] >= 30:
        delta = {t: round(shares[t] - prev["theme_share"][t], 1) for t in THEME_KEYS}
        up = max(delta, key=delta.get)
        down = min(delta, key=delta.get)
        changes = {"vs": prev["label"],
                   "rising": {"theme": THEMES[up]["label"], "points": delta[up]} if delta[up] > 0 else None,
                   "falling": {"theme": THEMES[down]["label"], "points": delta[down]} if delta[down] < 0 else None}
        tr.add("Compare with last year", f"vs {prev['label']}: {THEMES[up]['label']} {delta[up]:+} pts, {THEMES[down]['label']} {delta[down]:+} pts.")
    else:
        tr.add("Compare with last year", f"No comparison: {prev_key} has too few reviews.", ok=False)

    # ML results (K-Means): season type, closest seasons, map position
    m = ML["seasons"].get(season_key)
    ml_out = None
    if m:
        c = ML["clusters"][str(m["cluster"])]
        twin = m["nearest"][0]
        ml_out = {"cluster": c["name"], "cluster_size": c["size"], "twin": {"key": twin["key"], "label": SEASONS[twin["key"]]["label"],
                  "distance": twin["distance"]}, "nearest": [{"key": n["key"], "label": SEASONS[n["key"]]["label"]} for n in m["nearest"][:3]],
                  "map": [{"key": k, "label": SEASONS[k]["label"], "xy": v["map_xy"], "cluster": v["cluster"]} for k, v in ML["seasons"].items()],
                  "clusters": {k: v["name"] for k, v in ML["clusters"].items()}}
        tr.add("K-Means lookup", f"Season type: {c['name']}. Closest season: {SEASONS[twin['key']]['label']} (distance {twin['distance']}).")

    your = None
    if theme in THEMES:
        your = {"theme": THEMES[theme]["label"], "share": shares[theme], "count": s["theme_count"][theme], "rank": ranked.index(theme) + 1}

    facts = {"season": s["label"], "shows": s["n_shows"], "houses": s["n_houses"], "top_theme": THEMES[ranked[0]]["label"],
             "top_share": shares[ranked[0]], "season_type": ml_out["cluster"] if ml_out else None,
             "closest_season": ml_out["twin"]["label"] if ml_out else None}
    if changes and changes["rising"]:
        facts["rising_theme"] = changes["rising"]["theme"]
    headline, source = template_headline(facts), "template"
    st = llm.status()
    if use_llm and st["mode"] != "off":
        try:
            reply = llm.complete("You write one-sentence headlines for a fashion season recap. Use ONLY the facts given. "
                                 "Any number you use must appear in the facts. Max 18 words. Reply as JSON: {\"headline\": \"...\"}",
                                 json.dumps(facts), max_tokens=120, task="headline")
            h = llm.parse_json(reply).get("headline", "")
            allowed_nums = {re.sub(r"\D", "", str(v)) for v in facts.values() if v is not None} | {re.sub(r"\D", "", str(int(float(facts["top_share"]))))}
            bad = [n for n in re.findall(r"\d[\d,.]*", h) if re.sub(r"\D", "", n) not in allowed_nums]
            if h and len(h.split()) <= 22 and not bad:
                headline, source = h, "llm"
                tr.add("Write headline", f"{st['model']} wrote the headline; every number checked against the stats.", "accept")
            else:
                tr.add("Write headline", f"Headline rejected ({'numbers not in the stats: ' + ', '.join(bad) if bad else 'too long or empty'}); used the template.", "fallback", ok=False)
        except llm.LLMError as e:
            tr.add("Write headline", f"Model call failed ({e}); used the template.", "fallback", ok=False)
    else:
        tr.add("Write headline", "LLM is off; used the template headline.", "fallback", ok=False)

    return {"status": "ok", "season": s["label"], "season_key": season_key, "headline": headline, "headline_source": source,
            "shows": s["n_shows"], "houses": s["n_houses"], "groups": s["groups"],
            "top": [{"theme": THEMES[t]["label"], "key": t, "share": shares[t]} for t in ranked],
            "changes": changes, "ml": ml_out, "your_theme": your, "llm": st, "trace": tr.steps}


def template_headline(f):
    return f"{f['season']}: {f['shows']} shows, and {f['top_theme'].lower()} was the word everyone used."


# ---------------------------------------------------------------------------------------------
_CITY_OPTIONS = {}


def vibe_options(city=None):
    """Every (season, theme) the looks screen can really show: {season_key: {theme: share %}}.
    With a city, only that city's shows count, and a theme needs MIN_SHOWS_PER_THEME reviews there."""
    if city in _CITY_OPTIONS:
        return _CITY_OPTIONS[city]
    opts = {}
    for k, s in SEASONS.items():
        if not s["offered"]:
            continue
        pool = [x for x in BY_SEASON.get(k, []) if not city or x["city"] == city]
        good = {}
        for t in THEMES:
            c = sum(t in x["themes"] for x in pool)
            if c >= MIN_SHOWS_PER_THEME:
                good[t] = 100 * c / len(pool)
        if good:
            opts[k] = good
    _CITY_OPTIONS[city] = opts
    return opts


def route_vibe(text, city=None, use_llm=True):
    """Map a free-text description of a look to a season + theme (in one city, if given) that the archive can show.
    The model's pick is checked against the real options; anything else falls back to keyword matching."""
    tr = Trace()
    text = (text or "").strip()[:300]
    if not text:
        return {"status": "error", "message": "Describe a look first, like “sharp tailoring” or “90s minimal”.", "trace": tr.steps}
    if city and city not in HUB_NAMES:
        return {"status": "error", "message": "That city isn't in the archive.", "trace": tr.steps}
    note = None
    opts = vibe_options(city) if city else {}
    if city and not opts:
        note = f"{HUB_NAMES[city]} doesn't have enough reviews to match a look, so this searched every city."
        tr.add("Check city", f"No season in {HUB_NAMES[city]} has {MIN_SHOWS_PER_THEME}+ reviews on any theme.", "route: search every city", ok=False)
        city = None
    if not city:
        opts = vibe_options(None)
    where = f" in {HUB_NAMES[city]}" if city else ""
    st = llm.status()
    suggestion = None
    if use_llm and st["mode"] != "off":
        # Shuffled (in an order fixed by the text, so the same words give the same answer): models tend to pick
        # from the top of a long list, and the archive lists the oldest seasons first.
        items = list(opts.items())
        random.Random(text.lower()).shuffle(items)
        menu = "; ".join(f"{k}: {', '.join(ts)}" for k, ts in items)
        themes = "; ".join(f"{k} = {v['label']} (words like {', '.join(w.rstrip('-') for w in v['words'][:6])})" for k, v in THEMES.items())
        try:
            reply = llm.complete(
                "You help people find a fashion season that matches a look they describe. Choose ONE season_key and ONE theme "
                "key that is listed for that season. If the text names a year or decade, stay inside it. Reply as JSON: "
                '{"season_key": "...", "theme": "...", "reason": "<max 20 words, no numbers>"}',
                f"Look: {text}\nCity: {HUB_NAMES.get(city, 'any')}\nSeasons and the themes each can show: {menu}\nTheme labels: {themes}",
                max_tokens=150, task="vibe")
            d = llm.parse_json(reply)
            k, t = d.get("season_key"), _theme_key(d.get("theme"))
            reason = str(d.get("reason", ""))[:160]
            if k in opts and t in opts[k]:
                suggestion = {"season_key": k, "theme": t, "reason": reason, "source": "llm"}
                tr.add("Route look", f"{st['model']} suggested {k} · {t}{where}; the archive has enough reviews for it.", "accept")
            elif t and any(t in ts for ts in opts.values()):
                # Right theme, but that season doesn't have enough of it here: keep the theme, take the nearest season that does.
                near = _nearest_season(k, [x for x, ts in opts.items() if t in ts])
                suggestion = {"season_key": near, "theme": t, "reason": reason, "source": "llm"}
                tr.add("Route look", f"{st['model']} suggested {k} · {t}, which doesn't have enough reviews{where}; "
                       f"kept the theme and moved to the nearest season that does ({near}).", "adjust", ok=False)
            else:
                tr.add("Route look", f"Model suggested something the archive can't show{where} ({k}, {d.get('theme')}); used keyword matching.", "fallback", ok=False)
        except llm.LLMError as e:
            tr.add("Route look", f"Model call failed ({e}); used keyword matching.", "fallback", ok=False)
    if not suggestion:
        suggestion = keyword_vibe(text, opts, where)
        tr.add("Keyword match", f"Matched to {suggestion['season_key']} · {suggestion['theme']}{where}.")
    s = SEASONS[suggestion["season_key"]]
    return {"status": "ok", **suggestion, "season_label": s["label"], "theme_label": THEMES[suggestion["theme"]]["label"],
            "city": city, "city_name": HUB_NAMES.get(city), "note": note, "llm": st, "trace": tr.steps}


def _theme_key(t):
    """Accept a theme key or its label ("tailoring" or "Sharp Tailoring")."""
    t = str(t or "").strip().lower()
    return t if t in THEMES else next((k for k, v in THEMES.items() if v["label"].lower() == t), None)


def _nearest_season(key, pool):
    """The season in pool closest in time to key (same season type first); the first in pool if key is unknown."""
    if key not in SEASONS:
        return pool[0]
    y, kind = SEASONS[key]["year"], SEASONS[key]["season"]
    return min(pool, key=lambda k: (abs(SEASONS[k]["year"] - y), SEASONS[k]["season"] != kind))


# Everyday words people use to describe a look, for the keyword fallback only. The theme word lists in themes.py
# (which the review analysis uses) are left as they were in the midterm.
VIBE_WORDS = {
    "romance": ["gown", "soft", "floral", "flower", "lace", "pastel", "ruffle", "feminine", "pretty", "sweet"],
    "craft": ["embroider", "bead", "folk", "couture", "knit by hand", "texture", "patchwork", "detail"],
    "tailoring": ["suit", "sharp", "power", "structured", "tuxedo", "coat", "office", "menswear"],
    "real-life dressing": ["cozy", "casual", "comfort", "denim", "jeans", "street", "knit", "sweater", "basics", "minimal"],
    "heritage": ["classic", "iconic", "logo", "vintage", "monogram", "signature", "timeless"],
    "experimentation": ["bold", "sculptural", "weird", "futur", "edgy", "punk", "grunge", "volume", "unexpected"],
}


def keyword_vibe(text, opts, where=""):
    """Fallback: theme = most theme words in the text; season = a year/decade in the text, else the season where
    that theme is strongest. Only picks from opts, so the looks screen always has enough to show."""
    low = text.lower()
    scores = {t: sum(w.rstrip("-") in low for w in v["words"] + VIBE_WORDS.get(t, [])) for t, v in THEMES.items()}
    ranked = sorted(THEMES, key=lambda t: (scores[t], sum(t in ts for ts in opts.values())), reverse=True)
    theme = next(t for t in ranked if any(t in ts for ts in opts.values()))
    pool = [k for k, ts in opts.items() if theme in ts]
    year = re.search(r"\b(19|20)\d{2}\b", text)
    decade = re.search(r"\b(?:'|20)?(\d)0s\b", low)
    if year:
        pool = [k for k in pool if SEASONS[k]["year"] == int(year.group(0))] or pool
    elif decade:
        start = 2000 + int(decade.group(1)) * 10 if int(decade.group(1)) < 3 else 1900 + int(decade.group(1)) * 10
        pool = [k for k in pool if start <= SEASONS[k]["year"] < start + 10] or pool
    best = max(pool, key=lambda k: opts[k][theme])
    return {"season_key": best, "theme": theme, "source": "keywords",
            "reason": f"the season{where} in that range where reviews mention {THEMES[theme]['label'].lower()} most"}
