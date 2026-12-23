CREATE OR REPLACE TABLE marts.mart_airline_performance AS
SELECT a.Reporting_Airline AS airline,
       a.iata_code,
       COUNT(*) AS flights,
       SUM(CASE WHEN f.is_cancelled THEN 1 ELSE 0 END) AS cancelled,
       SUM(CASE WHEN f.is_arr_del15 THEN 1 ELSE 0 END) AS late_15,
       ROUND(100.0 * SUM(CASE WHEN NOT f.is_cancelled AND NOT f.is_arr_del15 THEN 1 ELSE 0 END) / COUNT(*), 2) AS on_time_pct,
       ROUND(AVG(CASE WHEN NOT f.is_cancelled THEN f.arr_delay_min END), 2) AS avg_arr_delay_min,
       ROUND(AVG(CASE WHEN NOT f.is_cancelled THEN f.air_time_min END), 2)  AS avg_air_time_min
FROM warehouse.fact_flight_segment f
JOIN warehouse.dim_airline a USING (airline_key)
GROUP BY 1, 2
ORDER BY flights DESC;
