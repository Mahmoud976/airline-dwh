# Data dictionary

Source: US Bureau of Transportation Statistics, On-Time Performance, one month
(January 2024). 110 published columns, 38 read by this project.

## warehouse.fact_flight_segment — transaction fact

Grain: one operating flight leg. Key: `flight_key`, a hash of
`(FlightDate, Reporting_Airline, Flight_Number, Origin, Dest, CRSDepTime)`.

| Column | Type | Rule |
| --- | --- | --- |
| `flight_key` | VARCHAR | 16 hex characters, deterministic. |
| `date_key` | INTEGER | `YYYYMMDD` into `dim_date`. |
| `airline_key`, `origin_airport_key`, `dest_airport_key`, `route_key`, `aircraft_key`, `reason_key` | INTEGER | Into their dimensions; 0 is the placeholder member. |
| `flight_number` | VARCHAR | Degenerate dimension. |
| `scheduled_dep_minutes` | INTEGER | Local scheduled departure as minutes after midnight. |
| `dep_delay_min` | DOUBLE | Published departure delay; 0 when cancelled. |
| `arr_delay_min` | DOUBLE | Published arrival delay; null when cancelled. |
| `taxi_out_min`, `taxi_in_min`, `air_time_min` | DOUBLE | Published taxi and air times. |
| `elapsed_min` | DOUBLE | Scheduled block time. |
| `distance` | DOUBLE | Great-circle miles. |
| `carrier_delay_min`, `weather_delay_min`, `nas_delay_min`, `security_delay_min`, `late_aircraft_delay_min` | DOUBLE | BTS fills these only for flights delayed 15 minutes or more; zero elsewhere. |
| `is_cancelled`, `is_diverted`, `is_arr_del15` | BOOLEAN | Read from the numeric 0.00/1.00 flags, never from text. |

## warehouse.fact_route_month — periodic snapshot

Grain: one row per airline, route and calendar month. Carries both surrogate
keys (to join like the other facts) and the natural codes (so the row reads on
its own).

| Column | Type | Rule |
| --- | --- | --- |
| `airline_key`, `route_key` | INTEGER | Into their dimensions. |
| `airline_code`, `route_code` | VARCHAR | Natural keys, kept for readability. |
| `month_key`, `month_start` | INTEGER, DATE | `YYYYMM` and the first day of the month. |
| `flights`, `cancelled`, `diverted`, `on_time`, `late_15` | INTEGER | Counts at the snapshot grain. |
| `total_arr_delay`, `avg_arr_delay`, `avg_distance` | DOUBLE | Sum and average of the transaction measures. |
| `delay_carrier`, `delay_weather`, `delay_nas`, `delay_security`, `delay_late_aircraft` | DOUBLE | Summed delay minutes by cause. |
| `on_time_pct`, `cancellation_pct` | DOUBLE | Ratios, 0 to 1 rounded to 4 dp. |

## warehouse.fact_flight_lifecycle — accumulating snapshot

Grain: one row per flight, one column per milestone.

| Column | Type | Rule |
| --- | --- | --- |
| `flight_key` | VARCHAR | Same key as the transaction fact, so the two join. |
| `date_key`, `airline_code`, `route_code` | | Date key plus degenerate dimensions. |
| `sched_dep_ts`, `sched_arr_ts` | TIMESTAMP | Built from `FlightDate` plus the published clock time; a scheduled arrival earlier than departure rolls forward one day. |
| `actual_dep_ts`, `wheels_off_ts`, `wheels_on_ts`, `actual_arr_ts` | TIMESTAMP | Same rule, rolled forward when the clock wraps past midnight. Null when the milestone was not captured. |
| `dep_delay_min`, `taxi_out_min`, `air_time_min`, `taxi_in_min`, `arr_delay_min` | DOUBLE | Published measures, not recomputed from the timestamps. |
| `lifecycle_status` | VARCHAR | `scheduled`, `departed`, `airborne`, `landed`, `arrived`, `cancelled`. |
| `lifecycle_stage_no` | INTEGER | 0 cancelled, 1 to 5 in milestone order. |
| `has_time_sequence_issue` | BOOLEAN | True when the published clock times run backwards (arrival before departure, or wheels on before wheels off). About 0.5% of flown flights. |

## Dimensions

| Table | Key | Columns | Notes |
| --- | --- | --- | --- |
| `dim_date` | `date_key` | full date, year, quarter, month, month name, year-month, ISO weekday, day name, weekend flag | One row per day in the loaded month. |
| `dim_airline` | `airline_key` | reporting code, IATA code, DOT id, first and last flight, flight count | 0 is `UNKNOWN`. |
| `dim_airport` | `airport_key` | airport code, city, state | One row per airport; referenced twice by the transaction fact. |
| `dim_route` | `route_key` | route code (`JFK-LAX`), origin, destination, distance, distance band | Band edges: 500, 1000, 1500 miles. |
| `dim_aircraft` | `aircraft_key` | tail number, first seen, last seen, flight count | Missing tail numbers are the member `NOT REPORTED`. |
| `dim_cancellation_reason` | `reason_key` | code, description | A carrier, B weather, C national air system, D security; 0 means not cancelled. |

## marts

| Mart | Grain | Measures |
| --- | --- | --- |
| `mart_airline_performance` | airline | flights, cancelled, late 15+, on-time %, average arrival delay, average air time |
| `mart_delay_causes` | cause | delay minutes and share of total |
| `mart_route_performance` | route (30+ flights) | flights, cancellations, on-time %, average arrival delay |
| `mart_airport_activity` | airport | departures, arrivals, average arrival delay, on-time departure % |
| `mart_lifecycle_funnel` | milestone | flights reached, % of all flights, average delay and taxi times, average minutes from scheduled departure |
| `mart_kpi_summary` | one row | flights, airlines, airports, routes, cancellations, diversions, late 15+, on-time %, average delay, total miles |
