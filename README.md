# How good are NZ weather forecasts?

An Airflow + dbt + DuckDB pipeline that collects weather forecasts for seven New
Zealand airports, waits for reality to happen, and scores the forecasts against
what the airport weather stations actually reported.

![CI](https://github.com/Donaschmi/nz-forecast-verification/actions/workflows/ci.yml/badge.svg)

**Live results: [donaschmi.github.io/nz-forecast-verification](https://donaschmi.github.io/nz-forecast-verification/)**, refreshed every six hours.

**Stations:** Auckland (NZAA), Hamilton (NZHN), Ohakea (NZOH, near Palmerston North), Wellington (NZWN),
Christchurch (NZCH), Queenstown (NZQN), Dunedin (NZDN). These are the NZ airports whose METARs are
published internationally; regional airports such as Tauranga, Napier or Nelson only publish through MetService.
**Forecast models:** ECMWF IFS (0.25° open data), NOAA GFS, DWD ICON, UK Met Office UM (all via [Open-Meteo](https://open-meteo.com))
**Observations:** METAR reports, the half-hourly airport weather reports used by pilots
**Variables:** temperature, dew point, wind speed, wind direction, sea-level pressure, and rain (yes/no)

## First findings (1 Sep – 3 Dec 2026)

About 1.3 million forecast/observation pairs over 94 days of the NZ spring, for
the original four airports (Hamilton, Ohakea and Dunedin were added later and
appear on the website).
Every number below comes from `marts.mart_forecast_skill` and
`marts.mart_skill_by_wind_sector`. MAE is mean absolute error; bias is
forecast minus observed.

**1. All four models forecast too little wind, everywhere.** At 24 hours ahead,
wind speed bias is negative for every model at every airport, from −0.2 kt
(GFS, Wellington) to −4.8 kt (ECMWF, Queenstown). Part of this is expected: a
model predicts the average wind over a 10–25 km grid cell, while an airport
anemometer stands on open, flat ground.

**2. ICON is the most accurate temperature model at all four airports.** 24h
temperature MAE with ICON is 0.86 °C in Auckland, 0.91 °C in Wellington,
1.36 °C in Christchurch and 1.59 °C in Queenstown. GFS is the least accurate
everywhere and runs cold, with a bias of −3.1 °C in Queenstown.

**3. Queenstown is the hardest place to forecast.** Wind direction MAE at 24h
is 53° in Queenstown, against 18° in Auckland. In mountain valleys, local
terrain steers the wind more than the large-scale flow does, and global models
do not resolve that terrain.

**4. Wellington's winds blow from the north or the south, and southerlies are
forecast worse.** About two thirds of the windy hours come from the N sector, because
Cook Strait and the hills funnel the wind. Averaged over models, 24h wind
speed is under-forecast by 2.0 kt in northerlies and 3.1 kt in southerlies.

**5. Error grows slowly over the week.** ICON temperature MAE goes from
1.18 °C one day ahead to 1.77 °C six days ahead. ECMWF goes from 1.39 °C to
2.04 °C seven days ahead.

**6. Wind is where the models earn the least.** Skill scores (from
`marts.mart_skill_scores`, 1 Sep – 5 Dec) compare each model with a forecast
that needs no model. One day ahead, every model's squared temperature error is
57–83% smaller than "same as now" (persistence) and pressure is 97–98%
smaller. For wind speed against the 2011–2025 average for that airport, month
and hour (climatology), the gain is only 15–37% one day ahead, and by six days
ahead all four models are *worse* than the climate average (−8% to −24%, over
Auckland, Wellington, Christchurch and Queenstown).

These results cover one season and four points, so treat them as a
description of this data, not a general ranking of the models. See
[Caveats](#caveats).

## Architecture

```mermaid
flowchart LR
    subgraph Sources
        AWC[aviationweather.gov<br/>recent METARs]
        IEM[Iowa Mesonet<br/>METAR archive]
        OMF[Open-Meteo<br/>live forecast]
        OMP[Open-Meteo<br/>previous runs]
    end
    subgraph Airflow
        D1[nz_observations_hourly]
        D2[nz_forecast_snapshots_hourly]
        D3[nz_history_daily]
        D4[nz_dbt_build]
    end
    subgraph DuckDB
        RAW[(raw)] --> STG[(staging)] --> INT[(intermediate)] --> MARTS[(marts)]
    end
    AWC --> D1 --> RAW
    OMF --> D2 --> RAW
    IEM --> D3
    OMP --> D3 --> RAW
    RAW -. asset events .-> D4
    D4 -->|dbt build| STG
    MARTS --> DASH[Streamlit dashboard]
    MARTS --> SITE[Static website<br/>GitHub Pages]
```

### Airflow (`dags/`)

| DAG | Schedule | What it does |
|---|---|---|
| `nz_observations_hourly` | :10 every hour | Pulls the last 6 h of METARs. The overlap with the previous run means a failed run loses nothing. |
| `nz_forecast_snapshots_hourly` | :05 every hour | Saves the live forecast for the next 48 h, for every station and model. This is the only source of sub-day lead times (1 h, 3 h, 6 h…). |
| `nz_history_daily` | 02:00 UTC daily, `catchup=True` | Loads one finished UTC day of archived METARs and past forecasts. Each run owns exactly one date, so history is filled by the scheduler, or with `airflow backfill create`. |
| `nz_dbt_build` | On [asset](https://airflow.apache.org/docs/apache-airflow/stable/authoring-and-scheduling/asset-scheduling.html) updates | Runs `dbt build` whenever any raw table changes, then `dbt source freshness`. |

Design choices worth calling out:

- **Idempotent loads.** Every raw table has a natural primary key and loads
  use `INSERT OR REPLACE`. Retries, overlapping windows and re-run backfills
  never create duplicates.
- **Assets, not clock-chaining.** The transform DAG is triggered by the raw
  tables it reads, so it never runs against a half-loaded hour, and nothing
  depends on guessing how long ingestion takes.
- **One writer at a time.** DuckDB allows a single writing process, so every
  task that writes runs in a one-slot pool (`duckdb_writer`). Airflow queues
  them instead of letting them collide on the file lock.
- **Snapshots record real time.** A snapshot is tagged with the hour it
  actually ran, not the DAG run's logical date. A late or re-run task must not
  claim it saw the forecast earlier than it did.
- **dbt in its own virtualenv** inside the image, so its dependencies never
  conflict with Airflow's.
- **Thin Python, logic in SQL.** `src/nzweather` only fetches and flattens.
  Unit conversion, dedup, joins and scoring all live in dbt, and the same
  Python functions run from the CLI without Airflow.

### dbt (`dbt/`)

```
staging/        one model per source: rename, convert units (°F → °C, inHg → hPa)
intermediate/   int_observations__hourly   one on-the-hour METAR per station, both sources merged
                int_forecasts__long        both forecast sources stacked and unpivoted to one row per variable
                int_verification__baselines  day 1-7 forecasts next to the persistence and climatology forecasts
seeds/          stations                   the seven airports
                station_climatology        2011-2025 METAR averages by airport, month and UTC hour
marts/          fct_forecast_verification  each forecast paired with its observation (incremental)
                mart_forecast_skill        bias / MAE / RMSE / p90 by city, model, lead time, variable
                mart_skill_by_wind_sector  wind error by observed wind direction
                mart_lead_time_decay       error by model and lead day (0-7), and how many times the day-1 error it is
                mart_skill_scores          skill vs persistence and climatology: 1 - MSE(model) / MSE(baseline)
                fct_rain_verification      each hourly rain forecast paired with "was it raining?" (incremental)
                mart_rain_skill            hits, misses, false alarms, POD / FAR / CSI / frequency bias, Brier score
                mart_rain_reliability      observed rain frequency per 10% bucket of forecast probability
```

### Skill scores

An error of 1.3 °C means little on its own. Skill scores say how much better a
model is than a forecast anyone could make without one, scored on exactly the
same hours: `skill = 1 - MSE(model) / MSE(baseline)`, so 1 is perfect, 0 is no
better, and below 0 is worse.

- **Persistence:** the observation when the forecast was issued. For lead day
  N that is the same hour of day N days earlier, so the daily cycle is kept.
- **Climatology:** the average for that airport, calendar month and UTC hour
  over 2011–2025, a committed seed built from the IEM METAR archive by
  `python -m nzweather climatology`. The archive only has a long enough record
  (at least about two years per cell, `min_climatology_obs`) for Auckland,
  Wellington, Christchurch and Queenstown, so climatology skill covers those
  four. The seed keeps the report count per cell so this choice is visible
  and tested, not hidden in the script.

The mart keeps the sums of squared errors, not only the score, so the website
pools airports correctly (sum, then divide) instead of averaging ratios.
Wind direction has no meaningful average and is not scored this way.

### Rain

METARs say whether precipitation is falling at report time (`-RA`, `SHRA`,
`DZ`, ...) but not how much fell, so rain is scored as a yes/no forecast:

- **Observed:** did it rain at any point in the hour? The forecast is an
  hourly total, so the hour counts as wet when any report during it (NZ
  airports report every 30 minutes) shows precipitation falling
  (`metar_is_precipitating`) or recent precipitation that had just ended
  (`RERA`, `RESHRA`..., `metar_recent_precipitation`). Rain in the vicinity
  (`VC`) and remarks do not count; an automatic station's "not available"
  (`//`) is NULL. dbt unit tests cover each of those cases.
- **Forecast:** "rain" when the model's precipitation for the hour is at
  least 0.2 mm (`rain_threshold_mm`).
- **Scores:** the standard contingency-table scores (probability of
  detection, false alarm ratio, critical success index, frequency bias), plus
  a reliability table for models that publish a rain probability.

- **Incremental fact table** with `delete+insert` on a surrogate key. Each run
  re-merges a trailing 10-day window, because late observations and newly
  loaded lead days both land on valid hours that already exist.
- **69 data tests and 3 unit tests**: uniqueness of every grain, relationships
  to the seeds, physical plausibility ranges, accepted values, source
  freshness, singular tests (no observations from the future;
  `issued_at + lead = valid_at`; persistence really is the observation at issue
  time; a warn-level check that week-ahead error exceeds day-ahead error), and
  **dbt unit tests** checking that wind direction error wraps around north
  (350° vs 10° is −20°, not 340°) and that skill scores compare squared errors
  on the same hours.
- **No package dependencies**: the two generic tests normally taken from
  `dbt_utils` are small macros in `macros/`.

### Public website (`site/`)

A dependency-free static page (plain HTML, CSS and hand-written SVG charts,
including a map of New Zealand drawn from Natural Earth's public-domain
coastline) reading JSON exported from the marts. The `publish` workflow rebuilds it every
six hours on GitHub Actions, running the same loaders and dbt project as
Airflow:

1. restore the raw tables from Parquet files on the `raw-data` release
   (about 5 MB; everything else is rebuilt, so raw is the only state),
2. load the last three days, recent METARs and a forecast snapshot,
3. `dbt build`, so a failing test stops bad data from being published,
4. save the raw tables back, export JSON, deploy to GitHub Pages.

Preview locally with `python -m nzweather export-site site/data` and
`python -m http.server -d site`.

### Two kinds of lead time

| Source | Lead times | How lead is defined | Backfillable? |
|---|---|---|---|
| Open-Meteo previous runs | 0, 24, 48 … 168 h | The run that was current N × 24 h before the valid hour | Yes, months back |
| Hourly live snapshots | 0 – 48 h, hourly | Valid hour minus the hour the snapshot was taken | No: a missed snapshot is lost |

The previous-runs data made it possible to publish findings on day one; the
snapshots fill in short lead times as the pipeline keeps running.

## Running it

**Requirements:** Docker, or Python 3.11+ for running without Airflow. No API keys.

### With Airflow

```bash
make up          # builds the image, starts Airflow 3 on http://localhost:8080
```

All DAGs start unpaused. `nz_history_daily` immediately starts catching up from
1 September 2026; the hourly DAGs start collecting from now; `nz_dbt_build`
follows the data. The warehouse is `data/warehouse.duckdb`.

To reload a range:

```bash
docker compose exec airflow-scheduler \
  airflow backfill create --dag-id nz_history_daily \
  --from-date 2026-10-01 --to-date 2026-10-31 --reprocess-behavior completed
```

### Without Airflow

```bash
make install
make backfill    # python -m nzweather backfill --days 90  (~5 minutes)
make dbt         # dbt build
make dashboard   # streamlit run dashboard/app.py
```

### Tests

```bash
make test        # parsers against saved API payloads, idempotent upserts, seed/config sync
make lint
```

CI runs lint and unit tests, then loads three days of real data and runs the
whole `dbt build` on every push.

## Data sources

| Source | Used for | Notes |
|---|---|---|
| [Open-Meteo Forecast API](https://open-meteo.com/en/docs) | Live forecasts | Free, no key, non-commercial use. Queried at the airport's exact coordinates and elevation. |
| [Open-Meteo Previous Runs API](https://open-meteo.com/en/docs/previous-runs-api) | Past forecasts, lead 0–7 days | Same terms. |
| [aviationweather.gov Data API](https://aviationweather.gov/data/api/) | Recent METARs | NOAA, public domain. Keeps about 8 days. |
| [Iowa Environmental Mesonet ASOS](https://mesonet.agron.iastate.edu/request/download.phtml) | Archived METARs | Global METAR archive, used for backfill and for the 2011–2025 climatology. |
| [MetService observations API](https://developer.metservice.com/) (beta, optional) | Hourly AWS readings incl. rain gauge (mm) | Needs `METSERVICE_API_KEY`. Six airports (Ohakea is not served), history from early Nov 2026. **Private:** MetService's terms forbid redistributing the data, so it is kept out of the public raw-data release and the website. |

### Private MetService observations

MetService's automatic weather stations at the airports report every minute
and measure rain in millimetres, which METAR cannot. With a key in `.env`
(git-ignored) or the environment:

```bash
export METSERVICE_API_KEY=...            # never commit it
python -m nzweather metservice --start 2026-11-05   # backfill, ~3 s per station-day
python -m nzweather metservice --hours 6            # what the hourly DAG runs
```

Only the top-of-hour records are stored (`raw.metservice_obs_hourly`), since
their 1-hour aggregates line up with hourly forecasts. The
`nz_metservice_hourly` DAG skips when no key is set, `dump-raw` leaves the
table out, and only the staging model `stg_metservice__observations` reads
it, so nothing derived from it reaches the published marts. GitHub Actions
does not get the key.

## Caveats

- **Point vs grid.** A forecast is for a model grid cell; an observation is
  for one instrument. Some of the error is that mismatch, not forecast skill.
- **METAR precision.** Temperature and dew point are reported in whole
  degrees, so each observation can be off by up to 0.5 °C.
- **Gusts are excluded.** METAR only reports a gust when it beats the mean
  wind by 10 kt or more, so "no gust" is not an observation of zero.
- **Wind direction** is only scored when the observed wind is at least 5 kt.
- **Rain** is yes/no per hour, from present and recent weather in the
  half-hourly reports. Scoring only the report on the hour would miss every
  shower that ended before :00 and, on this data, inflate the false alarm
  ratio by a fifth or more.
- **ECMWF open data is 3-hourly.** Open-Meteo spreads each 3-hour rain total
  evenly over its hours, so ECMWF forecasts "rain" (≥ 0.2 mm/h) in more hours
  than the hourly models. Its rain frequency bias and false alarms are partly
  that, not the model. The 0.25° open-data grid is also coarser than ECMWF's
  own 9 km forecast.
- **Previous-run lead times are nominal** (exact multiples of 24 h); the real
  age of the model run is a few hours more.
- **Pressure**: METAR reports QNH, which ICAO rules round *down* to the whole
  hectopascal, so observations read about 0.5 hPa low on average and every
  model shows a pressure bias of roughly +0.5 hPa from that alone. QNH also
  matches mean sea-level pressure closely at low airports but less so at
  Queenstown (357 m).
- **One season.** Spring 2026 only, so far.

## Possible next steps

- Publish `dbt docs` to GitHub Pages
- Score rain amounts (mm) against MetService gauges, privately unless MetService agrees to publication
- Add MetService or NIWA forecasts (needs an API key and a licence check)
- Move the warehouse to Postgres or MotherDuck to allow concurrent readers

## Layout

```
dags/                 Airflow DAGs + shared assets/pool definitions
src/nzweather/        API clients, DuckDB raw layer, CLI
dbt/                  dbt project (models, tests, macros, seeds, analyses)
dashboard/            Streamlit app
site/                 public website (static, deployed to GitHub Pages)
tests/                pytest suite with saved API payloads
docker-compose.yaml   Airflow 3 (LocalExecutor) + Postgres
```
