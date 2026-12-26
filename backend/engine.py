"""Gathers a group's data in the background (while they answer the vibe questions)."""
import asyncio
import time
import uuid
from dataclasses import dataclass, field

VIBE_POOL = 300  # films per (mood, era) pulled from Letterboxd's genre charts
CHART_PAGES = 4  # 72 films a page; ponytail: first run of a mood takes ~30s more, cached for 30 days after

from . import letterboxd as lb, letterboxd_films as lbf, mimir, moods as md, pool as pl, tmdb

SEEDS_FOR_SIMILAR = 16  # per user


@dataclass
class Job:
    id: str
    usernames: list[str]
    stage: str = "starting"
    message: str = "Warming up the projector"
    progress: float = 0.0
    error: str | None = None
    pool: pl.Pool | None = None
    created: float = field(default_factory=time.time)
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None
    vibe_tasks: dict[tuple[str, str], asyncio.Task] = field(default_factory=dict)
    asks: dict[str, asyncio.Task] = field(default_factory=dict)  # request -> what Mimir made of it

    def update(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.changed.set()

    def snapshot(self):
        return {"id": self.id, "stage": self.stage, "message": self.message,
                "progress": round(self.progress, 3), "error": self.error, "ready": self.pool is not None,
                "mimir": bool(mimir.KEY)}


jobs: dict[str, Job] = {}


def start(usernames: list[str]) -> Job:
    key = ",".join(sorted(u.lower() for u in usernames))
    for j in jobs.values():  # reuse a running/finished job for the same group
        if ",".join(sorted(j.usernames)) == key and not j.error and time.time() - j.created < 3600:
            return j
    for old in [k for k, v in jobs.items() if time.time() - v.created > 3 * 3600]:
        jobs.pop(old)
    j = Job(id=uuid.uuid4().hex[:12], usernames=[u.lower() for u in usernames])
    jobs[j.id] = j
    j.task = asyncio.create_task(_run(j))
    return j


async def _run(j: Job):
    try:
        j.pool = await gather(j)
        j.update(stage="ready", message="Ready", progress=1.0)
    except lb.NotFound as e:
        j.update(stage="error", error=f"Couldn't find {e}")
    except lb.Blocked:
        j.update(stage="error", error="Letterboxd is rate-limiting us. Give it a minute and try again.")
    except Exception as e:  # surface anything else to the UI instead of hanging
        j.update(stage="error", error=f"Something went wrong: {e}")
        raise


async def gather(j: Job) -> pl.Pool:
    # 1. lists (0 -> 35%)
    msgs = {}

    def on_user(u):
        def cb(msg):
            msgs[u] = msg
            j.update(stage="lists", message=msg)
        return cb

    users = await asyncio.gather(*(lb.user_data(u, on_user(u)) for u in j.usernames))
    j.update(stage="taste", message="Learning what everyone loves", progress=0.35)

    # 2. seeds + similar films (35 -> 55%)
    seeds = {u.profile.username: pl.pick_seeds(u) for u in users}
    watched = {f.slug for u in users for f in u.watched}
    seed_slugs = {s.slug for ss in seeds.values() for s in ss}
    total, done = len(seed_slugs), 0

    def tick(lo, hi, label):
        def cb():
            nonlocal done
            done += 1
            j.update(progress=lo + (hi - lo) * done / max(total, 1), message=label)
        return cb

    films = await lbf.films(seed_slugs, tick(0.35, 0.5, "Studying everyone's favourites"))

    pairs = pl.discovery_seeds(seeds, films, SEEDS_FOR_SIMILAR)
    j.update(stage="discover", message="Following the threads between films", progress=0.5)
    slugs = list(dict.fromkeys(s for _, s in pairs))  # a shared favourite is looked up once
    sim = dict(zip(slugs, await asyncio.gather(*(lbf.similar(s, 20) for s in slugs))))
    similar = {(u, s): sim[s] for u, s in pairs}

    if tmdb.KEY:
        tm_pairs = [(u, s) for u, s in pairs if films.get(s) and films[s].tmdb_id][:30]
        recs = await asyncio.gather(*(tmdb.recommendations(films[s].tmdb_id) for _, s in tm_pairs))
        ids = {i for r in recs for i in r}
        slug_of = dict(zip(ids, await asyncio.gather(*(lbf.tmdb_to_slug(i) for i in ids))))
        for (u, s), r in zip(tm_pairs, recs):
            extra = [slug_of[i] for i in r if slug_of.get(i)]
            similar[(u, s)] = similar.get((u, s), []) + [x for x in extra if x not in similar.get((u, s), [])]

    discovered = pl.discovery_candidates(similar, watched)
    watchlisted, wl_order = pl.watchlist_candidates(users)
    j.update(progress=0.55)

    # 3. candidate details (55 -> 100%)
    need = [s for s in dict.fromkeys(wl_order + list(discovered)) if s not in films]
    total, done = len(need), 0
    films.update(await lbf.films(need, tick(0.55, 0.99, "Pulling posters off the shelf")))
    watchlisted = {s: who for s, who in watchlisted.items() if s in films}

    return pl.Pool(users=list(users), films=films, seeds=seeds, watchlisted=watchlisted,
                   discovered=discovered, watched_any=watched)


def prefetch_vibe(j: Job, moods: list[str], era: str) -> list[asyncio.Task]:
    """Start (or reuse) background fetches of genre charts for the chosen moods. Cheap to call repeatedly."""
    tasks = []
    for m in moods:
        if m not in md.MOODS:
            continue
        key = (m, era if era in md.ERA_DECADES else "any")
        if key not in j.vibe_tasks:
            j.vibe_tasks[key] = asyncio.create_task(_vibe(j, *key))
        tasks.append(j.vibe_tasks[key])
    return tasks


async def _vibe(j: Job, mood: str, era: str) -> tuple[str, list[str]]:
    try:
        return await _vibe_inner(mood, era)
    except Exception:  # charts are a bonus; never break recommendations over them
        j.vibe_tasks.pop((mood, era), None)  # let a later call retry
        return mood, []


async def _vibe_inner(mood: str, era: str) -> tuple[str, list[str]]:
    paths = []
    for g in md.MOOD_BROWSE[mood]:
        if era == "any":
            paths += [f"popular/genre/{g}/"] + [f"popular/genre/{g}/page/{n}/" for n in range(2, CHART_PAGES + 1)]
        else:
            paths += [f"popular/genre/{g}/decade/{d}/" + (f"page/{n}/" if n > 1 else "")
                      for d in md.ERA_DECADES[era] for n in (1, 2)]
    lists = await asyncio.gather(*(lbf.browse(p) for p in paths))
    slugs, seen = [], set()
    for row in zip(*lists):  # interleave so every list gets represented
        for s in row:
            if s not in seen:
                seen.add(s)
                slugs.append(s)
    slugs = slugs[:VIBE_POOL]
    await lbf.films(slugs)  # warm the cache; the pool merges them once both are ready
    return mood, slugs


async def apply_vibe(j: Job, answers: dict) -> None:
    """Wait for this vibe's charts and merge them into the pool."""
    tasks = prefetch_vibe(j, answers.get("moods") or [], answers.get("era") or "any")
    if not tasks or j.pool is None:
        return
    for mood, slugs in await asyncio.gather(*tasks, return_exceptions=False):
        missing = [s for s in slugs if s not in j.pool.films]
        j.pool.films.update(await lbf.films(missing))
        j.pool.vibe_found.setdefault(mood, set()).update(s for s in slugs if s in j.pool.films)


async def apply_ask(j: Job, text: str) -> pl.Ask:
    """What Mimir makes of a request. Remembered, so re-ranking doesn't ask again; failures are forgotten."""
    key = " ".join(text.lower().split())
    if key not in j.asks:
        j.asks[key] = asyncio.create_task(mimir.resolve(text, j.pool))
    task = j.asks[key]
    try:
        return await task
    except Exception:
        if j.asks.get(key) is task:
            j.asks.pop(key)
        raise
