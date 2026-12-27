# Mimir ask box

Type what you want ("a Christmas movie", "like Train Dreams, but not too sad") instead of picking a mood.
Mimir turns the request into candidate films. Skald's recommender still does the ranking.

## What you see

- **Mood step:** an "Or ask Mimir…" box under the moods. Asking clears the moods, and picking a mood clears the ask. The time question still follows.
- **Results:** the same box at the top, showing the current request. It can be edited or cleared. Clearing it goes back to normal picks.
- **Vibe drawer:** works as before and re-ranks without a new AI call. Picking a mood there also clears the ask.
- The request is not remembered between visits.
- With no API key, neither box is shown.

## Flow

1. The UI sends the request as `answers.ask` to the existing recommend endpoint.
2. Once the group's pool is ready, `backend/mimir.py` makes three calls side by side to `claude-haiku-5-5` with structured JSON output: best-known films, lesser-known ones, and pre-1980 or non-English ones. (One call for 30 films left too few once seen films were removed.) If one or two fail, the rest are used. Each call sends the request text and a numbered list of the pool's watchlist films (title and year). It never sends usernames.
3. The reply contains:
   - `watchlist`: numbers of the watchlist films that fit
   - `suggestions`: up to 40 other films per call (title, year), fewer for narrow requests
   - `named`: films mentioned in the request (title, year)
   - `max_runtime`, `year_from`, `year_to`: each a number or null
4. Suggestions and named films are looked up with Letterboxd's title autocomplete. A match needs the same title, ignoring case and punctuation, and a year within 1. Anything else is dropped. Numbers outside the watchlist are ignored.
5. Each named film adds its Letterboxd similar films, using the existing `similar()`. The named film itself is not a candidate.
6. Film details are fetched and added to the pool.

## Ranking

- Only films from the request are candidates.
- The request's fit takes the place of the mood fit: 1.0 for films the AI chose, 0.25 for films that only came from `similar()`. The similar films haven't been checked against the rest of the request. Similar films on a watchlist that the AI left out are dropped, since it already judged them. (At 0.7 and 0.5, *Manchester by the Sea* could reach the top 10 for "not too sad".)
- `max_runtime`, `year_from` and `year_to` are hard limits. The user's own time answer also applies, so the stricter one wins.
- Everything else is unchanged: seen films, series, quality, group taste, reasons and streaming.

## Caching and limits

- The result is kept on the job by request text (trimmed, lowercase), so re-ranking and repeats don't call the AI again. Failures are not kept.
- Requests are limited to 300 characters, enforced by the backend.
- The AI call times out after 45 seconds. Real calls take 10 to 18.

## Errors

- **AI error, timeout or unusable reply:** the endpoint returns 503 with "Mimir isn't answering. Try again, or pick a mood." On the results page the current picks stay. From the quiz, the user can go back to the moods without reading everyone's films again.
- **No films left:** the existing empty state, with wording that mentions the request.
- **Some lookups fail:** those films are skipped.

## Code

- `backend/mimir.py` (new): the AI call, reply checks and title matching. It uses `curl_cffi`, like `tmdb.py`, so there are no new dependencies.
- `backend/engine.py`: runs a request for a job and keeps the result.
- `backend/recommend.py`: limits candidates to the request and scores the fit. It stays free of I/O.
- `backend/app.py`: checks `ask`, maps errors, and tells the UI whether Mimir is available.
- `frontend/src/Ask.tsx` (new): the shared box, used by `Quiz.tsx` and `Results.tsx`.
- `Quiz.tsx`: keyboard shortcuts ignore typing in a text field.
- `ANTHROPIC_API_KEY` goes in `.env.example` as optional. `docs/GUIDE.md` explains the key and says that the request and watchlist titles are sent to Anthropic.

## Testing

Automated, with a fake AI reply and fake lookups:

- title matching: exact, punctuation, wrong year, no match
- bad watchlist numbers and malformed replies
- only requested films are ranked, and seen films stay out
- runtime and year limits
- AI-chosen films beat similar-only films when all else is equal
- a repeated request makes no new AI calls, and a failure can be retried
- no usernames in the AI request

By hand, with a real key: "Christmas movie" and "like Train Dreams, but not too sad" on the three real accounts, alone and as a group, plus the UI on desktop and phone.

## Left out

Chat history, follow-ups that remember the last request, and AI-written reasons.
