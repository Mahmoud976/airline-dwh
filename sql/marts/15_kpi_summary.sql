CREATE OR REPLACE TABLE marts.mart_kpi_summary AS
SELECT COUNT(*) AS flights,
       COUNT(DISTINCT airline_key) AS airlines,
       COUNT(DISTINCT origin_airport_key) AS airports,
       COUNT(DISTINCT route_key) AS routes,
       SUM(CASE WHEN is_cancelled THEN 1 ELSE 0 END) AS cancelled,
       SUM(CASE WHEN is_diverted THEN 1 ELSE 0 END) AS diverted,
       SUM(CASE WHEN is_arr_del15 THEN 1 ELSE 0 END) AS late_15,
       ROUND(100.0 * SUM(CASE WHEN NOT is_cancelled AND NOT is_arr_del15 THEN 1 ELSE 0 END) / COUNT(*), 2) AS on_time_pct,
       ROUND(AVG(CASE WHEN NOT is_cancelled THEN arr_delay_min END), 2) AS avg_arr_delay_min,
       ROUND(SUM(distance) / 1e6, 1) AS total_distance_million_miles
FROM warehouse.fact_flight_segment;
