"""Build the GitHub Pages version of Stamped: The Runway Passport into docs/.

GitHub Pages can't run Python, so this runs the same agent ahead of time for every
city + season + theme the map offers and saves each answer as a small JSON file.
The website notices there's no server and reads these files instead.

Run (from the project folder):
    export ANTHROPIC_API_KEY=...        # optional: without it, looks show review quotes
    python3 scripts/export_static.py                 # everything
    python3 scripts/export_static.py --no-llm        # fast, no captions (good for a first test)
    python3 scripts/export_static.py --workers 4     # fewer parallel model calls
    python3 scripts/export_static.py --captions every-city   # model captions only for "every city" spreads
                                                             # (~400 instead of ~1,900: faster and cheaper)

Then push the docs/ folder and turn on Pages: Settings -> Pages -> Deploy from branch -> main, /docs.

What gets published: the app, the map counts, the K-Means results, and for each spread the
short quote shown on each card (with a link to the full Vogue review). The full review text
(data/shows.json, the CSV) is NOT published.
"""

import argparse
import json
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import agent  # noqa: E402
import server  # noqa: E402  (only for meta(); importing it doesn't start the server)
from themes import MIN_SHOWS_PER_THEME, THEME_KEYS  # noqa: E402

OUT = ROOT / "docs"


def slug(v):
    return "all" if v in (None, "") else "".join(c if c.isalnum() or c == "-" else "_" for c in str(v))


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def public_looks(r):
    """Drop the extra review sentences: the published file keeps only the quote shown on each card."""
    for lk in r.get("looks", []):
        lk.pop("evidence", None)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true", help="skip the model; looks show review quotes")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--captions", choices=["all", "every-city"], default="all",
                    help="which spreads get model captions (the rest show review quotes)")
    args = ap.parse_args()
    use_llm = not args.no_llm and agent.llm.status()["mode"] != "off"
    print(f"LLM: {'on (' + agent.llm.status().get('model', '') + ')' if use_llm else 'off, looks will show review quotes'}")

    data = OUT / "data"
    if data.exists():
        shutil.rmtree(data)
    for f in ("index.html", "app.js", "style.css"):
        shutil.copy(ROOT / "web" / f, OUT / f)
    if (ROOT / "web" / "vendor").exists():
        shutil.copytree(ROOT / "web" / "vendor", OUT / "vendor", dirs_exist_ok=True)
    (OUT / ".nojekyll").write_text("")  # tells GitHub Pages to serve files as they are

    meta = server.meta()
    if not use_llm:
        meta["llm"] = {"mode": "off"}
    write(data / "meta.json", meta)

    by_season = agent.CITIES.get("by_season", {})
    jobs = []  # (season_key, city or None)
    for k, s in agent.SEASONS.items():
        if not s["offered"]:
            continue
        jobs.append((k, None))
        jobs += [(k, c) for c, n in by_season.get(k, {}).items() if n >= MIN_SHOWS_PER_THEME and c in agent.HUB_NAMES]

    for k, c in jobs:
        write(data / "season" / f"{slug(k)}__{slug(c)}.json", agent.season_info(k, c))

    tasks = [(k, c, t) for k, c in jobs for t in THEME_KEYS]
    print(f"{len(jobs)} city-seasons, {len(tasks)} spreads to build…")
    t0, done, counts = time.time(), 0, {"ok": 0, "thin": 0, "llm": 0, "error": 0}

    def build(k, c, t):
        r = public_looks(agent.run_looks(k, t, use_llm=use_llm and (args.captions == "all" or c is None), city=c))
        write(data / "looks" / f"{slug(k)}__{slug(c)}__{slug(t)}.json", r)
        return r

    with ThreadPoolExecutor(max_workers=args.workers if use_llm else 1) as pool:
        futs = [pool.submit(build, *x) for x in tasks]
        for f in as_completed(futs):
            r = f.result()
            done += 1
            counts[r["status"] if r["status"] in counts else "error"] += 1
            if r.get("looks") and any(lk["source"] == "llm" for lk in r["looks"]):
                counts["llm"] += 1
            if done % 100 == 0 or done == len(tasks):
                print(f"  {done}/{len(tasks)}  ({time.time() - t0:.0f}s)  {counts}")

    # Wrapped: one model headline per season, then the same story for each theme.
    seasons = [k for k, c in jobs if c is None]

    def wrap(k):
        base = agent.run_wrapped(k, None, use_llm=use_llm)
        for t in THEME_KEYS:
            w = agent.run_wrapped(k, t, use_llm=False)
            w.update(headline=base["headline"], headline_source=base["headline_source"], llm=base["llm"])
            w["trace"] = [st if st["name"] != "Write headline" else
                          next(b for b in base["trace"] if b["name"] == "Write headline") for st in w["trace"]]
            write(data / "wrapped" / f"{slug(k)}__{slug(t)}.json", w)

    with ThreadPoolExecutor(max_workers=args.workers if use_llm else 1) as pool:
        list(pool.map(wrap, seasons))

    size = sum(p.stat().st_size for p in data.rglob("*.json")) / 1e6
    print(f"Done in {time.time() - t0:.0f}s: {counts['ok']} spreads ({counts['llm']} with model captions), "
          f"{counts['thin']} thin, {counts['error']} errors. docs/data is {size:.1f} MB.")
    print("Test it locally:  cd docs && python3 -m http.server 8001   then open http://localhost:8001")


if __name__ == "__main__":
    main()
