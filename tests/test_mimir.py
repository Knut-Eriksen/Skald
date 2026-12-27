"""Run: .venv/bin/python -m tests.test_mimir (no network and no key needed)"""
import asyncio
import json
from contextlib import contextmanager

from fastapi import HTTPException

from backend import app, engine, mimir
from backend.letterboxd import Blocked
from backend.pool import Ask
from backend.recommend import recommend
from tests.test_recommend import film, make_pool

SEARCH = {
    "Klaus": [("Klaus", 2011, "klaus-2011"), ("Klaus", 2019, "klaus")],
    "Its a Wonderful Life": [("It's a Wonderful Life", 1946, "its-a-wonderful-life")],
    "Heat": [("Heat", 1995, "heat")],
    "Made Up": [("Something Else", 2001, "something-else")],
}
REPLY = {"watchlist": [], "suggestions": [], "named": [], "max_runtime": None, "year_from": None, "year_to": None}


async def fake_search(title):
    return [{"name": n, "releaseYear": y, "slug": s} for n, y, s in SEARCH.get(title, [])]


async def fake_films(slugs, on_done=None):
    return {s: film(s, ["Comedy"], director=s) for s in slugs}


async def fake_similar(slug, limit=24):
    return ["like-heat", "klaus", "thief"]


@contextmanager
def patched(**kw):
    kw = {"KEY": "test", "_search": fake_search, **kw}
    old = {k: getattr(mimir, k) for k in kw}
    old_films, old_similar = mimir.lbf.films, mimir.lbf.similar
    mimir.lbf.films, mimir.lbf.similar = fake_films, fake_similar
    for k, v in kw.items():
        setattr(mimir, k, v)
    try:
        yield
    finally:
        mimir.lbf.films, mimir.lbf.similar = old_films, old_similar
        for k, v in old.items():
            setattr(mimir, k, v)


def replying(**kw):
    async def call(text, watchlist, angle):
        return {**REPLY, **kw}
    return call


def slugs(picks):
    return [p["film"]["slug"] for p in picks]


def test_title_matching():
    with patched():
        find = lambda t, y: asyncio.run(mimir.find(t, y))
        assert find("Klaus", 2019) == "klaus"
        assert find("Klaus", 2018) == "klaus"  # release years differ by one between sources
        assert find("Klaus", 1990) is None
        assert find("Its a Wonderful Life", 1946) == "its-a-wonderful-life"
        assert find("Made Up", 2001) is None
        assert find("Unknown", 2001) is None


def test_resolve():
    pool = make_pool()
    wl = list(pool.watchlisted)
    with patched(_call=replying(watchlist=[1, 0, 99, -1], suggestions=[{"title": "Klaus", "year": 2019}],
                                named=[{"title": "Heat", "year": 1995}], max_runtime=120)):
        ask = asyncio.run(mimir.resolve("like Heat", pool))
    assert ask.chosen == {wl[0], "klaus"}  # numbers that aren't on the list are ignored
    assert ask.similar == {"like-heat"}  # klaus was chosen, the AI passed over thief, and heat is what they named
    assert ask.max_runtime == 120
    assert "klaus" in pool.films and "like-heat" in pool.films


def test_long_list_from_several_answers():
    async def call(text, watchlist, angle):
        if angle == mimir.ANGLES[0]:
            raise mimir.Unavailable("one of them is down")
        film = ("Klaus", 2019) if angle == mimir.ANGLES[1] else ("Its a Wonderful Life", 1946)
        return {**REPLY, "suggestions": [{"title": film[0], "year": film[1]}]}
    with patched(_call=call):
        ask = asyncio.run(mimir.resolve("Christmas movie", make_pool()))
    assert ask.chosen == {"klaus", "its-a-wonderful-life"}  # merged, and one failure doesn't sink the rest


def test_bad_replies():
    good = json.dumps(REPLY)
    msg = lambda text, stop="end_turn": {"stop_reason": stop, "content": [{"type": "thinking", "thinking": ""},
                                                                          {"type": "text", "text": text}]}
    assert mimir.parse(msg(good)) == REPLY
    for bad in [msg("not json"), msg("[]"), msg("{}"), msg(good, "max_tokens"), {}, {"content": None},
                msg(json.dumps({**REPLY, "suggestions": [{"title": 3, "year": None}]})),
                msg(json.dumps({**REPLY, "max_runtime": "long"}))]:
        try:
            mimir.parse(bad)
        except mimir.Unavailable:
            continue
        raise AssertionError(f"accepted {bad}")


def test_request_has_no_usernames():
    pool = make_pool()
    body = json.dumps(mimir.request("a heist film", [pool.films[s] for s in pool.watchlisted], mimir.ANGLES[0])).lower()
    assert "a heist film" in body and "thief" in body
    assert '"ana' not in body and "bo's" not in body and "username" not in body


def test_lookups_blocked():
    async def blocked(title):
        raise Blocked("403")
    ideas = [{"title": "Klaus", "year": 2019}]
    with patched(_search=blocked, _call=replying(suggestions=ideas)):
        try:
            asyncio.run(mimir.resolve("x", make_pool()))
            raise AssertionError("should be unavailable")
        except mimir.Unavailable:
            pass
    with patched(_search=blocked, _call=replying(suggestions=ideas, watchlist=[1])):
        assert len(asyncio.run(mimir.resolve("x", make_pool())).chosen) == 1  # still have a watchlist film


def test_ranking():
    pool = make_pool()
    ask = Ask(chosen={"thief", "heat", "long-epic"}, similar={"violent"})
    assert set(slugs(recommend(pool, {}, ask=ask))) == {"thief", "long-epic", "violent"}  # heat has been seen
    # a leftover mood doesn't matter once there's a request
    assert set(slugs(recommend(pool, {"moods": ["cozy"]}, ask=ask))) == {"thief", "long-epic", "violent"}
    ask.max_runtime = 120
    assert set(slugs(recommend(pool, {}, ask=ask))) == {"thief", "violent"}
    pool.films["thief"].year = 1981
    ask.year_from, ask.year_to = 1980, 1989
    assert slugs(recommend(pool, {}, ask=ask)) == ["thief"]
    assert recommend(pool, {}, ask=Ask()) == []

    pool = make_pool()  # two films alike in every way: the one Mimir chose goes first
    for s in ("aa", "zz"):
        pool.films[s] = film(s, ["Drama"], director=s)
    assert slugs(recommend(pool, {}, ask=Ask(chosen={"zz"}, similar={"aa"}))) == ["zz", "aa"]
    assert slugs(recommend(pool, {}, ask=Ask(chosen={"aa"}, similar={"zz"}))) == ["aa", "zz"]


def test_api():
    calls = []

    n = len(mimir.ANGLES)

    async def flaky(text, watchlist, angle):
        calls.append(text)
        if len(calls) <= n:
            raise mimir.Unavailable("down")
        return {**REPLY, "suggestions": [{"title": "Klaus", "year": 2019}]}

    async def post(ask, **kw):
        try:
            r = await app.recommend("t", app.RecommendBody(answers={"ask": ask, **kw}))
            return 200, slugs(r["picks"])
        except HTTPException as e:
            return e.status_code, e.detail

    async def go():
        status, detail = await post("Christmas movie")
        assert status == 503 and "Mimir" in detail
        assert await post("Christmas movie") == (200, ["klaus"])  # a failure isn't remembered
        assert (await post(" christmas  MOVIE ", fame="gem"))[0] == 200
        assert len(calls) == 2 * n  # re-ranking the same request is free
        assert (await post("x" * 301))[0] == 400
        assert (await post(["not text"]))[0] == 400
        status, picks = await post("   ")  # blank = no request
        assert status == 200 and "thief" in picks
        assert len(calls) == 2 * n
        mimir.KEY = ""
        assert (await post("something"))[0] == 503
        assert engine.jobs["t"].snapshot()["mimir"] is False

    engine.jobs["t"] = engine.Job(id="t", usernames=["ana", "bo"], pool=make_pool())
    try:
        with patched(_call=flaky):
            asyncio.run(go())
    finally:
        engine.jobs.pop("t")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
