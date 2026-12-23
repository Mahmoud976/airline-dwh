CREATE OR REPLACE TABLE marts.mart_route_performance AS
SELECT r.route_code,
       r.origin,
       r.dest,
       r.distance,
       r.distance_band,
       SUM(m.flights) AS flights,
       SUM(m.cancelled) AS cancelled,
       ROUND(100.0 * SUM(m.on_time) / SUM(m.flights), 2) AS on_time_pct,
       ROUND(SUM(m.total_arr_delay) / SUM(m.flights), 2) AS avg_arr_delay_min
FROM warehouse.fact_route_month m
JOIN warehouse.dim_route r USING (route_key)
GROUP BY 1, 2, 3, 4, 5
HAVING SUM(m.flights) >= 30
ORDER BY flights DESC;
