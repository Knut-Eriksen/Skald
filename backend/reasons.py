"""The words behind a pick: names and "because you loved X" links."""
from .letterboxd import UserData
from .pool import is_series


def _first_names(users: dict[str, UserData]) -> dict[str, str]:
    """'Knut Flom Eriksen' -> 'Knut', like friends say it; full names only if two share a first name."""
    first = {k: (u.profile.display_name or k).split()[0] for k, u in users.items()}
    clash = {n for n in first.values() if list(first.values()).count(n) > 1}
    return {k: users[k].profile.display_name if n in clash else n for k, n in first.items()}


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " & " + names[-1]


def _because(pool, f, s, users, seed_maps, display, solo, used_seeds) -> str | None:
    """Best 'because you loved X' link, preferring the similar-films graph, then shared director/cast/theme."""
    def loved(u, sd):
        who = "you" if solo else display[u]
        if sd.rating:
            verb = f"rated {'★' * (sd.rating // 2)}{'½' if sd.rating % 2 else ''}"
        else:
            verb = "enjoyed"
        return who, verb

    def pick(score, sd):  # spread the credit around instead of citing one favourite all night
        return score - 0.8 * used_seeds[sd.slug]

    links = [(u, seed) for u, seed in pool.discovered.get(s, []) if seed in seed_maps[u] and seed in pool.films]
    if links:
        u, seed = max(links, key=lambda l: pick(seed_maps[l[0]][l[1]].weight, seed_maps[l[0]][l[1]]))
        used_seeds[seed] += 1
        who, verb = loved(u, seed_maps[u][seed])
        return f"Like {pool.films[seed].title}, which {who} {verb}"
    best = None
    for u in users:
        for sd in seed_maps[u].values():
            g = pool.films.get(sd.slug)
            if not g or g.slug == s or (g.runtime and g.runtime < 40) or is_series(g):
                continue  # "director of Love, Death & Robots: Bad Travelling" is true and useless
            shared_d = set(f.directors) & set(g.directors)
            if shared_d:
                cand = (pick(4 + sd.weight, sd), f"From {next(iter(shared_d))}, director of {g.title}", u, sd)
            else:
                # leads in both, or it's "Stars John Lithgow, from Shrek"
                voiced = "Animation" in f.genres or "Animation" in g.genres  # a voice isn't a face on screen
                shared_c = [] if voiced else [c for c in f.cast[:3] if c in g.cast[:3]]
                # Letterboxd themes are broad ("Powerful stories of heartbreak"), so it takes three plus a genre
                shared_t = set(f.themes) & set(g.themes) if set(f.genres) & set(g.genres) else set()
                if shared_c:
                    cand = (pick(2.5 + sd.weight, sd), f"Stars {shared_c[0]}, from {g.title}", u, sd)
                elif len(shared_t) >= 3 and used_seeds[sd.slug] < 2:  # the third "like Split" in a row is noise
                    cand = (pick(len(shared_t) * 0.4 + sd.weight, sd), f"Same territory as {g.title}", u, sd)
                else:
                    continue
            if best is None or cand[0] > best[0]:
                best = cand
    if not best:
        return None
    _, text, u, sd = best
    used_seeds[sd.slug] += 1
    who, verb = loved(u, sd)
    return f"{text}, which {who} {verb}" if not text.startswith("From") else f"{text} ({who} {verb} it)"
