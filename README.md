# Training dashboard

A personal dashboard for training and recovery, built from [Intervals.icu](https://intervals.icu) data into one self-contained HTML page.

It shows:

- **Warning signs:** heart rate variability (HRV), resting heart rate, sleep, weight and jumps in running volume, compared with my own usual range.
- **Goals:** progress towards a cycling power target and a marathon time, with simple "what if" planners.
- **Trends:** running, recovery, cycling and fitness, week by week and month by month.
- **Data quality:** how many activities were duplicated, hidden or had doubtful heart rate.

The limits are rules of thumb for one person, not medical advice.

## Use

Needs Python 3.9 or newer and nothing else.

```sh
export INTERVALS_API_KEY=...       # Intervals.icu, under Settings > Developer
export INTERVALS_ATHLETE_ID=i12345
./refresh.sh                       # fetch data, then build index.html
```

Without those variables, `fetch.py` looks for an "Intervals" server in the Claude Desktop config.

| File | Purpose |
|---|---|
| `fetch.py` | Downloads data to `data/`. It only reads from Intervals.icu. |
| `build.py` | Computes everything and writes `index.html`. Works offline. |
| `template.html` | Layout and charts |
| `config.json` | Goals, heart rate limit and the dates from which data can be trusted |

## Tests

```sh
python3 -m unittest discover -s tests   # needs nothing installed
python3 tests/reference.py check        # lists every number that changed
```

`tests/test_build.py` checks the rules with invented data and answers worked out by hand. `tests/reference/` holds one invented season as `input.json` and `expected.json`, for any future version in any language. `python3 tests/reference.py save-real` saves the same for your own data under `data/`, which git ignores, and `check` then compares both.

In your own data, a mean that differs by 0.1 can be rounding rather than an error: a value right on the edge, such as 7.35, rounds differently before and after Python 3.12, and may do so in other languages too.

The planners in `template.html` run in the browser and are not covered.

Known behaviour, kept as it is:

- `build.py` stops with an error if there are no runs, fewer than two full weeks since the first run, no outdoor ride with power, no 20-minute outdoor power, no estimated FTP, or fewer than 42 days of wellness data.
- "More than 2%" weight loss also triggers at exactly 2% for some weights, because of rounding (98 kg against 100 kg).
- The weight text says "2 to 4 months earlier", but the rule uses 45 to 135 days.
- The FTP note always says "300 W FTP", even if `config.json` has another goal.

## Set up

To use it for yourself, edit `config.json` first. `coaching_dir` can point to a folder with a `log.md`; lines like `2026-12-01 | body | tired legs` appear as notes.

## Privacy

`data/` and `index.html` contain health data and are ignored by git. Don't publish the built page.
