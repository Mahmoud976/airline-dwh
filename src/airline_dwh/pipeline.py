"""Pipeline entry point: extract -> model -> load -> marts -> quality.

    PYTHONPATH=src python -m airline_dwh.pipeline --source bts --year 2024 --month 1
    PYTHONPATH=src python -m airline_dwh.pipeline --source sample
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import config, extract, load, model, quality
from .logging_utils import get_logger

log = get_logger("airline_dwh.pipeline")


class Timer:
    def __init__(self) -> None:
        self.stages: dict[str, float] = {}
        self._start: dict[str, float] = {}

    def start(self, name: str) -> None:
        self._start[name] = time.perf_counter()

    def stop(self, name: str) -> None:
        self.stages[name] = round(time.perf_counter() - self._start[name], 2)


def run(source: str = "bts", year: int = config.DEFAULT_YEAR, month: int = config.DEFAULT_MONTH,
        db_path: str | Path | None = None, force: bool = False) -> dict:
    timer = Timer()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log.info("run %s | source=%s", run_id, source)

    timer.start("extract")
    raw = extract.extract(year=year, month=month, source=source, force=force)
    timer.stop("extract")

    timer.start("model")
    dims, facts, stats = model.build_all(raw)
    timer.stop("model")

    timer.start("load")
    con = load.connect(db_path)
    load.build_schema(con)
    counts = load.load_all(con, dims, facts)
    timer.stop("load")

    timer.start("marts")
    load.build_marts(con)
    timer.stop("marts")

    timer.start("quality")
    results = quality.run_checks(con, quality.checks_for(source))
    timer.stop("quality")

    kpi = con.execute("SELECT * FROM marts.mart_kpi_summary").fetchdf().iloc[0].to_dict()
    airlines = con.execute(
        "SELECT airline, flights, on_time_pct, avg_arr_delay_min FROM marts.mart_airline_performance LIMIT 5"
    ).fetchdf().to_dict("records")
    causes = con.execute("SELECT * FROM marts.mart_delay_causes").fetchdf().to_dict("records")
    funnel = con.execute("SELECT * FROM marts.mart_lifecycle_funnel").fetchdf().to_dict("records")
    airports = con.execute(
        "SELECT airport_code, city, departures, on_time_departure_pct FROM marts.mart_airport_activity LIMIT 5"
    ).fetchdf().to_dict("records")
    con.close()

    report = {
        "run_id": run_id,
        "source": source,
        "database": str(db_path or config.DB_PATH),
        "stage_seconds": timer.stages,
        "total_seconds": round(sum(timer.stages.values()), 2),
        "cleaning": stats,
        "row_counts": counts,
        "kpis": {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in kpi.items()},
        "top_airlines": airlines,
        "delay_causes": causes,
        "lifecycle_funnel": funnel,
        "busiest_airports": airports,
        "quality": [r.as_dict() for r in results],
        "quality_passed": sum(r.passed for r in results),
        "quality_total": len(results),
        "critical_failures": [r.name for r in results if not r.passed and r.severity == "critical"],
    }

    config.ensure_dirs()
    (config.REPORTS_DIR / "run_log.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (config.REPORTS_DIR / "quality_report.json").write_text(
        json.dumps([r.as_dict() for r in results], indent=2), encoding="utf-8")
    print_summary(report)
    return report


def print_summary(report: dict) -> None:
    kpi = report["kpis"]
    width = 68
    print("\n" + "=" * width)
    print(f" AIRLINE DWH RUN {report['run_id']}  ({report['source']})")
    print("=" * width)
    print(f" flights              {int(kpi['flights']):>12,}")
    print(f" airlines             {int(kpi['airlines']):>12,}")
    print(f" airports             {int(kpi['airports']):>12,}")
    print(f" routes               {int(kpi['routes']):>12,}")
    print(f" cancelled            {int(kpi['cancelled']):>12,}")
    print(f" late by 15+ min      {int(kpi['late_15']):>12,}")
    print(f" on time              {kpi['on_time_pct']:>11.2f}%")
    print(f" average arrival delay{kpi['avg_arr_delay_min']:>11.1f} min")
    print("-" * width)
    print(f" quality checks       {report['quality_passed']}/{report['quality_total']} passed")
    for stage, seconds in report["stage_seconds"].items():
        print(f"   {stage:<18} {seconds:>8.2f}s")
    print(f" total runtime        {report['total_seconds']:>8.2f}s")
    print("=" * width + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the airline data warehouse pipeline")
    parser.add_argument("--source", choices=["bts", "sample"], default="bts")
    parser.add_argument("--year", type=int, default=config.DEFAULT_YEAR)
    parser.add_argument("--month", type=int, default=config.DEFAULT_MONTH)
    parser.add_argument("--db", default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    report = run(source=args.source, year=args.year, month=args.month, db_path=args.db, force=args.force)
    if report["critical_failures"]:
        log.error("critical quality failures: %s", ", ".join(report["critical_failures"]))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
