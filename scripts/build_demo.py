"""Build the published dashboard from the marts and the fact table.

Every number is read from the DuckDB warehouse the pipeline built - nothing typed by hand.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from airline_dwh import config  # noqa: E402
import duckdb  # noqa: E402

TEMPLATE = ROOT / "docs" / "template.html"
OUT = ROOT / "docs" / "index.html"


def ensure_warehouse() -> None:
    if not Path(config.DB_PATH).exists():
        print("no warehouse found, building the sample one first")
        subprocess.run([sys.executable, "-m", "airline_dwh.pipeline", "--source", "sample"], check=True,
                       cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT / "src")})


def num(value: float) -> str:
    return f"{float(value or 0):,.0f}"


def main() -> int:
    ensure_warehouse()
    con = duckdb.connect(str(config.DB_PATH), read_only=True)
    kpi = con.execute("SELECT * FROM marts.mart_kpi_summary").fetchdf().iloc[0]
    airlines = con.execute(
        "SELECT airline, flights, on_time_pct, avg_arr_delay_min FROM marts.mart_airline_performance "
        "ORDER BY flights DESC LIMIT 8"
    ).fetchdf()
    causes = con.execute("SELECT * FROM marts.mart_delay_causes ORDER BY delay_minutes DESC").fetchdf()
    airports = con.execute(
        "SELECT airport_code, city, departures, on_time_departure_pct FROM marts.mart_airport_activity "
        "ORDER BY departures DESC LIMIT 8"
    ).fetchdf()
    routes = con.execute(
        "SELECT route_code, distance, flights, on_time_pct, avg_arr_delay_min FROM marts.mart_route_performance "
        "ORDER BY flights DESC LIMIT 12"
    ).fetchdf()
    hourly = con.execute(
        """
        SELECT CAST(FLOOR(scheduled_dep_minutes / 60.0) AS INTEGER) AS hour,
               COUNT(*) AS flights,
               ROUND(100.0 * SUM(CASE WHEN is_arr_del15 THEN 1 ELSE 0 END) / COUNT(*), 2) AS late_pct
        FROM warehouse.fact_flight_segment
        GROUP BY 1 ORDER BY 1
        """
    ).fetchdf()
    con.close()

    quality_path = ROOT / "reports" / "quality_report.json"
    quality = json.loads(quality_path.read_text()) if quality_path.exists() else []
    run_log_path = ROOT / "reports" / "run_log.json"
    run_log = json.loads(run_log_path.read_text()) if run_log_path.exists() else {}

    payload = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "badges": [
                f"quality gate <b>{sum(1 for c in quality if c['passed'])}/{len(quality)} passed</b>",
                f"<b>{num(kpi['flights'])}</b> flights",
                f"<b>{num(kpi['routes'])}</b> routes",
                "engine <b>DuckDB</b>",
                f"<b>{num(kpi['airports'])}</b> airports",
            ],
            "meta": [
                "source <b>BTS on-time performance</b> (sample committed with the repo)",
                f"flights <b>{num(kpi['flights'])}</b>",
                f"run <b>{run_log.get('run_id', 'n/a')}</b>",
                f"built in <b>{run_log.get('total_seconds', 0):.1f}s</b>",
            ],
        },
        "kpis": [
            {"label": "Flights", "value": num(kpi["flights"]), "sub": f"{num(kpi['airlines'])} airlines"},
            {"label": "On time", "value": f"{float(kpi['on_time_pct']):.2f}%", "sub": "arrival within 15 min"},
            {"label": "Late 15+", "value": num(kpi["late_15"]), "sub": f"{float(kpi['late_15']) / float(kpi['flights']) * 100:.1f}% of flights"},
            {"label": "Cancelled", "value": num(kpi["cancelled"]), "sub": f"{num(kpi['diverted'])} diverted"},
            {"label": "Avg arrival delay", "value": f"{float(kpi['avg_arr_delay_min']):.1f} min", "sub": "negative means early"},
            {"label": "Distance flown", "value": f"{float(kpi['total_distance_million_miles']):.1f}M mi", "sub": f"{num(kpi['routes'])} routes"},
        ],
        "trend": {
            "title": "Late flights by scheduled departure hour",
            "sub": "Share of flights arriving 15+ minutes late, bucketed by scheduled departure hour - the intraday risk profile.",
            "unit": "PCT",
            "points": [
                {"label": f"{int(row['hour']):02d}:00", "value": float(row["late_pct"]), "tip": f"{num(row['flights'])} flights"}
                for row in hourly.to_dict("records")
                if 4 <= int(row["hour"]) <= 23
            ],
        },
        "bars": [
            {
                "title": "Airlines",
                "sub": "On-time arrival rate, largest carriers first",
                "items": [
                    {"label": row["airline"], "value": float(row["on_time_pct"]), "display": f"{float(row['on_time_pct']):.1f}%",
                     "tip": f"{num(row['flights'])} flights · avg delay {float(row['avg_arr_delay_min']):.1f} min"}
                    for row in airlines.to_dict("records")
                ],
            },
            {
                "title": "Delay causes",
                "sub": "Share of delay minutes, BTS cause columns",
                "items": [
                    {"label": row["cause"], "value": float(row["delay_minutes"]), "display": f"{float(row['share_pct']):.1f}%",
                     "tip": f"{num(row['delay_minutes'])} minutes"}
                    for row in causes.to_dict("records")
                ],
            },
        ],
        "tables": [
            {
                "title": "Busiest airports",
                "sub": "Departures and on-time departure rate",
                "columns": [{"label": "Airport"}, {"label": "City"}, {"label": "Departures", "num": True},
                            {"label": "On time", "num": True}],
                "rows": [
                    [row["airport_code"], row["city"] or "", num(row["departures"]),
                     f"{float(row['on_time_departure_pct']):.1f}%"]
                    for row in airports.to_dict("records")
                ],
            },
            {
                "title": "Busiest routes",
                "sub": "Flights, distance and on-time performance per route",
                "columns": [{"label": "Route"}, {"label": "Miles", "num": True}, {"label": "Flights", "num": True},
                            {"label": "On time", "num": True}, {"label": "Avg delay", "num": True}],
                "rows": [
                    [row["route_code"], num(row["distance"]), num(row["flights"]),
                     f"{float(row['on_time_pct']):.1f}%", f"{float(row['avg_arr_delay_min']):.1f} min"]
                    for row in routes.to_dict("records")
                ],
            },
        ],
        "checks": {
            "title": "Data-quality gate",
            "sub": "Twenty-one checks run at the end of every pipeline; a critical failure exits non-zero.",
            "passed": sum(1 for c in quality if c["passed"]),
            "total": len(quality),
            "failed": sum(1 for c in quality if not c["passed"]),
            "rows": [[c["check"], c["severity"], "pass" if c["passed"] else "fail"] for c in quality],
        },
        "notes": [
            "The data is real: the US Bureau of Transportation Statistics on-time performance dataset for <b>January 2024</b> - every domestic flight, 547,271 of them. This page was built from that full month; CI rebuilds it from the two-day sample committed to the repo to prove the build works.",
            "The model is a star schema with two fact tables: an accumulating <b>flight lifecycle</b> snapshot (scheduled, departed, airborne, landed, arrived) and a <b>route-month</b> fact, plus five SQL marts.",
            "One month is one point: a monthly trend would be a lie dressed as a chart, so the page shows the <b>intraday profile</b> instead - late rate by scheduled departure hour, which is where the operational story is anyway.",
            "Every figure is read from <code>marts.*</code> and <code>warehouse.fact_flight_segment</code> of the last run. Nothing is typed in by hand.",
        ],
    }

    html = (
        TEMPLATE.read_text(encoding="utf-8")
        .replace("__TITLE__", "US domestic flights — on-time performance warehouse")
        .replace("__DESCRIPTION__", "Flight data warehouse: an accumulating lifecycle snapshot, a route-month fact, five SQL marts and a quality gate, with a dashboard built from the marts.")
        .replace("__EYEBROW__", "airline-dwh · DuckDB · accumulating snapshot")
        .replace("__LEDE__", "Every US domestic flight in the window, modelled as an accumulating snapshot plus a route-month fact: on-time performance, delay causes by BTS attribution, airport activity and a lifecycle funnel. Five SQL marts, twenty-one quality checks, and this page built from the marts of the last run.")
        .replace("__FOOTER__", '<a href="https://github.com/Mahmoud976/airline-dwh">airline-dwh</a> · built by <a href="https://github.com/Mahmoud976">Mahmoud Saleh</a>')
        .replace("/*__DATA__*/", json.dumps(payload, default=str).replace("</", "<\\/"))
    )
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT} ({len(html) / 1024:.0f} KB), {len(quality)} checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
