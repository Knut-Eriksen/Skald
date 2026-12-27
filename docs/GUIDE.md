# Guide

## How it works

1. **Read.** As soon as you press Continue, the backend starts reading every member's diary (ratings), likes and watchlist straight from Letterboxd while you answer the questions.
2. **Learn taste.** Ratings are read against each person's own habits: 3.5★ from a generous rater is a shrug, from a harsh one it's a rave. Each person's standout favourites (recent first) and their real letdowns build a weighted profile of genres, Letterboxd themes, directors, cast, countries and decades. The profile is *centred* on what a typical film has, so "English-language drama" doesn't count as taste just because most films are one, and what's left is the real signal (Villeneuve, anime, war epics).
3. **Gather candidates.**
   - *Watchlists:* everything on anyone's watchlist that nobody has seen. Films on several watchlists come first.
   - *New finds:* Letterboxd's "similar films" for everyone's favourites, starting with the favourites the group *shares*, ranked by how many favourites (and people) point at them. TV series aren't followed. With a TMDB key, TMDB recommendations are added too.
   - *Vibe charts:* once you pick a mood (and era), the matching Letterboxd genre charts are fetched in the background, so "Epic adventure" can surface epics even for a group of drama fans.
   - Other versions of films someone has seen (a TV remake, a re-cut) are left out.
4. **Score.** Every film gets a closeness score per person on one shared scale (1 = as strong a fit as their best options tonight). A film on your own watchlist counts as at least halfway there, since you saved it for a reason. Group taste is half the average and half the *least* happy member, so nobody gets stuck with something they'd sit through politely. Then: Letterboxd rating (saturating at 4.0, because past that "for us" beats "acclaimed"), watchlist overlap, a steep mood fit (a mood is a request, not a nudge), and crowd-pleaser vs hidden-gem fit. Runtime, era, subtitles and animation filter the list, and a director-diversity pass stops one filmmaker from taking over.
   If you ask Mimir instead of picking a mood, Claude Haiku turns your words into films: the ones on your watchlists that fit, plus a long list of others (famous, lesser-known, and older or non-English, asked for side by side), looked up on Letterboxd. Narrow requests give short lists. If you name a film, its "similar films" join in at a lower weight. Only those are ranked, the same way as above.
5. **Explain.** Every pick says *why*, in first names: who has it on their watchlist, which loved film it connects to ("From Park Chan-wook, director of Oldboy"), and which theme matches the mood. Weak links (a voice role, a TV episode, two vague shared themes) are left out instead of padded in.

Results come with the trailer, streaming/rent options for your country (via Letterboxd/JustWatch), a per-person match score, an **Adjust the vibe** drawer that re-ranks instantly, and a **Streaming now** filter that hides anything you'd have to rent.

## Notes

- Profiles must be public. Private watchlists are simply skipped.
- Everything is cached in `cache.sqlite3` (user data for 6 h, film details for 30 days), so the second run for the same group is instant. Delete the file to start fresh.
- First run for a big profile (3–5k films) takes ~20–40 s, mostly hidden behind the questions.
- Keyboard: `1`–`9`/`0` pick answers, `Enter` next, `←` back; on results `T` plays the trailer, `N` skips.
- It reads public Letterboxd pages, for personal use. Be gentle: requests are limited and cached.

## Settings

All are optional.

- **TMDB key:** copy `.env.example` to `.env` and add a free [TMDB](https://www.themoviedb.org/settings/api) key to get more new finds.
- **Ask Mimir:** add an [Anthropic API key](https://platform.claude.com/keys/api-keys) to `.env` as `ANTHROPIC_API_KEY`, and restart. You can then type a request ("a Christmas movie", "like Train Dreams, but not too sad") instead of picking a mood. Use a key scoped to one workspace, with a low spending limit. Your request and the titles on your watchlists are sent to Anthropic. Usernames are not. Without a key, the box is hidden.
- **Port:** `PORT=9000 python3 run.py` uses another port than 8000.

## Docker

```bash
docker compose up -d --build
```

Opens on http://localhost:9000. The cache is kept in the `skald-data` volume.

## Development

Run `python3 run.py` once first, so everything is installed.

```bash
.venv/bin/python -m uvicorn backend.app:app --reload   # API on :8000
cd frontend && npm run dev                             # UI on :5173, in a second terminal
.venv/bin/python -m tests.test_recommend               # tests, from the project folder
.venv/bin/python -m tests.test_mimir                   # tests for Mimir, no key needed
node docs/screenshots.mjs http://localhost:8000        # retake the screenshots (needs Playwright and Chrome)
```

## Code

```
backend/
  app.py               web server: the API, and serves the built UI
  engine.py            gathers a group's data in the background
  letterboxd.py        reads profiles, ratings and watchlists
  letterboxd_films.py  reads film pages, similar films, charts and where to watch
  tmdb.py              optional extra finds from TMDB
  mimir.py             optional: turns a typed request into films to rank
  cache.py             small sqlite cache
  pool.py              the films worth considering
  taste.py             what each person likes
  moods.py             the moods, and how well a film fits one
  recommend.py         scores and ranks the films
  reasons.py           the "because you liked X" texts
frontend/              the UI (Vite, React, TypeScript)
tests/                 tests for the recommender
run.py                 installs, builds and starts everything
```
