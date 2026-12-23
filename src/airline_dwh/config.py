"""Paths, source URL and the columns this project reads."""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("AIRLINE_DWH_DATA", REPO_ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"
SAMPLE_DIR = DATA_DIR / "sample"
REPORTS_DIR = Path(os.environ.get("AIRLINE_DWH_REPORTS", REPO_ROOT / "reports"))
SQL_DIR = REPO_ROOT / "sql"
DB_PATH = Path(os.environ.get("AIRLINE_DWH_DB", DATA_DIR / "airline.duckdb"))
SAMPLE_CSV = SAMPLE_DIR / "flights_sample.csv.gz"

DEFAULT_YEAR = 2024
DEFAULT_MONTH = 1
BTS_URL = (
    "https://transtats.bts.gov/PREZIP/"
    "On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{year}_{month}.zip"
)

# 38 of the 110 published columns: everything the model needs, nothing else.
USECOLS = [
    "FlightDate",
    "Reporting_Airline",
    "DOT_ID_Reporting_Airline",
    "IATA_CODE_Reporting_Airline",
    "Tail_Number",
    "Flight_Number_Reporting_Airline",
    "Origin",
    "OriginCityName",
    "OriginState",
    "Dest",
    "DestCityName",
    "DestState",
    "CRSDepTime",
    "DepTime",
    "DepDelay",
    "DepDelayMinutes",
    "DepDel15",
    "TaxiOut",
    "WheelsOff",
    "WheelsOn",
    "TaxiIn",
    "CRSArrTime",
    "ArrTime",
    "ArrDelay",
    "ArrDelayMinutes",
    "ArrDel15",
    "Cancelled",
    "CancellationCode",
    "Diverted",
    "CRSElapsedTime",
    "ActualElapsedTime",
    "AirTime",
    "Distance",
    "CarrierDelay",
    "WeatherDelay",
    "NASDelay",
    "SecurityDelay",
    "LateAircraftDelay",
]


def ensure_dirs() -> None:
    for path in (RAW_DIR, SAMPLE_DIR, REPORTS_DIR):
        path.mkdir(parents=True, exist_ok=True)
