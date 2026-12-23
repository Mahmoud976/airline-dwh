"""Business rules the marts must satisfy."""
from __future__ import annotations


def test_delay_cause_shares_add_up(con):
    total = con.execute("SELECT SUM(share_pct) FROM marts.mart_delay_causes").fetchone()[0]
    assert abs(total - 100) < 1


def test_on_time_percentage_is_a_percentage(con):
    bad = con.execute(
        "SELECT COUNT(*) FROM marts.mart_airline_performance WHERE on_time_pct NOT BETWEEN 0 AND 100"
    ).fetchone()[0]
    assert bad == 0


def test_funnel_only_shrinks(con):
    rows = con.execute(
        "SELECT stage_no, flights_reached FROM marts.mart_lifecycle_funnel ORDER BY stage_no"
    ).fetchall()
    counts = [count for _, count in rows]
    assert counts == sorted(counts, reverse=True)


def test_snapshot_reconciles_with_the_transaction_fact(con):
    snapshot = con.execute("SELECT SUM(flights) FROM warehouse.fact_route_month").fetchone()[0]
    fact = con.execute("SELECT COUNT(*) FROM warehouse.fact_flight_segment").fetchone()[0]
    assert snapshot == fact


def test_airport_activity_has_both_roles(con):
    rows = con.execute(
        "SELECT COUNT(*) FROM marts.mart_airport_activity WHERE departures > 0 AND arrivals > 0"
    ).fetchone()[0]
    assert rows > 0
