"""The moods and eras, and how well a film fits a mood."""
import re
from dataclasses import replace
from functools import lru_cache

from .letterboxd_films import Film

MOODS = {
    "cozy": {
        "label": "Cozy",
        "genres": {"Comedy": 0.6, "Family": 0.9, "Animation": 0.8, "Romance": 0.25},
        "kw": ["heartwarming", "feel-good", "charming", "wholesome", "cozy", "sweet", "touching", "friendship",
               "whimsical", "delightful", "uplifting", "endearing", "gentle", "comforting", "heartfelt"],
        "anti": ["horror", "gore", "violent", "disturbing", "brutal", "terrifying", "grisly", "heartbreak", "war", "nazi",
                 "holocaust", "suffering"],
    },
    "tense": {
        "label": "Thrilling",
        "genres": {"Thriller": 1.0, "Crime": 0.7, "Action": 0.6, "Mystery": 0.6},
        "kw": ["tense", "suspense", "gripping", "thrilling", "heist", "chase", "nerve", "survival",
               "conspiracy", "espionage", "spy", "cat-and-mouse", "pulse", "high-stakes", "adrenaline"],
        "anti": ["heartwarming", "whimsical", "wholesome"],
    },
    "funny": {
        "label": "Funny",
        "genres": {"Comedy": 1.0},
        "kw": ["funny", "hilarious", "comedy", "comedic", "witty", "quirky", "absurd", "satire", "humor",
               "humour", "laugh", "slapstick", "outrageous", "zany", "raunchy", "parody", "deadpan"],
        "anti": ["tragic", "heartbreak", "grief", "suffering", "bleak", "nazi", "holocaust"],
    },
    "emotional": {
        "label": "Emotional",
        "genres": {"Drama": 0.8, "Romance": 0.5},
        "kw": ["moving", "heartbreak", "tragic", "emotional", "tear", "grief", "loss", "sad", "poignant",
               "touching", "sentimental", "melancholy", "devastating", "suffering", "mourning"],
        "anti": ["slapstick", "zany", "raunchy"],
    },
    "mindbend": {
        "label": "Mind-bending",
        "genres": {"Science Fiction": 0.6, "Mystery": 0.5, "Thriller": 0.3},
        # Letterboxd tags real head-trips "surreal", "dreamlike", "thought-provoking"; its "twisted dark
        # psychological thriller" sits on every crime procedural, so "twist" counts but "psychological" doesn't
        "kw": ["mind-bending", "twist", "surreal", "dream", "thought-provoking", "reality", "time travel", "puzzle",
               "philosophical", "existential", "cerebral", "enigmatic", "paranoia", "identity", "memory",
               "simulation", "nonlinear", "unreliable"],
        "anti": ["slapstick", "wholesome"],
        # Letterboxd hangs "Surreal and thought-provoking visions of life and death" on every weighty drama and
        # on Princess Mononoke; nobody leaves those films asking what was real
        "ignore": ["visions of life and death"],
    },
    "dark": {
        "label": "Scary",
        "genres": {"Horror": 1.0, "Thriller": 0.5},
        "kw": ["horror", "terrifying", "creepy", "disturbing", "eerie", "haunting", "dread", "supernatural",
               "gore", "nightmare", "sinister", "bleak", "unsettling", "macabre", "chilling", "scary", "demonic",
               "slasher", "grisly"],
        "anti": ["heartwarming", "wholesome", "feel-good", "whimsical"],
    },
    "epic": {
        "label": "Epic adventure",
        "genres": {"Adventure": 1.0, "Fantasy": 0.8, "Science Fiction": 0.6, "War": 0.5, "Action": 0.5,
                   "History": 0.4},
        "kw": ["epic", "adventure", "quest", "journey", "spectacular", "battle", "kingdom", "galaxy", "legend",
               "heroic", "sweeping", "grand", "space", "mythical", "monster", "superhero", "empire"],
        "anti": ["nazi", "holocaust", "heartbreak"],
    },
    "romantic": {
        "label": "Romantic",
        "genres": {"Romance": 1.0},
        "kw": ["romance", "romantic", "love", "passion", "lovers", "falling in love", "desire", "courtship"],
        "anti": ["gore", "slasher", "terrifying"],
    },
    "artful": {
        "label": "Artsy",
        "genres": {"Drama": 0.4, "Fantasy": 0.3},
        "kw": ["beautiful", "poetic", "dreamlike", "atmospheric", "visually", "stunning", "contemplative",
               "meditative", "lyrical", "artistic", "beauty", "mesmerizing", "surreal", "quiet", "ethereal",
               "elegant"],
        "anti": ["slapstick", "raunchy", "superhero"],
    },
    "true": {
        "label": "True story",
        "genres": {"Documentary": 1.0, "History": 0.6},
        "kw": ["true story", "documentary", "biography", "biopic", "real-life", "historical", "based on",
               "inspiring", "politics", "journalism", "musician", "legacy"],
        "anti": ["supernatural", "superhero", "fantasy"],
    },
}

# Genres that make a film read as the *wrong* mood to a person, however many keywords it hits
# (Isle of Dogs is tagged Adventure, but nobody calls a 100-minute stop-motion comedy an "epic escape").
AVOID = {
    "cozy": {"Horror": 1.0, "War": 0.8, "Thriller": 0.6, "Crime": 0.5},
    "tense": {"Family": 1.0, "Documentary": 0.8, "Animation": 0.6, "Romance": 0.3},
    "funny": {"War": 0.8, "Horror": 0.6, "Documentary": 0.5, "Thriller": 0.4},
    "emotional": {"Horror": 0.6, "Action": 0.4, "Crime": 0.4},
    "mindbend": {"Family": 0.8, "Documentary": 0.8, "Crime": 0.5, "Romance": 0.4, "Comedy": 0.3, "Horror": 0.3},
    "dark": {"Family": 1.0, "Comedy": 0.5, "Romance": 0.5, "Animation": 0.4},
    "epic": {"Documentary": 1.0, "Comedy": 0.6, "Horror": 0.5, "Crime": 0.4, "Romance": 0.3, "Family": 0.3, "Animation": 0.3},
    "romantic": {"Horror": 1.0, "War": 0.6, "Action": 0.3},
    "artful": {"Action": 0.6, "Family": 0.5, "Comedy": 0.3},
    "true": {"Fantasy": 1.0, "Science Fiction": 1.0, "Animation": 0.6, "Horror": 0.6},
}
# Moods a film can't really be without one of these genres (a romance needs Romance, a comedy needs Comedy)
CORE = {"funny": {"Comedy"}, "romantic": {"Romance"}, "dark": {"Horror", "Thriller"},
        "true": {"Documentary", "History"}, "tense": {"Thriller", "Crime", "Mystery", "Action"}}
# +1: the mood wants a long, sweeping film; -1: it wants a light, short one
LENGTH = {"epic": 1, "cozy": -1, "funny": -1}

ERAS = {"new": (2015, 9999), "modern": (1990, 2014), "classic": (0, 1989)}
ERA_DECADES = {"new": ["2010s", "2020s"], "modern": ["1990s", "2000s"], "classic": ["1960s", "1970s", "1980s"]}
# Letterboxd genre slugs to browse when a mood is picked (so the vibe can surface films outside everyone's taste)
MOOD_BROWSE = {"cozy": ["family", "animation"], "tense": ["thriller"], "funny": ["comedy"], "emotional": ["drama"],
               "mindbend": ["science-fiction", "mystery"], "dark": ["horror"], "epic": ["adventure", "fantasy"],
               "romantic": ["romance"], "artful": [], "true": ["documentary", "history"]}


def _clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def _text(f: Film) -> tuple[str, str]:
    return " | ".join(f.themes + f.genres).lower(), f"{f.tagline} {f.synopsis}".lower()


@lru_cache(maxsize=None)
def _rx(words: tuple[str, ...]) -> re.Pattern:
    # word-start boundary so "tense" doesn't fire on "intense"; prefix ok so "romance" hits "romances"
    return re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + ")")


def _count(words, text: str) -> int:
    return len(set(_rx(tuple(words)).findall(text))) if words else 0


def mood_score(f: Film, mood: str) -> tuple[float, str | None]:
    """0..1 fit for one mood, plus the theme that best shows it (for the 'why')."""
    m = MOODS[mood]
    if m.get("ignore"):
        f = replace(f, themes=[t for t in f.themes if not any(x in t.lower() for x in m["ignore"])])
    themes, syn = _text(f)
    genre = max((m["genres"].get(g, 0) for g in f.genres), default=0)
    # themes are Letterboxd's curated nanogenres; a synopsis saying "epic journey" is cheap talk
    kw = _clamp((_count(m["kw"], themes) + 0.25 * _count(m["kw"], syn)) / 2)
    anti = _count(m["anti"], themes) * 0.3
    avoid = max((AVOID[mood].get(g, 0) for g in f.genres), default=0)
    shape = 0.5
    if LENGTH.get(mood) and f.runtime:
        long = _clamp((f.runtime - 105) / 45)  # 1h45 -> 0, 2h30 -> 1
        shape = long if LENGTH[mood] > 0 else 1 - long
    hits = [(_count(m["kw"], t.lower()) - _count(m["anti"], t.lower()), -i, t) for i, t in enumerate(f.themes)]
    best = max(hits, default=(0, 0, None))
    score = 0.45 * genre + 0.45 * kw + 0.2 * (shape - 0.5) - 0.45 * avoid - anti
    if mood in CORE and not CORE[mood] & set(f.genres):
        score = min(score, 0.15)
    return _clamp(score), best[2] if best[0] > 0 else None
