"""Letterboxd scraping: fetching pages, profiles and user lists. Films are in letterboxd_films.py.

Plain HTTP (no browser). curl_cffi impersonates Chrome's TLS fingerprint, which
gets through Cloudflare where `requests` gets a "Just a moment..." page.
"""
import asyncio
import html
import logging
import re
from dataclasses import dataclass, asdict

from curl_cffi.requests import AsyncSession
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from . import cache

log = logging.getLogger("skald")
BASE = "https://letterboxd.com"
CONCURRENCY = 8  # ponytail: global limiter; per-host politeness tuning if Letterboxd starts throttling
MAX_LIST_PAGES = 80  # ~5.7k films; anyone bigger gets truncated

USER_TTL = 6 * 3600
FILM_TTL = 30 * 86400
AVAIL_TTL = 86400

_sem = asyncio.Semaphore(CONCURRENCY)
_session: AsyncSession | None = None


class NotFound(Exception):
    pass


class Blocked(Exception):
    pass


def _s() -> AsyncSession:
    global _session
    if _session is None:
        _session = AsyncSession(impersonate="chrome", timeout=25)
    return _session


async def fetch(path: str, tries: int = 5) -> str:
    """GET a Letterboxd path with retries. Raises NotFound on 404."""
    url = path if path.startswith("http") else BASE + path
    delay = 1.0 if tries > 2 else 0.4
    for attempt in range(tries):
        async with _sem:
            try:
                r = await _s().get(url, allow_redirects=True)
            except Exception as e:
                log.info("fetch %s failed: %r", url, e)
                if attempt == tries - 1:
                    raise
                await asyncio.sleep(delay)
                delay *= 2
                continue
        if r.status_code == 404:
            raise NotFound(url)
        if r.status_code == 200 and "<title>Just a moment" not in r.text[:3000]:
            return r.text
        # 403 challenge / 429 / 5xx: back off and retry
        log.info("fetch %s -> %s", url, r.status_code)
        await asyncio.sleep(delay)
        delay *= 2
    raise Blocked(f"Letterboxd refused {url} (status {r.status_code})")


# ---------------------------------------------------------------- user data


@dataclass
class ListFilm:
    slug: str
    name: str
    rating: int | None = None  # half-stars 1..10


@dataclass
class Profile:
    username: str
    display_name: str
    avatar: str | None
    films_count: int


def _parse_grid(doc: HTMLParser) -> list[ListFilm]:
    out = []
    for li in doc.css("li.griditem, li.posteritem, li.poster-container"):
        node = li.css_first("[data-item-slug]") or li.css_first("[data-film-slug]")
        if not node:
            continue
        a = node.attributes
        slug = a.get("data-item-slug") or a.get("data-film-slug")
        name = html.unescape(a.get("data-item-name") or a.get("data-film-name") or slug)
        rating = None
        r = li.css_first(".rating")
        if r:
            m = re.search(r"rated-(\d+)", r.attributes.get("class", ""))
            if m:
                rating = int(m.group(1))
        out.append(ListFilm(slug, name, rating))
    return out


def _last_page(doc: HTMLParser) -> int:
    pages = [int(a.text(strip=True)) for a in doc.css(".paginate-page a") if a.text(strip=True).isdigit()]
    return max(pages, default=1)


async def _list_pages(path: str, progress=None) -> list[ListFilm]:
    """All films in a paginated grid (films/, likes/films/, watchlist/)."""
    first = HTMLParser(await fetch(path))
    films = _parse_grid(first)
    last = min(_last_page(first), MAX_LIST_PAGES)
    if last > 1:
        done = 1

        async def page(n):
            nonlocal done
            p = _parse_grid(HTMLParser(await fetch(f"{path}page/{n}/")))
            done += 1
            if progress:
                progress(done, last)
            return p

        for p in await asyncio.gather(*(page(n) for n in range(2, last + 1))):
            films.extend(p)
    # dedupe, keep order (page shifts during scraping can duplicate)
    seen, out = set(), []
    for f in films:
        if f.slug not in seen:
            seen.add(f.slug)
            out.append(f)
    return out


def _num(s: str) -> int:
    return int(re.sub(r"[^\d]", "", s) or 0)


async def profile(username: str) -> Profile:
    key = f"profile:{username.lower()}"
    if hit := cache.get(key, USER_TTL):
        return Profile(**hit)
    doc = HTMLParser(await fetch(f"/{username}/"))
    if "profile" not in (doc.css_first("title").text() if doc.css_first("title") else "").lower():
        raise NotFound(username)
    name_node = doc.css_first(".person-display-name .displayname .label, .person-display-name .displayname")
    display = name_node.text(strip=True) if name_node else username
    img = doc.css_first(".profile-avatar img, .avatar.-a110 img, .avatar.-large img")
    avatar = img.attributes.get("src") if img else None
    if avatar and "static/img/" in avatar:  # default silhouette
        avatar = None
    films_count = 0
    for h in doc.css(".profile-statistic"):
        d = h.css_first(".definition")
        v = h.css_first(".value")
        if d and v and d.text(strip=True).lower() == "films":
            films_count = _num(v.text())
    p = Profile(username=username.lower(), display_name=display or username, avatar=avatar, films_count=films_count)
    cache.set(key, asdict(p))
    return p


@dataclass
class UserData:
    profile: Profile
    watched: list[ListFilm]
    liked: list[str]
    watchlist: list[str]


async def user_data(username: str, progress=None) -> UserData:
    """Everything we need about one user. progress(msg) gets human-readable updates."""
    u = username.lower()
    prof = await profile(u)
    key = f"userdata:{u}"
    if hit := cache.get(key, USER_TTL):
        return UserData(prof, [ListFilm(**f) for f in hit["watched"]], hit["liked"], hit["watchlist"])

    def p(label):
        return (lambda d, t: progress(f"Reading {prof.display_name}'s {label} · page {d} of {t}")) if progress else None

    if progress:
        progress(f"Reading {prof.display_name}'s {prof.films_count:,} films")
    watched, liked, watchlist = await asyncio.gather(
        _list_pages(f"/{u}/films/", p("diary")),
        _list_pages(f"/{u}/likes/films/", p("likes")),
        _list_pages(f"/{u}/watchlist/", p("watchlist")),
    )
    data = UserData(prof, watched, [f.slug for f in liked], [f.slug for f in watchlist])
    cache.set(key, {"watched": [asdict(f) for f in watched], "liked": data.liked, "watchlist": data.watchlist})
    return data
