-- Delay minutes by cause. BTS fills the five cause columns only for flights
-- delayed 15 minutes or more, which is why they are summed rather than averaged.
CREATE OR REPLACE TABLE marts.mart_delay_causes AS
WITH unpivoted AS (
    SELECT 'Carrier' AS cause, carrier_delay_min AS minutes FROM warehouse.fact_flight_segment
    UNION ALL SELECT 'Weather', weather_delay_min FROM warehouse.fact_flight_segment
    UNION ALL SELECT 'National Air System', nas_delay_min FROM warehouse.fact_flight_segment
    UNION ALL SELECT 'Security', security_delay_min FROM warehouse.fact_flight_segment
    UNION ALL SELECT 'Late aircraft', late_aircraft_delay_min FROM warehouse.fact_flight_segment
)
SELECT cause,
       ROUND(SUM(minutes), 0) AS delay_minutes,
       ROUND(100.0 * SUM(minutes) / (SELECT SUM(minutes) FROM unpivoted), 2) AS share_pct
FROM unpivoted
GROUP BY 1
ORDER BY delay_minutes DESC;
