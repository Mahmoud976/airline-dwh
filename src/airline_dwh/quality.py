"""Data quality: checks that fail the run when the model stops making sense."""
from __future__ import annotations

from dataclasses import dataclass

import duckdb

from .logging_utils import get_logger

log = get_logger("airline_dwh.quality")


@dataclass(frozen=True)
class Check:
    name: str
    sql: str
    expectation: str
    severity: str = "critical"
    min_value: int | None = None
    max_value: int | None = None
    detail: str = ""

    def evaluate(self, con: duckdb.DuckDBPyConnection) -> "CheckResult":
        value = int(con.execute(self.sql).fetchone()[0] or 0)
        if self.expectation == "zero":
            passed = value == 0
        elif self.expectation == "min":
            passed = value >= (self.min_value or 0)
        else:
            passed = (self.min_value or 0) <= value <= (self.max_value or 0)
        return CheckResult(self.name, self.severity, self.expectation, value, passed, self.detail)


@dataclass
class CheckResult:
    name: str
    severity: str
    expectation: str
    observed: int
    passed: bool
    detail: str = ""

    def as_dict(self) -> dict:
        return {"check": self.name, "severity": self.severity, "expectation": self.expectation,
                "observed": self.observed, "passed": self.passed, "detail": self.detail}


CHECKS: list[Check] = [
    Check("flight_fact_has_rows", "SELECT COUNT(*) FROM warehouse.fact_flight_segment", "min", min_value=1,
          detail="the transaction fact loaded"),
    Check("flight_key_is_unique",
          "SELECT COUNT(*) - COUNT(DISTINCT flight_key) FROM warehouse.fact_flight_segment", "zero",
          detail="one row per operating flight leg"),
    Check("lifecycle_key_is_unique",
          "SELECT COUNT(*) - COUNT(DISTINCT flight_key) FROM warehouse.fact_flight_lifecycle", "zero"),
    Check("all_airline_keys_valid",
          "SELECT COUNT(*) FROM warehouse.fact_flight_segment f ANTI JOIN warehouse.dim_airline d ON f.airline_key = d.airline_key",
          "zero"),
    Check("all_origin_keys_valid",
          "SELECT COUNT(*) FROM warehouse.fact_flight_segment f ANTI JOIN warehouse.dim_airport d ON f.origin_airport_key = d.airport_key",
          "zero"),
    Check("all_dest_keys_valid",
          "SELECT COUNT(*) FROM warehouse.fact_flight_segment f ANTI JOIN warehouse.dim_airport d ON f.dest_airport_key = d.airport_key",
          "zero"),
    Check("all_route_keys_valid",
          "SELECT COUNT(*) FROM warehouse.fact_flight_segment f ANTI JOIN warehouse.dim_route d ON f.route_key = d.route_key",
          "zero"),
    Check("all_date_keys_valid",
          "SELECT COUNT(*) FROM warehouse.fact_flight_segment f ANTI JOIN warehouse.dim_date d ON f.date_key = d.date_key",
          "zero"),
    Check("no_negative_flight_times",
          """SELECT COUNT(*) FROM warehouse.fact_flight_segment
             WHERE air_time_min < 0 OR taxi_out_min < 0 OR taxi_in_min < 0 OR distance < 0""",
          "zero"),
    Check("late_flag_matches_delay",
          """SELECT COUNT(*) FROM warehouse.fact_flight_segment
             WHERE NOT is_cancelled AND is_arr_del15 <> (arr_delay_min >= 15)""",
          "zero", detail="the 15-minute flag agrees with the delay measure"),
    Check("lifecycle_status_matches_cancellation",
          """SELECT COUNT(*) FROM warehouse.fact_flight_lifecycle
             WHERE (lifecycle_status = 'cancelled') <> (lifecycle_stage_no = 0)""",
          "zero"),
    Check("time_sequence_issues_are_flagged",
          """SELECT COUNT(*) FROM warehouse.fact_flight_lifecycle
             WHERE lifecycle_status = 'arrived'
               AND wheels_on_ts IS NOT NULL AND actual_dep_ts IS NOT NULL
               AND wheels_on_ts <= actual_dep_ts
               AND NOT has_time_sequence_issue""",
          "zero", detail="every impossible time sequence carries the flag"),
    Check("time_sequence_issue_share_pct",
          """SELECT CAST(ROUND(100.0 * COUNT(*) FILTER (WHERE has_time_sequence_issue) / COUNT(*)) AS INTEGER)
             FROM warehouse.fact_flight_lifecycle WHERE lifecycle_status = 'arrived'""",
          "range", min_value=0, max_value=2, severity="warning",
          detail="a fraction of published rows have clock times that run backwards"),
    Check("scheduled_block_time_is_positive",
          """SELECT COUNT(*) FROM warehouse.fact_flight_lifecycle
             WHERE sched_arr_ts < sched_dep_ts""",
          "zero", detail="the published schedule never arrives before it departs"),
    Check("reconstructed_departures_agree_with_reported_delay",
          """SELECT CAST(ROUND(100.0 * COUNT(*) FILTER (
                   WHERE ABS(date_diff('minute', sched_dep_ts, actual_dep_ts) - dep_delay_min) > 5
             ) / COUNT(*)) AS INTEGER)
             FROM warehouse.fact_flight_lifecycle WHERE lifecycle_status = 'arrived'""",
          "range", min_value=0, max_value=2, severity="warning",
          detail="the rebuilt departure timestamp matches the published departure delay"),
    Check("reconstructed_arrivals_agree_with_reported_delay",
          """SELECT CAST(ROUND(100.0 * COUNT(*) FILTER (
                   WHERE ABS(date_diff('minute', sched_arr_ts, actual_arr_ts) - arr_delay_min) > 5
             ) / COUNT(*)) AS INTEGER)
             FROM warehouse.fact_flight_lifecycle WHERE lifecycle_status = 'arrived'""",
          "range", min_value=0, max_value=2, severity="warning",
          detail="the rebuilt arrival timestamp matches the published arrival delay"),
    Check("route_month_reconciles_to_transaction_fact",
          """SELECT CAST(ROUND(ABS(
                 (SELECT SUM(flights) FROM warehouse.fact_route_month)
               - (SELECT COUNT(*) FROM warehouse.fact_flight_segment))) AS INTEGER)""",
          "zero", detail="the periodic snapshot counts the same flights"),
    Check("route_month_on_time_within_flights",
          "SELECT COUNT(*) FROM warehouse.fact_route_month WHERE on_time > flights", "zero"),
    Check("on_time_pct_in_range",
          "SELECT COUNT(*) FROM marts.mart_airline_performance WHERE on_time_pct < 0 OR on_time_pct > 100", "zero"),
    Check("delay_causes_sum_to_100",
          "SELECT CAST(ROUND(ABS(100 - (SELECT SUM(share_pct) FROM marts.mart_delay_causes))) AS INTEGER)",
          "range", min_value=0, max_value=1, detail="cause shares add up to 100%"),
    Check("marts_are_populated",
          """SELECT SUM(empty) FROM (
                 SELECT COUNT(*) = 0 AS empty FROM marts.mart_airline_performance
                 UNION ALL SELECT COUNT(*) = 0 FROM marts.mart_route_performance
                 UNION ALL SELECT COUNT(*) = 0 FROM marts.mart_airport_activity
                 UNION ALL SELECT COUNT(*) = 0 FROM marts.mart_lifecycle_funnel
                 UNION ALL SELECT COUNT(*) = 0 FROM marts.mart_delay_causes)""",
          "zero"),
]


def checks_for(source: str) -> list[Check]:
    """Same checks for the sample; the sample is one month, so nothing relaxes."""
    return CHECKS


def run_checks(con: duckdb.DuckDBPyConnection, checks: list[Check] | None = None) -> list[CheckResult]:
    results = [check.evaluate(con) for check in (checks or CHECKS)]
    failed = [r for r in results if not r.passed]
    log.info("quality: %s/%s checks passed", len(results) - len(failed), len(results))
    for result in failed:
        log.warning("FAILED [%s] %s (observed=%s)", result.severity, result.name, result.observed)
    return results


def has_critical_failure(results: list[CheckResult]) -> bool:
    return any(not r.passed and r.severity == "critical" for r in results)
