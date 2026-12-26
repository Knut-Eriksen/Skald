"""What there is to pick from: each person's favourites (seeds) and the films worth considering."""
import statistics
from collections import defaultdict
from dataclasses import dataclass, field

from .letterboxd import UserData
from .letterboxd_films import Film
from .moods import _clamp


@dataclass
class Seed:
    slug: str
    weight: float  # negative = disliked
    rating: int | None


def rating_scale(u: UserData) -> tuple[float, float]:
    """A user's own mean and spread: 3.5★ is a rave from a harsh rater and a shrug from a generous one."""
    rs = [f.rating for f in u.watched if f.rating]
    if len(rs) < 20:
        return 6.0, 2.0
    return statistics.mean(rs), max(statistics.pstdev(rs), 1.0)


def pick_seeds(u: UserData, n_pos: int = 40, n_neg: int = 20) -> list[Seed]:
    """The films that best describe a user's taste, judged against their own rating habits, recent first.
    Letterboxd likes are ignored on purpose."""
    total = max(len(u.watched), 1)
    mean, sd = rating_scale(u)
    scored, neg = [], []
    for i, f in enumerate(u.watched):
        recency = 1 - i / total
        r = f.rating
        if r is None:
            continue
        z = (r - mean) / sd
        if z <= -1.0 or r <= 3:
            neg.append(Seed(f.slug, -_clamp(0.3 * -z, 0.3, 0.9), r))
        elif z >= 0.6 and r >= 6:
            scored.append((z + recency, Seed(f.slug, _clamp(0.5 + 0.25 * z, 0.5, 1.2), r)))
    scored.sort(key=lambda x: -x[0])
    pos = [s for _, s in scored[:n_pos]]
    if len(pos) < 15:  # sparse profile: lean on what they watched recently, unless they rated it below par
        have = {s.slug for s in pos} | {s.slug for s in neg}
        pos += [Seed(f.slug, 0.4, f.rating) for f in u.watched
                if f.slug not in have and (f.rating is None or f.rating >= mean)][: 25 - len(pos)]
    return pos + neg[:n_neg]


def is_series(f: Film) -> bool:
    """Miniseries: Letterboxd lists them as films but TMDB has no movie id."""
    return bool(f.runtime and (f.runtime > 240 or (f.tmdb_id is None and f.runtime > 150)))


def discovery_seeds(seeds: dict[str, list[Seed]], films: dict[str, Film], per_user: int = 16) -> list[tuple[str, str]]:
    """(user, seed) pairs to follow into 'similar films'. Favourites several members share go first, credited to
    each of them, so a group's new finds grow out of common ground instead of one person's corner."""
    ok = {u: [s.slug for s in ss if s.weight > 0 and s.slug in films and not is_series(films[s.slug])]
          for u, ss in seeds.items()}
    lovers = defaultdict(list)
    for u, slugs in ok.items():
        for s in slugs:
            lovers[s].append(u)
    shared = [s for s in lovers if len(lovers[s]) > 1][:24] if len(seeds) > 1 else []
    pairs = [(u, s) for s in shared for u in lovers[s]]
    for u, slugs in ok.items():
        pairs += [(u, s) for s in slugs if s not in shared][:per_user]
    return pairs


@dataclass
class Pool:
    """Everything gathered for a group, independent of the vibe answers."""
    users: list[UserData]
    films: dict[str, Film]
    seeds: dict[str, list[Seed]]                        # username -> seeds
    watchlisted: dict[str, set[str]]                    # slug -> usernames
    discovered: dict[str, list[tuple[str, str]]] = field(default_factory=dict)  # slug -> [(username, seed slug)]
    watched_any: set[str] = field(default_factory=set)
    vibe_found: dict[str, set[str]] = field(default_factory=dict)  # mood -> slugs from genre browsing


@dataclass
class Ask:
    """What a typed request came down to: the only films to consider, and its hard limits."""
    chosen: set[str] = field(default_factory=set)   # slugs the AI picked for the request
    similar: set[str] = field(default_factory=set)  # slugs close to a film it names, unchecked against the rest of it
    max_runtime: int | None = None
    year_from: int | None = None
    year_to: int | None = None


def watchlist_candidates(users: list[UserData], cap: int = 400) -> tuple[dict[str, set[str]], list[str]]:
    """slug -> who watchlisted it, plus a capped fetch order (shared first, then round-robin)."""
    watched = {f.slug for u in users for f in u.watched}
    who = defaultdict(set)
    for u in users:
        for s in u.watchlist:
            if s not in watched:
                who[s].add(u.profile.username)
    order, seen = [], set()
    for s in sorted((s for s in who if len(who[s]) > 1), key=lambda s: -len(who[s])):
        order.append(s)
        seen.add(s)
    queues = [[s for s in u.watchlist if s in who and s not in seen] for u in users]
    i = 0
    while any(queues) and len(order) < cap:
        q = queues[i % len(queues)]
        if q:
            s = q.pop(0)
            if s not in seen:
                seen.add(s)
                order.append(s)
        i += 1
    return dict(who), order[:cap]


def discovery_candidates(similar: dict[tuple[str, str], list[str]], watched: set[str], cap: int = 300):
    """similar[(username, seed)] -> slugs. Rank by how many seeds (and people) point at a film."""
    hits = defaultdict(list)
    for (user, seed), slugs in similar.items():
        for rank, s in enumerate(slugs):
            if s not in watched:
                hits[s].append((user, seed, rank))

    def strength(s):
        h = hits[s]
        return len({u for u, _, _ in h}) * 3 + sum(1 / (1 + r / 6) for _, _, r in h)

    ranked = sorted(hits, key=lambda s: -strength(s))[:cap]
    return {s: [(u, seed) for u, seed, _ in hits[s]] for s in ranked}
