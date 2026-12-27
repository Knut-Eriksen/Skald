"""Mimir: turns a typed request ("a Christmas movie") into films for the recommender to rank. Optional: needs a key."""
import asyncio
import json
import logging
import os
from urllib.parse import quote

from curl_cffi.requests import AsyncSession

from . import cache, letterboxd as lb, letterboxd_films as lbf
from .letterboxd_films import Film
from .pool import Ask, Pool

log = logging.getLogger("skald")
KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
MODEL = "claude-haiku-5-5"
MAX_CHARS = 300

SYSTEM = """You help a group of friends find a film. You get their request and a numbered list of films on their \
watchlists. Another program ranks what you return by their taste, so your job is only to find films that truly fit.

- watchlist: the numbers of the listed films that fit the request. Leave out weak fits. It can be empty.
- suggestions: feature films that are not on the list and fit the request, best fits first. Stay within the part you \
are asked to cover. Every film must meet every part of the request: country, genre, period, tone, all of it. They want a \
long list, so for a broad request ("a Christmas movie", "something funny", "like" a film they name) give 40. For a specific one \
("Korean revenge thriller") give every real match you know, even if that is only a few, and never fill up with near misses. Only films you \
are sure exist. No TV series.
- named: films the request mentions by name, for example the X in "something like X". Never suggest these.
- max_runtime (minutes), year_from, year_to: only if the request sets such a limit, otherwise null.

Give each film's original release year, and its title as Letterboxd writes it in English. Respect every part of the \
request: "like X but not too sad" rules out sad films. If the request isn't about finding a film, return empty lists."""


# Asked side by side: three lists take no longer than one, and together they make a long one
ANGLES = ["the best-known films that fit",
          "lesser-known films that fit: cult favourites, indies and hidden gems, not the obvious ones",
          "films that fit and are either from before 1980 or not in English"]


def _obj(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_FILMS = {"type": "array", "items": _obj(title={"type": "string"}, year={"type": ["integer", "null"]})}
_LIMIT = {"type": ["integer", "null"]}
SCHEMA = _obj(watchlist={"type": "array", "items": {"type": "integer"}}, suggestions=_FILMS, named=_FILMS,
              max_runtime=_LIMIT, year_from=_LIMIT, year_to=_LIMIT)


class Unavailable(Exception):
    pass


def request(text: str, watchlist: list[Film], angle: str) -> dict:
    films = "\n".join(f"{i}. {f.title} ({f.year or 'year unknown'})" for i, f in enumerate(watchlist, 1))
    return {
        "model": MODEL,
        "max_tokens": 8000,
        "system": SYSTEM,
        "messages": [{"role": "user", "content": f"<watchlist>\n{films}\n</watchlist>\n\n"
                      f"<request>\n{text}\n</request>\n\nFor suggestions, cover only this part: {angle}."}],
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
    }


def parse(message: dict) -> dict:
    """The reply as a dict we can trust the shape of."""
    try:
        if message["stop_reason"] != "end_turn":
            raise ValueError(f"stopped early: {message['stop_reason']}")
        r = json.loads(next(b["text"] for b in message["content"] if b["type"] == "text"))
        number = lambda x: x is None or type(x) is int
        ok = (all(type(i) is int for i in r["watchlist"])
              and all(isinstance(f["title"], str) and number(f["year"]) for f in r["suggestions"] + r["named"])
              and all(number(r[k]) for k in ("max_runtime", "year_from", "year_to")))
        if not ok:
            raise ValueError("wrong types")
        return r
    except (KeyError, TypeError, ValueError, StopIteration) as e:
        raise Unavailable(f"unusable reply: {e!r}") from e


async def _call(text: str, watchlist: list[Film], angle: str) -> dict:
    try:
        async with AsyncSession(timeout=45) as s:  # 10-18 s is normal; no thinking takes 5 but picks badly
            r = await s.post("https://api.anthropic.com/v1/messages", json=request(text, watchlist, angle),
                             headers={"x-api-key": KEY, "anthropic-version": "2026-10-21"})
        if r.status_code != 200:
            raise Unavailable(f"HTTP {r.status_code}: {r.text[:300]}")
        return parse(r.json())
    except Unavailable:
        raise
    except Exception as e:  # timeouts, connection errors, a body that isn't JSON
        raise Unavailable(repr(e)) from e


async def _search(title: str) -> list[dict]:
    """Letterboxd's title autocomplete."""
    key = f"search:{title.lower()}"
    if (hit := cache.get(key, 7 * 86400)) is not None:
        return hit
    data = json.loads(await lb.fetch(f"/s/autocompletefilm?q={quote(title, safe='')}&limit=10", tries=3))["data"]
    out = [{k: f.get(k) for k in ("name", "releaseYear", "slug")} for f in data]
    cache.set(key, out)
    return out


def _plain(title: str) -> str:
    return "".join(c for c in title.casefold().replace("&", "and") if c.isalnum())


async def find(title: str, year: int | None) -> str | None:
    """The Letterboxd slug for a film, or None unless title and year both match."""
    if not _plain(title):
        return None
    hits = [f for f in await _search(title) if f["slug"] and _plain(f["name"] or "") == _plain(title)]
    if year is None:
        return hits[0]["slug"] if hits else None  # Letterboxd puts the best-known one first
    hits = [f for f in hits if f["releaseYear"] and abs(f["releaseYear"] - year) <= 1]
    return min(hits, key=lambda f: abs(f["releaseYear"] - year))["slug"] if hits else None


async def _answer(text: str, angle: str, listed: list[str], pool: Pool) -> tuple[dict, list]:
    """One AI list, with its films already looked up and in the pool: (reply, slug / None / error per film)."""
    r = await _call(text, [pool.films[s] for s in listed], angle)

    async def add(f: dict) -> str | None:
        slug = await find(f["title"], f["year"])
        if slug and slug not in pool.films:
            pool.films.update(await lbf.films([slug]))
        return slug

    return r, await asyncio.gather(*(add(f) for f in r["suggestions"][:50]), return_exceptions=True)


async def resolve(text: str, pool: Pool) -> Ask:
    """Ask the AI, look its films up on Letterboxd and add them to the pool."""
    listed = [s for s in pool.watchlisted if s in pool.films]
    answers = await asyncio.gather(*(_answer(text, a, listed, pool) for a in ANGLES), return_exceptions=True)
    good = [x for x in answers if not isinstance(x, BaseException)]
    if len(good) < len(answers):
        why = next(x for x in answers if isinstance(x, BaseException))
        if not good:
            raise why
        log.warning("Mimir: %d of %d answers failed: %s", len(answers) - len(good), len(answers), why)
    r = good[0][0]  # they all read the same request, so one reply settles the watchlist, limits and named films
    named = await asyncio.gather(*(find(f["title"], f["year"]) for f in r["named"][:3]), return_exceptions=True)
    found = [x for _, slugs in good for x in slugs]
    failed = [x for x in [*found, *named] if isinstance(x, BaseException)]
    named = {s for s in named if isinstance(s, str)}
    chosen = {listed[i - 1] for i in r["watchlist"] if 1 <= i <= len(listed)} | {s for s in found if isinstance(s, str)}

    # the AI may not know what's like a recent film; Letterboxd does
    near = await asyncio.gather(*(lbf.similar(s, 20) for s in named), return_exceptions=True)
    similar = {s for row in near if not isinstance(row, BaseException) for s in row}
    chosen -= named
    similar -= named | chosen | set(listed)  # it saw the watchlists: what it left out there doesn't fit

    if failed:
        log.warning("Mimir: %d title lookups failed: %r", len(failed), failed[0])
        if not chosen and not similar:
            raise Unavailable("Letterboxd search failed")
    pool.films.update(await lbf.films([s for s in similar if s not in pool.films]))
    return Ask(chosen, similar, r["max_runtime"], r["year_from"], r["year_to"])
