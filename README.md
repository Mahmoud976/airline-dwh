# US domestic flights — on-time performance warehouse

[![CI](https://github.com/Mahmoud976/airline-dwh/actions/workflows/ci.yml/badge.svg)](https://github.com/Mahmoud976/airline-dwh/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776ab)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-16a34a)](LICENSE)
[![Live dashboard](https://img.shields.io/badge/live%20dashboard-open-4f46e5)](https://raw.githack.com/Mahmoud976/airline-dwh/main/docs/index.html)

### ▶ [Open the live dashboard](https://raw.githack.com/Mahmoud976/airline-dwh/main/docs/index.html)

547,271 flights modelled as an accumulating lifecycle snapshot plus a route-month fact: on-time performance, BTS delay attribution, airport activity and a five-stage funnel.

[![Dashboard](docs/screenshot-desktop.png)](https://raw.githack.com/Mahmoud976/airline-dwh/main/docs/index.html)

<p align="center"><img src="docs/screenshot-phone.png" width="300" alt="The dashboard on a phone"></p>

<sub>The dashboard is the committed build in <code>docs/</code>, served as HTML by raw.githack (it shows a notice page first; one click opens the dashboard). The workflow in <code>.github/workflows/pages.yml</code> publishes the same file to GitHub Pages if Pages is switched on for the repository.</sub>

## Architecture

![Architecture](docs/logical-model.svg)

## What this proves

- **Three fact tables, not one.** A transaction fact at flight-segment grain, an accumulating snapshot that tracks each flight through scheduled, departed, airborne, landed and arrived, and a route-month fact for reporting. That is the part most portfolio projects skip.
- **Attribution, done honestly.** Delay minutes come from the BTS cause columns, which are only filled for flights 15+ minutes late, so they are summed rather than averaged - and the README says so.
- **Twenty-one quality checks** at the end of every run, including lifecycle-stage monotonicity and foreign keys; a critical failure fails the run.
- **A dashboard built from the marts**, including the intraday late-rate profile that a monthly chart would have hidden.

## What I would say in an interview

- The modelling decision worth defending is the accumulating snapshot: it answers 'where do flights get stuck' without scanning the transaction fact five times.
- Delay causes are recorded only for flights 15+ minutes late, so the shares are of delay minutes among late flights, not of all flights. Getting that wrong is the classic mistake with this dataset.
- The two-day sample in the repo keeps CI fast; the full January month is one flag away, and the published dashboard was built from it.
- What I would do next: stream gate events into the lifecycle snapshot instead of updating it in batch.

## The project

A Kimball dimensional model for airline operations, built from one month of
real US Bureau of Transportation Statistics flight data: **547,271 flights,
15 carriers, 334 airports, 5,666 routes**. It carries three kinds of fact
table, which is the part most portfolio projects skip: a transaction fact, a
periodic snapshot and an accumulating snapshot.

![Logical model](docs/logical-model.png)

## The problem

Airline operations generate three different questions from the same event, and
a single wide table cannot answer all three well:

| Question | Needs | Fact type |
| --- | --- | --- |
| How did each flight perform? | one row per flight, every measure | transaction |
| How is this route doing this month? | one row per airline-route-month, pre-aggregated | periodic snapshot |
| Where is this flight in its lifecycle, and how long did each stage take? | one row per flight, one column per milestone | accumulating snapshot |

So the warehouse models the same month three ways, over one set of conformed
dimensions, and a data-quality gate proves the three agree with each other.

## What is modelled

**Bus matrix** (rows are business processes, columns are dimensions):

| Business process | Fact table | Grain | date | airline | airport | route | aircraft | cancel reason |
| --- | --- | --- | :-: | :-: | :-: | :-: | :-: | :-: |
| Flight operation | `fact_flight_segment` | one operating flight leg | X | X | X (origin + dest) | X | X | X |
| Route-month performance | `fact_route_month` | airline x route x month | X (month) | X | | X | | |
| Flight lifecycle | `fact_flight_lifecycle` | one flight, one column per milestone | X | degenerate | | degenerate | | |

**Grain statements, in full:**

- `fact_flight_segment`: one row per operating flight leg, unique on
  `(FlightDate, Reporting_Airline, Flight_Number, Origin, Dest, CRSDepTime)`,
  hashed into `flight_key`. Measures: delays, taxi times, air time, distance,
  and the five published delay-cause minutes.
- `fact_route_month`: one row per airline, route and calendar month. Measures:
  flights, cancellations, on-time flights, total and average arrival delay,
  delay minutes by cause. Carries both surrogate keys and the natural codes.
- `fact_flight_lifecycle`: one row per flight, with the milestone timestamps
  (`sched_dep_ts`, `actual_dep_ts`, `wheels_off_ts`, `wheels_on_ts`,
  `actual_arr_ts`) and a `lifecycle_stage_no` from 0 (cancelled) to 5 (arrived).

![Lifecycle](docs/lifecycle.png)

**Stack:** Python 3.10+, pandas, SQL, DuckDB, pytest, GitHub Actions.
No server, no licence, no cloud account.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

make run        # downloads one month from BTS (28 MB) and builds the warehouse, ~15 s
make sample     # the same pipeline on the committed two-day sample (what CI runs)
make test       # 16 tests
```

On Windows without `make`:

```bat
set PYTHONPATH=src
python -m airline_dwh.pipeline --source bts --year 2024 --month 1
python -m pytest
```

Console output of a full run:

```
 flights                   547,271
 airlines                       15
 airports                      334
 routes                      5,666
 cancelled                  20,389
 late by 15+ min           126,410
 on time                    73.18%
 average arrival delay       10.3 min
 quality checks       21/21 passed
 total runtime              14.38s
```

## Results (January 2024, domestic US)

| Metric | Value |
| --- | --- |
| Flights operated and cancelled | 547,271 (20,389 cancelled, 3.7%) |
| On-time arrival rate | 73.18% |
| Average arrival delay | 10.3 minutes |
| Late by 15 minutes or more | 126,410 flights (23.1%) |
| Distance flown | 457.7 million miles |
| Delay minutes by cause | late aircraft 38.9%, carrier 32.6%, national air system 17.9%, weather 10.3%, security 0.2% |
| Best on-time carrier of the five largest | DL 90.3%, UA 89.8%, OO 87.0%, WN 84.1%, AA 81.3% |
| Busiest airport | DEN with 1,646 departures, 85.1% on-time departures |
| Lifecycle averages | wheels off 32 minutes after scheduled departure, wheels on 150, arrival 158 |

The lifecycle funnel is flat for a completed month, and that is the honest
result: every flight that flew reached every milestone. The measure that earns
its place is the time-to-milestone column, which is what an operations team
watches during the day.

## Modelling decisions worth defending in an interview

- **One airport dimension, two foreign keys.** Origin and destination are the
  same entity playing two roles, so the fact carries `origin_airport_key` and
  `dest_airport_key` and the dimension is built once. `mart_airport_activity`
  resolves both roles in a single row per airport.
- **Degenerate dimensions on the lifecycle fact.** `airline_code` and
  `route_code` stay on the row rather than as joins, because the snapshot is
  read flight by flight; joining two dimensions to answer "where is this flight"
  would cost more than it returns.
- **No type-2 dimension here.** Airline codes and airport codes do not change
  within a month, so a versioned dimension would add rows and no information.
  The date dimension is the only one that grows.
- **Cancellations are not dropped.** They keep their own dimension member
  (`dim_cancellation_reason`) and stop at stage 0 of the lifecycle, which is
  why the cancelled count reconciles across all three facts.
- **The periodic snapshot is built from the same cleaned rows** as the
  transaction fact, and a check asserts `SUM(flights)` equals the fact row
  count. A snapshot that quietly disagrees with its source is the most common
  warehouse bug there is.
- **Placeholder members, not nulls.** Every dimension has a key 0 member, so no
  fact row ever carries a null key.

## Data quality: what the real data actually did

| Finding | Size | Handling |
| --- | --- | --- |
| Arrival clock time earlier than departure | ~0.5% of flown flights | flagged `has_time_sequence_issue`, kept, never used silently |
| Cancelled flights with no reason code | a handful per month | `reason_key = 0`, counted, reported |
| Diverted flights | 1,512 | flagged `is_diverted`, kept out of on-time maths |
| Missing tail number | about 5k flights in the month | own member `NOT REPORTED`, not the technical placeholder |
| Null milestone timestamps | some flown flights | the milestone stays null; checks only test rows where it is captured |
| Times after midnight | every red-eye | timestamps rolled forward to the next day, proven against the published delay |

The 21 checks cover unique flight keys, every foreign key, no negative flight
times, the 15-minute late flag agreeing with the delay measure, the lifecycle
status agreeing with the cancellation flag, the reconstructed timestamps
agreeing with the published delays, and the snapshot reconciling to the
transaction fact. A critical failure exits the pipeline with status 1 and
writes `reports/quality_report.json`.

## Repository layout

```
src/airline_dwh/   config, extract (BTS download), model, load, quality, pipeline
sql/ddl/           portable star-schema DDL (DuckDB, PostgreSQL, SQL Server)
sql/marts/         five reporting marts, plain SQL
docs/              logical model, lifecycle diagram, data dictionary
data/sample/       two days of real data, committed so CI needs no download
tests/             16 pytest tests
reports/           run log and quality report (generated)
```

## Limitations and next steps

- **One month at a time.** Multi-month history needs incremental loads and a
  partition strategy; the DDL is written so a `month_key` can become the
  partition column without changing the model.
- **No booking data.** An accumulating snapshot that follows a booking from
  search to flown to cancelled would need a reservations feed, which is not
  public. The flight lifecycle is the honest analogue in this data.
- **No weather dimension.** Weather delay minutes exist, but a weather
  dimension (station, conditions, visibility) would make them explainable.
- **DuckDB, not a warehouse.** The SQL avoids dialect-specific syntax, so the
  same model runs on SQL Server or PostgreSQL with type changes.

## Data source

US Bureau of Transportation Statistics, *Airline On-Time Performance*
(TranStats). Public domain, no account, one zip per month:
<https://www.transtats.bts.gov/>. January 2024 is the month used in the results
above; `make run` re-downloads it.

## Honest limits

- **The committed data is a two-day sample** (1-2 January 2024, 36,242 flights) so CI stays fast
  and the repo stays small. The full BTS year is one download away and the pipeline handles it
  unchanged, but every number on the dashboard comes from the sample run it names.
- **No monthly trend on the dashboard.** Two days cannot support one, so the page shows the
  intraday profile instead of a chart that would imply a time series it does not have.
- **DuckDB, not a warehouse.** The star schema and the SQL are portable; the engine is a file.
- **The lifecycle snapshot is accumulating, not streaming.** Stages are updated as each flight
  progresses within a batch run; real-time gate events would be the streaming version.
