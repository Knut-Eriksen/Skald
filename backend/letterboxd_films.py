"""Letterboxd films: details, similar films, genre charts, where to watch."""
import asyncio
import html
import json
import re
from dataclasses import asdict, dataclass, field

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from . import cache
from .letterboxd import AVAIL_TTL, FILM_TTL, Blocked, NotFound, _parse_grid, fetch


@dataclass
class Film:
    slug: str
    title: str
    year: int | None = None
    tmdb_id: int | None = None
    poster: str | None = None
    backdrop: str | None = None
    synopsis: str = ""
    tagline: str = ""
    directors: list[str] = field(default_factory=list)
    cast: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    themes: list[str] = field(default_factory=list)
    countries: list[str] = field(default_factory=list)
    language: str | None = None
    runtime: int | None = None
    rating: float | None = None
    rating_count: int = 0
    trailer: str | None = None


def _ld_json(doc: HTMLParser) -> dict:
    for s in doc.css('script[type="application/ld+json"]'):
        txt = re.sub(r"/\*.*?\*/", "", s.text(), flags=re.S).strip()
        try:
            return json.loads(txt)
        except json.JSONDecodeError:
            continue
    return {}


def _sluglist_after(doc: HTMLParser, panel: str, heading: str) -> list[str]:
    """Texts of links under an <h3>heading</h3> inside a tab panel."""
    root = doc.css_first(f"#{panel}")
    if not root:
        return []
    out, grab = [], False
    for node in root.iter():
        if node.tag == "h3":
            grab = node.text(strip=True).lower().startswith(heading.lower())
        elif grab and node.tag == "div":
            out = [a.text(strip=True) for a in node.css("a") if "show all" not in a.text(strip=True).lower()]
            break
    return out


def parse_film(slug: str, page: str) -> Film:
    doc = HTMLParser(page)
    ld = _ld_json(doc)
    title_node = doc.css_first("h1.primaryname .name, h1.headline-1")
    title = title_node.text(strip=True) if title_node else ld.get("name", slug)
    year = None
    y = doc.css_first(".releasedate a, .releaseyear a")
    if y and y.text(strip=True).isdigit():
        year = int(y.text(strip=True))
    body = doc.body
    tmdb = body.attributes.get("data-tmdb-id") if body else None
    if not tmdb:
        m = re.search(r'data-tmdb-id="(\d+)"', page)
        tmdb = m.group(1) if m else None
    og = doc.css_first('meta[property="og:image"]')
    backdrop = og.attributes.get("content") if og else None
    # og:image falls back to the poster when a film has no backdrop; posters are portrait crops
    if backdrop and "film-poster" in backdrop:
        backdrop = None
    runtime = None
    if m := re.search(r"PT(?:(\d+)H)?(?:(\d+)M)?", ld.get("duration", "") or ""):
        if m.group(1) or m.group(2):
            runtime = int(m.group(1) or 0) * 60 + int(m.group(2) or 0)
    if runtime is None and (m := re.search(r"(\d+)&nbsp;mins", page)):
        runtime = int(m.group(1))
    agg = ld.get("aggregateRating") or {}
    trailer = None
    t = doc.css_first(".js-watch-panel-trailer a, a.js-video-zoom")
    if t and "youtube" in (t.attributes.get("href") or ""):
        trailer = "https:" + t.attributes["href"] if t.attributes["href"].startswith("//") else t.attributes["href"]
    tagline_node = doc.css_first(".review .tagline, h4.tagline")
    desc_node = doc.css_first(".review .truncate p, .film-text-summary p, div.truncate p")
    synopsis = desc_node.text(strip=True) if desc_node else ld.get("description", "")
    cast = [a.text(strip=True) for a in doc.css("#tab-panel-cast .cast-list a.text-slug")][:8]
    languages = _sluglist_after(doc, "tab-panel-details", "Primary Language") or _sluglist_after(
        doc, "tab-panel-details", "Language"
    )
    return Film(
        slug=slug,
        title=html.unescape(title),
        year=year,
        tmdb_id=int(tmdb) if tmdb else None,
        poster=ld.get("image"),
        backdrop=backdrop,
        synopsis=html.unescape(synopsis or ""),
        tagline=tagline_node.text(strip=True) if tagline_node else "",
        directors=[d["name"] for d in ld.get("director", []) if isinstance(d, dict)],
        cast=cast or [a["name"] for a in ld.get("actor", [])[:8] if isinstance(a, dict)],
        genres=_sluglist_after(doc, "tab-panel-genres", "Genre"),
        themes=_sluglist_after(doc, "tab-panel-genres", "Theme"),
        countries=_sluglist_after(doc, "tab-panel-details", "Countr"),
        language=languages[0] if languages else None,
        runtime=runtime,
        rating=agg.get("ratingValue"),
        rating_count=agg.get("ratingCount") or 0,
        trailer=trailer,
    )


async def film(slug: str) -> Film | None:
    key = f"film:{slug}"
    if hit := cache.get(key, FILM_TTL):
        f = Film(**hit)
    else:
        try:
            f = parse_film(slug, await fetch(f"/film/{slug}/"))
        except (NotFound, Blocked):
            return None
        cache.set(key, asdict(f))
    if f.backdrop:  # Letterboxd's CDN resizes on request; 1200px looks soft full-bleed
        f.backdrop = f.backdrop.replace("-1200-1200-675-675-crop", "-1920-1920-1080-1080-crop")
    return f


async def films(slugs, on_done=None) -> dict[str, Film]:
    async def one(s):
        f = await film(s)
        if on_done:
            on_done()
        return s, f

    return {s: f for s, f in await asyncio.gather(*(one(s) for s in slugs)) if f}


async def similar(slug: str, limit: int = 24) -> list[str]:
    key = f"similar:{slug}"
    if (hit := cache.get(key, FILM_TTL)) is not None:
        return hit[:limit]
    try:
        doc = HTMLParser(await fetch(f"/film/{slug}/similar/"))
    except (NotFound, Blocked):
        return []
    out = [f.slug for f in _parse_grid(doc) if f.slug != slug]
    cache.set(key, out)
    return out[:limit]


async def browse(path: str) -> list[str]:
    """A Letterboxd film browser page, e.g. 'popular/genre/horror/decade/2010s/'."""
    key = f"browse:{path}"
    if (hit := cache.get(key, 7 * 86400)) is not None:
        return hit
    try:
        doc = HTMLParser(await fetch(f"/csi/films/films-browser-list/{path}?esiAllowFilters=true"))
    except (NotFound, Blocked):
        return []
    out = [f.slug for f in _parse_grid(doc)]
    cache.set(key, out)
    return out


async def tmdb_to_slug(tmdb_id: int) -> str | None:
    """Letterboxd redirects /tmdb/<id>/ to the film page."""
    key = f"tmdbslug:{tmdb_id}"
    if (hit := cache.get(key, FILM_TTL)) is not None:
        return hit or None
    try:
        page = await fetch(f"/tmdb/{tmdb_id}/")
    except (NotFound, Blocked):
        cache.set(key, "")
        return None
    m = re.search(r'<meta property="og:url" content="https://letterboxd\.com/film/([^/]+)/"', page)
    slug = m.group(1) if m else ""
    if slug and not cache.get(f"film:{slug}", FILM_TTL):
        cache.set(f"film:{slug}", asdict(parse_film(slug, page)))
    cache.set(key, slug)
    return slug or None


async def availability(slug: str) -> dict:
    """Where to watch (localized by Letterboxd/JustWatch to the server's IP country)."""
    key = f"avail:{slug}"
    if (hit := cache.get(key, AVAIL_TTL)) is not None:
        return hit
    try:
        # nice-to-have: fail fast rather than make the UI wait out Cloudflare backoff
        doc = HTMLParser(await fetch(f"/csi/film/{slug}/availability/?esiAllowUser=true&esiAllowCountry=true", tries=3))
    except (NotFound, Blocked, Exception):
        return {"services": [], "country": None, "unknown": True}
    services, country = [], None
    for p in doc.css("section.services p.service"):
        label = p.css_first("a.label")
        if not label:
            continue
        name = p.css_first(".name")
        loc = p.css_first(".locale")
        img = p.css_first("img")
        kinds = []
        for o in p.css(".options a"):
            cls = o.attributes.get("class", "")
            kind = next((k for k in ("stream", "rent", "buy", "free", "ads") if f"-{k}" in cls), None)
            if kind and kind not in kinds:
                kinds.append(kind)
        country = country or (loc.text(strip=True) if loc else None)
        if not name or not name.text(strip=True) or any(x["name"] == name.text(strip=True) for x in services):
            continue
        services.append(
            {
                "name": name.text(strip=True) if name else "",
                "icon": img.attributes.get("src") if img else None,
                "url": label.attributes.get("href"),
                "kinds": kinds,
            }
        )
    out = {"services": services, "country": country}
    cache.set(key, out)
    return out
