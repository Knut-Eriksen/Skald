"""Pure recommendation logic: seeds -> taste profiles -> scored, explained picks.

No I/O in here, so it is fast enough to re-score live while the vibe is tweaked.
"""
import math
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import date

from .letterboxd_films import Film
from .moods import ERAS, MOODS, _clamp, mood_score
from .pool import Ask, Pool, is_series
from .reasons import _because, _first_names, _names
from .taste import _closeness, build_profiles, features, taste

DEFAULT_ANSWERS = {
    "moods": [],          # up to 2 MOODS keys; empty = anything
    "runtime": None,      # max minutes or None
    "era": "any",         # ERAS key or "any"
    "fame": "any",        # "popular" | "between" | "gem" | "any"
    "source": "mix",      # "watchlist" | "mix" | "discover"
    "subtitles": True,    # False = English-language only
    "animation": True,    # False = drop animated films
}


def popularity(f: Film) -> float:
    """0..1 how well-known a film is in absolute terms. Counts ratings per year too, so a brand-new Brad Pitt
    film with 250k ratings reads as big, not as a deep cut next to classics with a million."""
    total = _clamp((math.log10(f.rating_count + 1) - 4.3) / 1.7)  # 20k -> 0, 1M -> 1
    age = max(1, date.today().year - (f.year or date.today().year))
    per_year = _clamp((math.log10(f.rating_count / age + 1) - 3.7) / 1.6)  # 5k/yr -> 0, 200k/yr -> 1
    return max(total, per_year)


def fame_fit(p: float, fame: str) -> float:
    """p = how well-known the film is (0..1), half absolute and half relative to tonight's candidates."""
    return {"popular": p, "gem": 1 - p, "between": 1 - abs(p - 0.5) * 2}.get(fame, 0.6)


def quality(f: Film) -> float:
    # saturates at 4.0: past that, "how good" matters less than "for us" (a 4.6 1963 classic isn't a better
    # Friday pick than a 4.0 film everyone's into)
    return _clamp((f.rating - 2.8) / 1.2) if f.rating else 0.35


def _rank01(values: dict[str, float]) -> dict[str, float]:
    """Percentile rank in [0, 1] (robust to wildly different profile scales)."""
    vals = sorted(values.values())
    n = max(len(vals) - 1, 1)
    # ties share their midpoint rank, so films nobody's taste says anything about all land in the middle
    return {s: (bisect_left(vals, v) + bisect_right(vals, v) - 1) / 2 / n for s, v in values.items()}


def _seen_version(title: str, seen: set[str]) -> bool:
    return title in seen or any(title.startswith(t + " and ") for t in seen if len(t) > 8)


def recommend(pool: Pool, answers: dict | None = None, limit: int = 30, ask: Ask | None = None) -> list[dict]:
    a = {**DEFAULT_ANSWERS, **(answers or {})}
    if ask:  # the request replaces the mood
        a["moods"] = []
    users = {u.profile.username: u for u in pool.users}
    display = _first_names(users)
    n_users = len(users)
    solo = n_users == 1

    if ask:
        cand = ask.chosen | ask.similar
    elif a["source"] == "watchlist":
        cand = set(pool.watchlisted)
    elif a["source"] == "discover":
        cand = set(pool.discovered) - set(pool.watchlisted)
    else:
        cand = set(pool.watchlisted) | set(pool.discovered)
    if a["source"] != "watchlist":
        for m in a["moods"]:
            cand |= pool.vibe_found.get(m, set()) - set(pool.watchlisted)
    cand = [s for s in cand - pool.watched_any if s in pool.films]

    # hard filters
    def keep(f: Film) -> bool:
        if f.rating_count < 25 or (f.runtime and f.runtime < 40):
            return False  # unreleased/too obscure, or shorts
        if is_series(f):
            return False
        if not a["subtitles"] and f.language not in (None, "English", "No spoken language"):
            return False
        if not a["animation"] and "Animation" in f.genres:
            return False
        if a["runtime"] and f.runtime and f.runtime > a["runtime"] + 8:
            return False
        if ask and ((ask.max_runtime and f.runtime and f.runtime > ask.max_runtime)
                    or (ask.year_from and f.year and f.year < ask.year_from)
                    or (ask.year_to and f.year and f.year > ask.year_to)):
            return False
        return True

    # another version of something they've seen (a TV remake, a re-cut anthology) isn't a new film tonight
    seen_titles = {re.sub(r" \(\d{4}\)$", "", x.name).lower() for u in pool.users for x in u.watched}
    cand = [s for s in cand if keep(pool.films[s]) and not _seen_version(pool.films[s].title.lower(), seen_titles)]
    if not cand:
        return []

    profiles, idf = build_profiles(pool)
    feats = {s: features(pool.films[s]) for s in cand}
    raw = {u: {s: taste(feats[s], profiles.get(u, {}), idf) for s in cand} for u in users}
    # how close each film is to that person's own favourites (1 = as close as a typical favourite): one scale
    # for everyone, so a film one friend merely doesn't mind can't pass for one they'd love
    per_user = {u: _closeness(raw[u]) for u in users}
    for s, who in pool.watchlisted.items():  # saving a film says "I want to see this": at least halfway there,
        for u in who:                        # and taste decides the rest
            if s in per_user.get(u, {}):
                per_user[u][s] = 0.5 + 0.5 * per_user[u][s]
    match = {u: {s: round(50 + 49 * c ** 1.3) for s, c in per_user[u].items()} for u in users}
    seed_maps = {u: {sd.slug: sd for sd in pool.seeds.get(u, []) if sd.weight > 0} for u in users}

    rel = _rank01({s: pool.films[s].rating_count for s in cand})
    fame = {s: 0.5 * popularity(pool.films[s]) + 0.5 * rel[s] for s in cand}
    scored = []
    for s in cand:
        f = pool.films[s]
        tastes = [per_user[u][s] for u in users]
        group_taste = 0.5 * sum(tastes) / n_users + 0.5 * min(tastes)  # nobody should be stuck with it
        moods = [(m, *mood_score(f, m)) for m in a["moods"] if m in MOODS]
        fits = [sc for _, sc, _ in moods]
        wl = len(pool.watchlisted.get(s, ())) / n_users
        # what you'd pick with no mood in mind: your taste, how good it is, whether you saved it
        score = 0.65 * group_taste + 0.25 * quality(f) + 0.1 * wl
        if f.rating:  # nobody wants a 2.3-star film recommended to them, however on-theme it is
            score *= _clamp((f.rating - 2.4) / 0.8, 0.3, 1.0)  # 3.2+ untouched, 2.8 halved
        if a["fame"] == "any":  # tilt a little toward films people have actually heard of
            score *= 0.85 + 0.15 * fame[s]
        if fits:  # a mood is a request, not a nudge: the film has to *be* it. Two moods = a blend of both.
            vibe = math.prod(fits) ** (1 / len(fits))
            score *= 0.05 + 0.95 * vibe ** 2  # steep: a 0.2 fit is ~10x behind a 0.7 fit, whatever your taste
        if ask and s not in ask.chosen:
            score *= 0.25  # backup only: nobody checked it against "but not too sad"
        if a["fame"] != "any":
            score *= 0.3 + 0.7 * fame_fit(fame[s], a["fame"])
        if a["era"] in ERAS and f.year:
            lo, hi = ERAS[a["era"]]
            score *= 1.0 if lo <= f.year <= hi else 0.3
        if a["runtime"] and f.runtime and f.runtime > a["runtime"]:
            score *= 0.7
        if a["source"] == "mix" and s in pool.watchlisted:
            score *= 1.08
        scored.append((score, s, moods, tastes))

    scored.sort(key=lambda x: -x[0])

    # light diversity: don't stack one director
    picked, director_count = [], Counter()
    for score, s, moods, tastes in scored:  # all of them, so "mix" has discoveries to draw on
        f = pool.films[s]
        pen = 0.85 ** sum(director_count[d] for d in f.directors)
        picked.append((score * pen, s, moods, tastes))
        director_count.update(f.directors)
    picked.sort(key=lambda x: -x[0])
    if a["source"] == "mix":  # keep both sources visible: at least one discovery in every three
        w = [x for x in picked if x[1] in pool.watchlisted]
        d = [x for x in picked if x[1] not in pool.watchlisted]
        merged = []
        while w or d:
            need_d = d and (not w or (len(merged) % 3 == 2 and d[0][0] >= 0.4 * picked[0][0]))
            take = d if need_d or (d and w and d[0][0] > w[0][0]) else (w or d)
            merged.append(take.pop(0))
        picked = merged
    picked = picked[:limit]
    top = max((x[0] for x in picked), default=1)

    out, used_seeds = [], Counter()
    for score, s, moods, tastes in picked:
        f = pool.films[s]
        reasons = []
        who = sorted(pool.watchlisted.get(s, ()), key=list(users).index)
        if who:
            if solo:
                reasons.append({"kind": "watchlist", "text": "It's been waiting on your watchlist"})
            elif len(who) == n_users:
                reasons.append({"kind": "watchlist", "text": "On everyone's watchlist"})
            else:
                reasons.append({"kind": "watchlist", "text": f"On {_names([display[u] for u in who])}'s watchlist"})
        because = _because(pool, f, s, users, seed_maps, display, solo, used_seeds)
        if because:
            reasons.append({"kind": "taste", "text": because})
        if not who and not because and s not in pool.discovered:
            chart = next((MOODS[m]["label"] for m in a["moods"] if s in pool.vibe_found.get(m, ())), None)
            if chart and f.rating_count:
                n = f.rating_count
                fans = f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n // 1000}k" if n >= 1000 else str(n)
                reasons.append({"kind": "taste", "text": f"Popular {chart.lower()} pick: {fans} Letterboxd ratings"})
        best_mood = max(moods, key=lambda m: m[1], default=None)
        if best_mood and best_mood[1] > 0.35 and best_mood[2]:
            reasons.append({"kind": "vibe", "text": best_mood[2]})
        out.append({
            "film": f.__dict__,
            "score": round(score / top, 4),
            "match": round(0.6 * sum(match[u][s] for u in users) / n_users + 0.4 * min(match[u][s] for u in users)),
            "members": [{"username": u, "match": match[u][s], "watchlisted": u in who} for u in users],
            "source": "watchlist" if who else "discovery",
            "reasons": reasons,
        })
    return out
