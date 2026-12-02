# Stamped: The Runway Passport

Pick a fashion season, pick a theme, and see how different houses interpreted it on the runway, with captions checked against the original Vogue Runway reviews. Then get a "Wrapped" summary of the season, including its closest match from a K-Means model.

DESIGNTK 530 final project · Rachel Chen

## Run it

You need Python 3.10 or newer. The web server uses only the standard library.

```bash
# 1. Build the data (needs pandas + scikit-learn: pip install -r requirements.txt)
python scripts/build_data.py data/fashiondb_vogue_reviews_clean.csv
python scripts/train_kmeans.py

# 2. (Optional) turn on LLM captions with ONE of these
export ANTHROPIC_API_KEY=your-anthropic-key   # or: export OPENAI_API_KEY=your-openai-key

# 3. Start the site
python server.py
# open http://localhost:8000
```

Without an API key the site still works: captions are off and each look shows the review sentence that uses the theme's words, which the site says on screen.

**Runway photos (optional):** run `python scripts/build_photos.py` somewhere that can reach Hugging Face, like Colab. It writes `data/photos.json`; restart the server and the photos appear. Photos load from Vogue's own servers with a credit, and nothing is downloaded or re-hosted.

That dataset has gaps (almost no photos for 2004–2008, none for 2024–2025). `python scripts/fill_missing_photos.py` fills them from each show's own Vogue Runway page: it reads the page's lead photo link and saves the full head-to-toe version (2:3, like the other photos). It opens one page per show with a pause between them, so a full run takes about an hour; try `--season spring-2006` first. It can be stopped and rerun safely, and the original file is backed up to `data/photos.before_fill.json`.

**Check the guardrails:** `python scripts/check_agent.py` runs the agent with a fake model that gives one bad answer, to show the retry, the quote check, the thin-season route and the no-key fallback.

## What's where

| File | What it does |
|---|---|
| `web/` | The website: four screens (season → theme → looks → Wrapped) |
| `server.py` | Small web server and JSON API |
| `agent.py` | The agent: coverage check → evidence → pick looks → LLM captions → verify → retry or fall back; also the Wrapped and the vibe router |
| `llm.py` | LLM client (Claude or OpenAI) using only the standard library |
| `themes.py` | Theme keyword lists (same as my midterm) and thresholds |
| `scripts/build_data.py` | Midterm CSV → `data/shows.json`, `data/seasons.json` |
| `scripts/train_kmeans.py` | K-Means on season theme mixes → `data/season_ml.json`, `docs/ml_report.md` |
| `scripts/build_photos.py` | Joins photos from traopia/vogue-runway to my shows |
| `scripts/fill_missing_photos.py` | Fills shows with no matched photo using the lead photo from each show's Vogue Runway page |
| `docs/ml_report.md` | How k was chosen, the clusters, and the model's limitations |

## Data

- **Reviews:** FashionDB ([traopia/FashionDB](https://huggingface.co/datasets/traopia/FashionDB)), cleaned in my midterm: 13,983 reviewed shows, 1988–2025.
- **Photos:** [traopia/vogue-runway](https://huggingface.co/datasets/traopia/vogue-runway), one row per runway photo with automatic clothing tags.

The review text is Vogue's copyrighted writing, so `data/shows.json` and the CSV are kept out of the public repo (see `.gitignore`). Rebuild them with step 1.

Reviews and photos © Vogue Runway. An independent student project, not affiliated with Vogue or Condé Nast. Built with AI assistance (Claude); see the project notebook's AI appendix.

## Map, passport and the online version (Dec 2 update)

- **Map home screen:** drag the world map, slide (or press play) through the years, and the city pins grow and shrink with the number of reviewed shows. Pick a city on the map or the shows board, then a season on the boarding pass.
- **City data:** each show's real city from `traopia/vogue-runway` when `build_photos.py` has saved `data/show_cities.json`; otherwise the house's home fashion week, estimated from its reviews (`cities.py`).
- **Passport:** every collection you open stamps your passport (saved in the browser). Tap a stamp to go back to it. Stamps also appear in the Wrapped story.
- **Online version (GitHub Pages):** `python3 scripts/export_static.py` runs the agent ahead of time for every city, season and theme and saves the answers in `docs/`. Push, then Settings → Pages → Deploy from branch → `main` / `docs`. The full review text is not published, only the quote on each card.

Rebuild order after changing data: `build_photos.py` (optional) → `build_data.py` → `train_kmeans.py` (only if seasons changed) → `export_static.py`.
