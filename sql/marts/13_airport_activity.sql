-- Airport activity, resolving both roles of the airport dimension.
CREATE OR REPLACE TABLE marts.mart_airport_activity AS
WITH departures AS (
    SELECT origin_airport_key AS airport_key,
           COUNT(*) AS departures,
           SUM(CASE WHEN NOT is_cancelled AND NOT is_arr_del15 THEN 1 ELSE 0 END) AS on_time_departures
    FROM warehouse.fact_flight_segment GROUP BY 1
),
arrivals AS (
    SELECT dest_airport_key AS airport_key,
           COUNT(*) AS arrivals,
           ROUND(AVG(CASE WHEN NOT is_cancelled THEN arr_delay_min END), 2) AS avg_arr_delay_min
    FROM warehouse.fact_flight_segment GROUP BY 1
)
SELECT a.airport_code, a.city, a.state,
       COALESCE(d.departures, 0) AS departures,
       COALESCE(ar.arrivals, 0)  AS arrivals,
       COALESCE(ar.avg_arr_delay_min, 0) AS avg_arr_delay_min,
       ROUND(100.0 * d.on_time_departures / NULLIF(d.departures, 0), 2) AS on_time_departure_pct
FROM warehouse.dim_airport a
LEFT JOIN departures d USING (airport_key)
LEFT JOIN arrivals ar USING (airport_key)
WHERE a.airport_key > 0
ORDER BY departures DESC;
