"""Step 2: traditional ML. Group seasons by their theme mix with K-Means, and find each season's closest match.

Question it answers: "Which past seasons were written about most like this one?"
This powers the "closest season" and "season type" cards on the Wrapped screen, and the agent uses
the distances to suggest a nearby season when a theme is too thin in the one the user picked.

Run:  python scripts/train_kmeans.py      (after build_data.py)

Writes:
  data/season_ml.json   cluster per season, cluster names, nearest seasons, 2-D map coordinates
  docs/ml_report.md     how the model was chosen and checked, with the numbers
"""

import json
import sys
from pathlib import Path

import numpy as np
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from themes import THEME_KEYS, THEMES  # noqa: E402

K_RANGE = range(3, 9)  # 2 groups is too coarse to be a useful 'season type' for users
SEED = 0


def main():
    seasons = json.loads((ROOT / "data" / "seasons.json").read_text())

    # --- Preprocessing --------------------------------------------------------------
    # Only seasons with 50+ reviewed shows: in smaller seasons one or two reviews swing the shares.
    keys = [k for k, s in seasons.items() if s["offered"]]
    # Raw features: the share of reviews mentioning each of the six themes (one row per season).
    shares = np.array([[seasons[k]["theme_share"][t] for t in THEME_KEYS] for k in keys])
    years = np.array([seasons[key]["year"] for key in keys])
    v1 = first_version_check(shares, years)
    # Revision: recent reviews mention MORE theme words overall, so raw shares mostly sort seasons by era.
    # Divide by each season's total so the features describe the MIX of themes, not how wordy the reviews were.
    X_raw = shares / shares.sum(axis=1, keepdims=True)
    # Standardise each theme (mean 0, sd 1) so common themes like tailoring don't dominate the distance.
    scaler = StandardScaler().fit(X_raw)
    X = scaler.transform(X_raw)

    # --- Choosing k -------------------------------------------------------------------
    rows = []
    for k in K_RANGE:
        km = KMeans(n_clusters=k, n_init=20, random_state=SEED).fit(X)
        rows.append({"k": k, "silhouette": round(float(silhouette_score(X, km.labels_)), 3), "inertia": round(float(km.inertia_), 1)})
    best = max(rows, key=lambda r: r["silhouette"])
    k = best["k"]

    # --- Fitting ----------------------------------------------------------------------
    km = KMeans(n_clusters=k, n_init=20, random_state=SEED).fit(X)
    labels = km.labels_

    # Stability: refit with 20 other seeds and compare the groupings (1.0 = identical).
    aris = [adjusted_rand_score(labels, KMeans(n_clusters=k, n_init=1, random_state=s).fit(X).labels_) for s in range(1, 21)]

    # --- Interpreting -----------------------------------------------------------------
    # Name each cluster by its two themes furthest above average (centroids are in standardised units).
    clusters = {}
    for c in range(k):
        z = km.cluster_centers_[c]
        top = [THEME_KEYS[i] for i in np.argsort(z)[::-1][:2] if z[i] > 0]
        low = THEME_KEYS[int(np.argmin(z))]
        name = " + ".join(THEMES[t]["label"] for t in top) + " seasons" if top else "Quiet seasons"
        members = [keys[i] for i in range(len(keys)) if labels[i] == c]
        clusters[c] = {
            "id": c,
            "name": name,
            "high_themes": top,
            "low_theme": low,
            "size": len(members),
            "mean_year": round(float(years[labels == c].mean()), 1),
            "year_range": [int(years[labels == c].min()), int(years[labels == c].max())],
            "centroid_mix_pct": {t: round(float(v) * 100, 1) for t, v in zip(THEME_KEYS, scaler.inverse_transform([z])[0])},
        }

    # Closest seasons: Euclidean distance in the standardised theme space.
    D = np.linalg.norm(X[:, None, :] - X[None, :, :], axis=2)
    coords = PCA(n_components=2, random_state=SEED).fit(X)
    xy = coords.transform(X)
    out_seasons = {}
    for i, key in enumerate(keys):
        order = [j for j in np.argsort(D[i]) if j != i]
        out_seasons[key] = {
            "cluster": int(labels[i]),
            "nearest": [{"key": keys[j], "distance": round(float(D[i, j]), 2)} for j in order[:5]],
            "map_xy": [round(float(xy[i, 0]), 3), round(float(xy[i, 1]), 3)],
        }

    # Does the grouping mostly track time? (Share of year variance explained by cluster.)
    ss_tot = float(((years - years.mean()) ** 2).sum())
    ss_between = float(sum((labels == c).sum() * (years[labels == c].mean() - years.mean()) ** 2 for c in range(k)))
    eta_sq = ss_between / ss_tot

    result = {
        "features": THEME_KEYS,
        "feature_note": "each theme's share of the season's theme mentions (relative mix), standardised",
        "first_version": v1,
        "n_seasons": len(keys),
        "k": k,
        "k_search": rows,
        "stability_mean_ari": round(float(np.mean(aris)), 3),
        "year_eta_squared": round(eta_sq, 3),
        "pca_explained": [round(float(v), 3) for v in coords.explained_variance_ratio_],
        "median_nearest_distance": round(float(np.median([D[i][[j for j in np.argsort(D[i]) if j != i][0]] for i in range(len(keys))])), 2),
        "clusters": clusters,
        "seasons": out_seasons,
    }
    (ROOT / "data" / "season_ml.json").write_text(json.dumps(result, indent=1))
    write_report(result, seasons)
    print(f"k={k} (silhouette {best['silhouette']}), stability ARI {result['stability_mean_ari']}, year eta^2 {result['year_eta_squared']}")


def first_version_check(shares, years):
    """Version 1 used raw shares. Kept for the report: it shows why the features were changed."""
    X = StandardScaler().fit_transform(shares)
    km = KMeans(n_clusters=2, n_init=20, random_state=SEED).fit(X)
    l = km.labels_
    eta = sum((l == c).sum() * (years[l == c].mean() - years.mean()) ** 2 for c in range(2)) / ((years - years.mean()) ** 2).sum()
    return {
        "best_k": 2,
        "silhouette": round(float(silhouette_score(X, l)), 3),
        "year_eta_squared": round(float(eta), 3),
        "cluster_mean_years": [round(float(years[l == c].mean()), 1) for c in range(2)],
        "corr_total_mentions_year": round(float(np.corrcoef(shares.sum(axis=1), years)[0, 1]), 2),
    }


def write_report(r, seasons):
    lines = [
        "# K-Means on season theme mixes: model notes",
        "",
        "**Question:** which past seasons were written about most like the one a user picks?",
        "",
        f"**Data:** {r['n_seasons']} seasons with 50+ reviewed shows. **Features:** the share of each season's reviews "
        "mentioning each of six themes (" + ", ".join(THEMES[t]["label"] for t in r["features"]) + "), divided by the season's total so they "
        "describe the relative mix, then standardised to mean 0 and sd 1.",
        "",
        "## Revision after the first version",
        "",
        f"Version 1 clustered the raw shares. Its best result was k = 2 (silhouette {r['first_version']['silhouette']}), but the two groups "
        f"were mostly old vs. new seasons (mean years {r['first_version']['cluster_mean_years'][0]} and {r['first_version']['cluster_mean_years'][1]}; "
        f"cluster explains {round(r['first_version']['year_eta_squared']*100)}% of year variation). The cause: the total share of theme words "
        f"rises over time (correlation with year {r['first_version']['corr_total_mentions_year']}), so the model was sorting by how wordy reviews "
        "were, not by style. Version 2 divides by each season's total to compare the *mix* of themes. k = 2 was also too coarse to be a useful "
        "“season type” for users, so the search starts at k = 3.",
        "",
        "## Choosing k",
        "",
        "| k | silhouette | inertia |",
        "|---|---|---|",
    ] + [f"| {row['k']} | {row['silhouette']} | {row['inertia']} |" for row in r["k_search"]] + [
        "",
        f"Chose **k = {r['k']}**, the highest silhouette score in that range (ties go to the smaller k).",
        "",
        "## Clusters",
        "",
        "| Cluster | Seasons | Years (mean, range) | Above-average themes |",
        "|---|---|---|---|",
    ] + [
        f"| {c['name']} | {c['size']} | {c['mean_year']} ({c['year_range'][0]}–{c['year_range'][1]}) | "
        + (", ".join(THEMES[t]["label"] for t in c["high_themes"]) or "none") + " |"
        for c in r["clusters"].values()
    ] + [
        "",
        "## Checks and limitations",
        "",
        f"- **Separation:** best silhouette is {max(x['silhouette'] for x in r['k_search'])}. Below about 0.25 the groups overlap a lot, so the "
        "app shows the *closest season* (a direct distance) as the main result and the cluster name as a softer label.",
        f"- **Stability:** refitting with 20 other random seeds gives a mean adjusted Rand index of {r['stability_mean_ari']} (1.0 = identical groups).",
        f"- **Time:** cluster membership explains {round(r['year_eta_squared']*100)}% of the variation in year, so part of what the clusters "
        "capture is *era* (how Vogue's writing changed over time), not only the style of a season.",
        f"- **2-D map:** PCA keeps {round(sum(r['pca_explained'])*100)}% of the variation in two dimensions, so the map is a rough picture; distances are computed on all six themes.",
        "- **Keyword features:** themes are keyword matches, so a review that says “not romantic” still counts as romantic. The clusters inherit that noise.",
        "- **Mixed seasons:** a fall season mixes ready-to-wear, menswear and couture, so its mix partly reflects which collection types were shown.",
    ]
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "ml_report.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
