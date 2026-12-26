"""Taste profiles: what each person loves more than a typical film has it, and how close a film is to that."""
import math
from collections import Counter, defaultdict

from .letterboxd_films import Film
from .moods import _clamp
from .pool import Pool

FEATURE_WEIGHTS = {"genre": 1.0, "theme": 0.9, "director": 1.6, "cast": 0.5, "country": 0.35, "lang": 0.35,
                   "decade": 0.35}


def features(f: Film) -> dict[str, float]:
    out = {}
    for g in f.genres:
        out[f"genre:{g}"] = FEATURE_WEIGHTS["genre"]
    for t in f.themes:
        out[f"theme:{t}"] = FEATURE_WEIGHTS["theme"]
    for d in f.directors:
        out[f"director:{d}"] = FEATURE_WEIGHTS["director"]
    for c in f.cast[:5]:
        out[f"cast:{c}"] = FEATURE_WEIGHTS["cast"]
    for c in f.countries[:2]:
        out[f"country:{c}"] = FEATURE_WEIGHTS["country"]
    if f.language:
        out[f"lang:{f.language}"] = FEATURE_WEIGHTS["lang"]
    if f.year:
        out[f"decade:{f.year // 10 * 10}"] = FEATURE_WEIGHTS["decade"]
    return out


def build_profiles(pool: Pool) -> tuple[dict[str, dict[str, float]], dict[str, float]]:
    """Per-user feature weights and an IDF table over every film we know.

    A profile is what someone loves *more than a typical film in tonight's pool has it*: most favourites are
    English-language dramas because most films are, so those cancel out and what's left is the real taste
    (Villeneuve, anime, war epics). Without this, any plain drama looked like everyone's cup of tea."""
    df = Counter()
    feats = {s: features(f) for s, f in pool.films.items()}
    for fv in feats.values():
        df.update(fv)  # sums weights, so df[k] / n is the pool's average value of feature k
    n = max(len(feats), 1)
    # plain log(n/df): "English" or "Drama" on half the films should say very little on its own
    idf = {k: math.log((n + 1) / (1 + c / FEATURE_WEIGHTS[k.split(":")[0]])) for k, c in df.items()}
    profiles = {}
    for user, seeds in pool.seeds.items():
        prof = defaultdict(float)
        net = 0.0
        for sd in seeds:
            if sd.slug in feats:
                net += sd.weight
                for k, w in feats[sd.slug].items():
                    prof[k] += sd.weight * w
        # people (directors, cast) are rare enough that their base rate is noise; only the broad strokes centre
        profiles[user] = {k: prof.get(k, 0.0) - (0 if k.startswith(("director:", "cast:")) else net * c / n)
                          for k, c in df.items()}
    return profiles, idf


def taste(fv: dict[str, float], prof: dict[str, float], idf: dict[str, float]) -> float:
    num = sum(prof.get(k, 0) * w * idf.get(k, 1) for k, w in fv.items())
    den = math.sqrt(sum((w * idf.get(k, 1)) ** 2 for k, w in fv.items())) or 1
    return num / den


def _closeness(raw: dict[str, float]) -> dict[str, float]:
    """raw taste -> 0..1 on a per-person scale: 1 = as strong a fit as this person's top 2% of tonight's options,
    0 = no pull at all (or a push away). Linear in between, so "doesn't mind it" stays far below "would love it"
    for everyone, unlike a rank, where a neutral film can sit in someone's top 20% of a pool built around a friend.
    ponytail: anchored on the candidates, not on favourites; a favourite barely resembles the others for eclectic
    taste, so it made a poor yardstick."""
    vals = sorted(raw.values())
    ref = vals[int(len(vals) * 0.98)] if vals else 1
    ref = ref if ref > 0 else 1
    return {s: _clamp(v / ref) for s, v in raw.items()}
