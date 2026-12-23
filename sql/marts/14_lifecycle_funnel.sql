-- The accumulating snapshot read as a funnel. Each row counts the flights that
-- reached that milestone or a later one, which is what makes it a funnel rather
-- than a status breakdown.
CREATE OR REPLACE TABLE marts.mart_lifecycle_funnel AS
WITH stages(status, stage_no) AS (
    VALUES ('scheduled', 1), ('departed', 2), ('airborne', 3), ('landed', 4), ('arrived', 5)
)
SELECT s.status,
       s.stage_no,
       (SELECT COUNT(*) FROM warehouse.fact_flight_lifecycle f WHERE f.lifecycle_stage_no >= s.stage_no) AS flights_reached,
       ROUND(100.0 * (SELECT COUNT(*) FROM warehouse.fact_flight_lifecycle f WHERE f.lifecycle_stage_no >= s.stage_no)
             / (SELECT COUNT(*) FROM warehouse.fact_flight_lifecycle), 2) AS pct_of_all_flights,
       (SELECT ROUND(AVG(f.dep_delay_min), 2) FROM warehouse.fact_flight_lifecycle f WHERE f.lifecycle_stage_no >= s.stage_no) AS avg_dep_delay_min,
       (SELECT ROUND(AVG(f.taxi_out_min), 2)  FROM warehouse.fact_flight_lifecycle f WHERE f.lifecycle_stage_no >= s.stage_no) AS avg_taxi_out_min,
       (SELECT ROUND(AVG(f.air_time_min), 2)  FROM warehouse.fact_flight_lifecycle f WHERE f.lifecycle_stage_no >= s.stage_no) AS avg_air_time_min,
       (SELECT ROUND(AVG(f.taxi_in_min), 2)   FROM warehouse.fact_flight_lifecycle f WHERE f.lifecycle_stage_no >= s.stage_no) AS avg_taxi_in_min,
       (SELECT ROUND(AVG(f.arr_delay_min), 2) FROM warehouse.fact_flight_lifecycle f WHERE f.lifecycle_stage_no >= s.stage_no) AS avg_arr_delay_min,
       (SELECT ROUND(AVG(date_diff('minute', f.sched_dep_ts,
                  CASE s.stage_no WHEN 1 THEN f.sched_dep_ts WHEN 2 THEN f.actual_dep_ts
                                  WHEN 3 THEN f.wheels_off_ts WHEN 4 THEN f.wheels_on_ts
                                  ELSE f.actual_arr_ts END)), 1)
        FROM warehouse.fact_flight_lifecycle f WHERE f.lifecycle_stage_no >= s.stage_no) AS avg_minutes_from_scheduled_departure
FROM stages s
ORDER BY s.stage_no;
