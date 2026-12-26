# Mimir ask box: build plan

**Goal:** build [the approved design](../specs/2026-12-26-mimir-ask-box-design.md): a typed request becomes the candidate list, and the current recommender ranks it.

**Constraints:** no new dependencies; no usernames in the AI request; `recommend.py` stays free of I/O; requests are at most 300 characters; no key means no box.

Each backend task starts with a failing test in `tests/test_mimir.py` (`.venv/bin/python -m tests.test_mimir`).

- [x] **1. AI call and title matching** (`backend/mimir.py`, `Ask` in `backend/pool.py`)
  - `Ask(chosen, similar, max_runtime, year_from, year_to)`
  - `find(title, year) -> slug | None`: same title ignoring case and punctuation, year within 1
  - `resolve(text, pool) -> Ask`: raises `Unavailable` on AI errors, timeouts and unusable replies
  - Title lookup uses `/s/autocompletefilm`. It sometimes returns 403, so retry briefly, and raise `Unavailable` if nothing could be looked up and nothing on the watchlists fits.
- [x] **2. Ranking** (`backend/recommend.py`): `recommend(pool, answers, limit, ask=None)`. Only `ask` films are candidates, limits are hard, fit is 1.0 or 0.25, moods are ignored.
- [x] **3. API** (`backend/engine.py`, `backend/app.py`): `engine.apply_ask(job, text) -> Ask` keeps results per request and forgets failures. `answers.ask` over 300 characters gives 400, `Unavailable` gives 503. The job snapshot gets `mimir: bool`.
- [x] **4. UI** (`Ask.tsx`, `Quiz.tsx`, `Results.tsx`, `Tune.tsx`, `App.tsx`, `api.ts`): shared box, moods and ask clear each other, errors keep the current picks, shortcuts ignore typing.
- [x] **5. Docs** (`docs/GUIDE.md`, `.env.example`).
- [x] **6. Check:** all tests, lint, build, browser on desktop and phone with a stand-in AI, then real requests on the three real accounts once a key is set.
