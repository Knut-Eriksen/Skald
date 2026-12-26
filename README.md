# Skald

Skald helps you pick a film to watch, alone or with friends. Add your Letterboxd usernames, choose a mood, and it suggests films from your watchlists and ratings.

![Skald results: tonight's pick for three friends, with the reasons and each person's match](docs/screenshots/results.jpg)

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/landing.jpg" alt="Add everyone's Letterboxd username"></td>
    <td width="50%"><img src="docs/screenshots/quiz.jpg" alt="Pick a mood while Skald reads everyone's films"></td>
  </tr>
  <tr>
    <td align="center"><sub>Add everyone's Letterboxd username</sub></td>
    <td align="center"><sub>Pick a mood while it reads everyone's films</sub></td>
  </tr>
</table>

<p align="center"><img src="docs/screenshots/results-mobile.jpg" alt="Results on a phone" width="300"></p>

## Run it

You need Python 3.11+ and Node.js 22.12+.

```bash
git clone https://github.com/Knut-Eriksen/Skald.git
cd Skald
python3 run.py
```

The first run installs what it needs. Then it opens http://localhost:8000.

The Letterboxd profiles must be public. You don't need any keys or settings.

How it works and how the code is organised: [docs/GUIDE.md](docs/GUIDE.md).

Not affiliated with Letterboxd.
