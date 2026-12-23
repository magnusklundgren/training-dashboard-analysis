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

To use it for yourself, edit `config.json` first. `coaching_dir` can point to a folder with a `log.md`; lines like `2026-12-01 | body | tired legs` appear as notes.

## Privacy

`data/` and `index.html` contain health data and are ignored by git. Don't publish the built page.
