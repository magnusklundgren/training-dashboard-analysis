# Training dashboard

A private, self-hosted dashboard for training and health, built on data from [Intervals.icu](https://intervals.icu). It only reads from Intervals.icu and never changes anything there. Pain scores, gym sets and limits entered in the app stay in its own database.

| Page | Shows |
|---|---|
| Today | What stands out right now, warning signs, form, what is planned and where fitness is heading |
| Fitness | Fitness, fatigue, form, ramp rate, load and hours by sport, intensity, monotony, and a "what if" planner |
| Cycling | Road to the FTP goal, power curve, watts per heartbeat, heart rate drift, volume, zones and records |
| Running | Weekly distance, heart rate, pace against heart rate, best efforts, race predictions, running form, and a mileage builder with a pain check |
| Strength | Sessions per week, weight lifted and time |
| Health | HRV, resting heart rate and sleep against your usual range, and how they react to training |
| History | A calendar of every day, this season against earlier ones, records, and month by month |
| Activities | Every session, with curves, best efforts and similar sessions |
| Data | How far to trust the numbers, and the latest syncs |

Pages can show 3, 6 or 12 months, the year to date, this season, an earlier season or all time. A season starts on 1 March (`season_start` in `config.json`), and the History page can change that to 1 January, February or April.

Every chart has a tooltip, works with the arrow keys and can be shown as a table. The question mark on a card explains it. The limits are rules of thumb for one person, not medical advice.

## Run it on a server

Needs Docker with Compose.

```sh
git clone https://github.com/magnusklundgren/training-dashboard-analysis.git
cd training-dashboard-analysis
cp .env.example .env && chmod 600 .env   # then fill it in
docker compose up -d
```

Open `http://<BIND_ADDRESS>:8000` and log in. The first sync takes about a minute.

- **Access:** set `BIND_ADDRESS` to the server's VPN address. The login is a second lock, not a reason to put it on the internet.
- **Goals and limits** are in `config.json`. Run `docker compose up -d --build` after changing it.
- **Update:** `git pull && docker compose up -d --build`. The data is in a volume and stays.
- **Status:** `/health` answers without login, and shows only that the app runs and has synced at least once.
- **Backup:** `docker compose exec dashboard python -m dashboard backup` makes a safe copy in the volume, under `/data/backups/`, while the app runs. Copy it out with `docker compose cp dashboard:/data/backups ./`.
- **Coach notes** (optional): mount a folder and set `COACH_LOG` to a `log.md` in it. Lines like `2026-12-01 | body | tired legs` appear on the front page.
- **For a coach** (optional): `docker compose exec dashboard python -m dashboard coach` prints the pain checks, limits, gym sets and suggestions as Markdown. It only reads.

## Run it on a laptop

Needs [uv](https://docs.astral.sh/uv/).

```sh
uv run --env-file .env python -m dashboard serve    # http://127.0.0.1:8000
```

`sync`, `backup` and `coach` work in the same way as `serve`. Without a key in `.env`, the app looks for an "Intervals" server in the Claude Desktop config. The database is in `data/`.

## How it works

| File | Purpose |
|---|---|
| `dashboard/sync.py` | Fetches the last 60 days every few hours, and everything once a week. GET requests only |
| `dashboard/store.py` | SQLite. A sync is saved completely or not at all, so a failed one leaves the old data |
| `dashboard/calc.py` | Rules carried over from the first version |
| `dashboard/insights.py` | Everything added since |
| `dashboard/builder.py` | How far to run this week. The rules are listed at the top |
| `dashboard/strength.py` | What to lift next. The rules are listed at the top |
| `dashboard/coach.py` | The same advice as a page of Markdown, for a training coach |
| `dashboard/pages.py` | What each page shows, as plain data |
| `dashboard/web.py` | Login and pages |
| `dashboard/static/charts.js` | Draws the charts, without a library. HTMX (0BSD licence) is included, so the browser loads nothing from elsewhere |

Choices worth knowing:

- The strength log only suggests more when every set was done with good form and a rep left. Leg weights start out frozen, and calf work follows the pain check. Exercises and routines are in `config.json`.
- The mileage builder starts at 2 × 3 km a week (`run_start` in `config.json`) or from what was actually run if that is more. After pain or a break it goes by what was run, never from the calendar, and never adds missed distance later. Nothing increases until you have approved a growth rate and filled in the pain check. Warning signs of a serious injury give no numbers at all, only "stop running and see a physio or doctor".
- Sessions that Intervals.icu can't share, because they came from Strava, are shown as unknown. They never count as rest or as missed.
- The Giant power meter, used on the road, is the truth. Trainer watts (BKOOL, also with MyWhoosh) are an indoor reference only: they are marked as such, never converted, and never count in records, the power curve or "What stands out". The rule is `trusted()` in `insights.py`.
- Indoor rides are sorted into easy, moderate and hard by heart rate, because trainer watts are unreliable and the FTP setting for indoor rides has changed.
- Weight is only shown to notice unplanned loss. There are no targets for weight or calories, on purpose.

## Tests

```sh
uv run python -m unittest discover -s tests
```

They use invented data. `test_reference.py` checks that the new app gives the same numbers as the first version, on the season saved in `tests/reference/` and on your own data if you saved some with `python3 tests/reference.py save-real`.

## The first version

`fetch.py`, `build.py`, `template.html` and `refresh.sh` make the old one-page version. They stay until the new app has replaced it.

## Privacy

`data/`, `.env` and `index.html` are ignored by git. Don't publish them, the server's address or screenshots.
