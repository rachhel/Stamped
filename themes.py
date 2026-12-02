"""Theme definitions shared by the data scripts and the app.

These are the same keyword lists as my midterm notebook. A review "mentions" a theme
if it uses any of the theme's words at least once (matched at the start of a word,
so "tailor" also catches "tailored" and "tailoring").
"Clientele" is left out of the app: it isn't a style someone would browse by.
"""

import re

THEMES = {
    "romance": {"label": "Romantic", "words": ["romantic", "romance", "dream", "fairy", "ethereal", "delicate"]},
    "craft": {"label": "Unique Craft", "words": ["embroider", "handmade", "hand-", "atelier", "craft", "artisan", "beaded", "beading"]},
    "tailoring": {"label": "Sharp Tailoring", "words": ["tailor", "suiting", "blazer", "lapel", "pinstripe", "trouser"]},
    "real-life dressing": {"label": "Everyday Dressing", "words": ["wearable", "customer", "everyday", "practical", "wardrobe", "commercial"]},
    "heritage": {"label": "House Heritage", "words": ["archive", "heritage", "founder", "legacy", "tradition", "house code"]},
    "experimentation": {"label": "Experimental", "words": ["experiment", "avant-garde", "conceptual", "deconstruct", "radical", "innovat"]},
}
THEME_KEYS = list(THEMES)

# Seasons with fewer reviewed shows than this are shown but can't be opened: too little to summarise.
MIN_SHOWS_PER_SEASON = 50
# A theme needs at least this many matching shows in a season before the agent will build a spread.
MIN_SHOWS_PER_THEME = 4


def theme_regex(theme):
    """Regex matching any of a theme's words at the start of a word."""
    return re.compile(r"\b(?:" + "|".join(re.escape(w) for w in THEMES[theme]["words"]) + ")", re.IGNORECASE)
