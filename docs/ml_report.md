# K-Means on season theme mixes: model notes

**Question:** which past seasons were written about most like the one a user picks?

**Data:** 78 seasons with 50+ reviewed shows. **Features:** the share of each season's reviews mentioning each of six themes (Romantic, Unique Craft, Sharp Tailoring, Everyday Dressing, House Heritage, Experimental), divided by the season's total so they describe the relative mix, then standardised to mean 0 and sd 1.

## Revision after the first version

Version 1 clustered the raw shares. Its best result was k = 2 (silhouette 0.368), but the two groups were mostly old vs. new seasons (mean years 2009.5 and 2018.9; cluster explains 46% of year variation). The cause: the total share of theme words rises over time (correlation with year 0.72), so the model was sorting by how wordy reviews were, not by style. Version 2 divides by each season's total to compare the *mix* of themes. k = 2 was also too coarse to be a useful “season type” for users, so the search starts at k = 3.

## Choosing k

| k | silhouette | inertia |
|---|---|---|
| 3 | 0.222 | 304.4 |
| 4 | 0.198 | 261.1 |
| 5 | 0.222 | 230.7 |
| 6 | 0.204 | 212.3 |
| 7 | 0.189 | 194.5 |
| 8 | 0.206 | 176.1 |

Chose **k = 3**, the highest silhouette score in that range (ties go to the smaller k).

## Clusters

| Cluster | Seasons | Years (mean, range) | Above-average themes |
|---|---|---|---|
| Everyday Dressing + Romantic seasons | 20 | 2011.8 (2000–2025) | Everyday Dressing, Romantic |
| Sharp Tailoring + Unique Craft seasons | 21 | 2008.1 (2001–2015) | Sharp Tailoring, Unique Craft |
| House Heritage + Experimental seasons | 37 | 2018.3 (2011–2025) | House Heritage, Experimental |

## Checks and limitations

- **Separation:** best silhouette is 0.222. Below about 0.25 the groups overlap a lot, so the app shows the *closest season* (a direct distance) as the main result and the cluster name as a softer label.
- **Stability:** refitting with 20 other random seeds gives a mean adjusted Rand index of 0.722 (1.0 = identical groups).
- **Time:** cluster membership explains 40% of the variation in year, so part of what the clusters capture is *era* (how Vogue's writing changed over time), not only the style of a season.
- **2-D map:** PCA keeps 54% of the variation in two dimensions, so the map is a rough picture; distances are computed on all six themes.
- **Keyword features:** themes are keyword matches, so a review that says “not romantic” still counts as romantic. The clusters inherit that noise.
- **Mixed seasons:** a fall season mixes ready-to-wear, menswear and couture, so its mix partly reflects which collection types were shown.
