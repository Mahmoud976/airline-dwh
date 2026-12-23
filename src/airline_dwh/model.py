"""Model: clean the flight records and build three kinds of fact table.

Three fact types, each answering a different question:

* ``fact_flight_segment``   transaction grain: one operating flight leg.
* ``fact_route_month``      periodic snapshot: airline x route x month.
* ``fact_flight_lifecycle`` accumulating snapshot: one flight, one column per
  milestone (scheduled -> departed -> wheels off -> wheels on -> arrived),
  which is how an operations team watches a flight progress.
"""
from __future__ import annotations

import hashlib
import re

import pandas as pd

from .logging_utils import get_logger

log = get_logger("airline_dwh.model")

CANCELLATION_REASONS = {
    "A": "Carrier",
    "B": "Weather",
    "C": "National Air System",
    "D": "Security",
}
UNKNOWN_KEY = 0
NUMERIC_COLUMNS = [
    "DepDelay", "DepDelayMinutes", "DepDel15", "TaxiOut", "TaxiIn", "ArrDelay",
    "ArrDelayMinutes", "ArrDel15", "CRSElapsedTime", "ActualElapsedTime", "AirTime",
    "Distance", "CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay",
    "LateAircraftDelay",
]
def _with_placeholder(placeholder: pd.DataFrame, dim: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Prepend a technical default member without changing the dimension dtypes."""
    placeholder = placeholder.astype({c: dim[c].dtype for c in placeholder.columns if c in dim.columns})
    return pd.concat([placeholder, dim], ignore_index=True)[columns]


FLIGHT_KEY = ["FlightDate", "Reporting_Airline", "Flight_Number_Reporting_Airline", "Origin", "Dest", "CRSDepTime"]


def _hhmm_to_minutes(series: pd.Series) -> pd.Series:
    """BTS writes clock times as HHMM strings; 2400 means midnight."""
    values = pd.to_numeric(series, errors="coerce")
    minutes = (values // 100) * 60 + (values % 100)
    return minutes.where(minutes < 1440, 0)


def _timestamp(frame: pd.DataFrame, date: pd.Series, minutes: pd.Series) -> pd.Series:
    return date + pd.to_timedelta(minutes, unit="m")


def clean(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Type the raw month and derive the flags the model needs."""
    stats: dict[str, int] = {}
    df = raw.copy()
    stats["rows_extracted"] = len(df)

    df["FlightDate"] = pd.to_datetime(df["FlightDate"], errors="coerce").dt.normalize()
    for column in ["Reporting_Airline", "Origin", "Dest", "Tail_Number", "Flight_Number_Reporting_Airline",
                   "OriginCityName", "OriginState", "DestCityName", "DestState", "CancellationCode",
                   "DOT_ID_Reporting_Airline", "IATA_CODE_Reporting_Airline"]:
        df[column] = df[column].astype("string").str.strip()

    for column in NUMERIC_COLUMNS:
        df[column] = pd.to_numeric(df[column], errors="coerce")

    before = len(df)
    df = df.dropna(subset=["FlightDate", "Reporting_Airline", "Origin", "Dest"])
    df = df[df["FlightDate"].notna()]
    stats["rows_dropped_missing_keys"] = before - len(df)

    # BTS writes these flags as 0.00 / 1.00, so they are read as numbers, not text.
    df["is_cancelled"] = pd.to_numeric(df["Cancelled"], errors="coerce").fillna(0).eq(1)
    df["is_diverted"] = pd.to_numeric(df["Diverted"], errors="coerce").fillna(0).eq(1)
    df["is_arr_del15"] = pd.to_numeric(df["ArrDel15"], errors="coerce").fillna(0).eq(1)
    df["cancellation_reason_code"] = df["CancellationCode"].where(df["is_cancelled"])
    # A missing tail number is its own member, not the technical placeholder.
    df["tail_number"] = df["Tail_Number"].replace("", pd.NA).fillna("NOT REPORTED")

    before = len(df)
    df = df.drop_duplicates(subset=FLIGHT_KEY, keep="first")
    stats["rows_dropped_duplicate_flights"] = before - len(df)

    # Milestone timestamps. BTS gives clock times without a date, so a flight
    # that lands after midnight has to be rolled forward; the delay measures
    # come from the file itself, and a quality check proves the two agree.
    sched_dep_min = _hhmm_to_minutes(df["CRSDepTime"])
    sched_arr_min = _hhmm_to_minutes(df["CRSArrTime"])
    act_dep_min = _hhmm_to_minutes(df["DepTime"])
    act_arr_min = _hhmm_to_minutes(df["ArrTime"])
    wheels_off_min = _hhmm_to_minutes(df["WheelsOff"])
    wheels_on_min = _hhmm_to_minutes(df["WheelsOn"])

    day = df["FlightDate"]
    df["sched_dep_ts"] = _timestamp(df, day, sched_dep_min)
    sched_arr = _timestamp(df, day, sched_arr_min)
    df["sched_arr_ts"] = sched_arr.where(sched_arr >= df["sched_dep_ts"], sched_arr + pd.Timedelta(days=1))

    act_dep = _timestamp(df, day, act_dep_min)
    act_dep = act_dep.where(act_dep >= df["sched_dep_ts"] - pd.Timedelta(hours=12), act_dep + pd.Timedelta(days=1))
    df["actual_dep_ts"] = act_dep

    wheels_off = _timestamp(df, day, wheels_off_min)
    wheels_off = wheels_off.where(wheels_off >= act_dep - pd.Timedelta(hours=6), wheels_off + pd.Timedelta(days=1))
    df["wheels_off_ts"] = wheels_off

    wheels_on = _timestamp(df, day, wheels_on_min)
    wheels_on = wheels_on.where(wheels_on >= wheels_off - pd.Timedelta(hours=6), wheels_on + pd.Timedelta(days=1))
    df["wheels_on_ts"] = wheels_on

    act_arr = _timestamp(df, day, act_arr_min)
    act_arr = act_arr.where(act_arr >= wheels_on - pd.Timedelta(hours=6), act_arr + pd.Timedelta(days=1))
    df["actual_arr_ts"] = act_arr

    df["month_key"] = df["FlightDate"].dt.strftime("%Y%m").astype("int64")
    df["route_code"] = df["Origin"].astype(str) + "-" + df["Dest"].astype(str)
    df["flight_key"] = [
        hashlib.md5("|".join(map(str, row)).encode()).hexdigest()[:16]
        for row in df[FLIGHT_KEY].itertuples(index=False, name=None)
    ]

    stats["rows_clean"] = len(df)
    stats["cancelled_flights"] = int(df["is_cancelled"].sum())
    stats["diverted_flights"] = int(df["is_diverted"].sum())
    stats["late_arrivals_15m"] = int(df["is_arr_del15"].sum())
    log.info("clean: %s flights, %s cancelled, %s late by 15+ minutes",
             f"{stats['rows_clean']:,}", f"{stats['cancelled_flights']:,}", f"{stats['late_arrivals_15m']:,}")
    return df, stats


def build_dim_date(df: pd.DataFrame) -> pd.DataFrame:
    days = pd.date_range(df["FlightDate"].min(), df["FlightDate"].max(), freq="D")
    dim = pd.DataFrame({"full_date": days})
    dim["date_key"] = dim["full_date"].dt.strftime("%Y%m%d").astype("int64")
    dim["year_num"] = dim["full_date"].dt.year
    dim["quarter_num"] = "Q" + dim["full_date"].dt.quarter.astype(str)
    dim["month_num"] = dim["full_date"].dt.month
    dim["month_name"] = dim["full_date"].dt.strftime("%B")
    dim["year_month"] = dim["full_date"].dt.strftime("%Y-%m")
    dim["day_of_week"] = dim["full_date"].dt.isocalendar().day.astype(int)
    dim["day_name"] = dim["full_date"].dt.strftime("%A")
    dim["is_weekend"] = dim["day_of_week"].isin([6, 7])
    return dim


def build_dim_airline(df: pd.DataFrame) -> pd.DataFrame:
    dim = (
        df.groupby("Reporting_Airline")
        .agg(
            iata_code=("IATA_CODE_Reporting_Airline", "last"),
            dot_id=("DOT_ID_Reporting_Airline", "last"),
            first_flight=("FlightDate", "min"),
            last_flight=("FlightDate", "max"),
            flights=("flight_key", "count"),
        )
        .reset_index()
        .sort_values("Reporting_Airline")
        .reset_index(drop=True)
    )
    dim["airline_key"] = range(1, len(dim) + 1)
    placeholder = pd.DataFrame([{
        "airline_key": UNKNOWN_KEY, "Reporting_Airline": "UNKNOWN", "iata_code": "UNKNOWN",
        "dot_id": "UNKNOWN", "first_flight": pd.NaT, "last_flight": pd.NaT, "flights": 0,
    }])
    return _with_placeholder(
        placeholder, dim,
        ["airline_key", "Reporting_Airline", "iata_code", "dot_id", "first_flight", "last_flight", "flights"],
    )


def build_dim_airport(df: pd.DataFrame) -> pd.DataFrame:
    """One airport dimension, referenced twice from the fact table (role playing)."""
    origins = df[["Origin", "OriginCityName", "OriginState"]].rename(
        columns={"Origin": "airport_code", "OriginCityName": "city", "OriginState": "state"}
    )
    dests = df[["Dest", "DestCityName", "DestState"]].rename(
        columns={"Dest": "airport_code", "DestCityName": "city", "DestState": "state"}
    )
    dim = (
        pd.concat([origins, dests], ignore_index=True)
        .dropna(subset=["airport_code"])
        .drop_duplicates("airport_code", keep="last")
        .sort_values("airport_code")
        .reset_index(drop=True)
    )
    dim["airport_key"] = range(1, len(dim) + 1)
    placeholder = pd.DataFrame([{"airport_key": UNKNOWN_KEY, "airport_code": "UNKNOWN", "city": "UNKNOWN", "state": "UNKNOWN"}])
    return _with_placeholder(placeholder, dim, ["airport_key", "airport_code", "city", "state"])


def build_dim_route(df: pd.DataFrame) -> pd.DataFrame:
    dim = (
        df.groupby("route_code")
        .agg(origin=("Origin", "last"), dest=("Dest", "last"), distance=("Distance", "mean"))
        .reset_index()
        .sort_values("route_code")
        .reset_index(drop=True)
    )
    dim["distance"] = dim["distance"].round(0)
    dim["distance_band"] = pd.cut(
        dim["distance"], bins=[0, 500, 1000, 1500, 100000], labels=["under 500 mi", "500-1000 mi", "1000-1500 mi", "over 1500 mi"]
    ).astype("string").fillna("unknown")
    dim["route_key"] = range(1, len(dim) + 1)
    placeholder = pd.DataFrame([{"route_key": UNKNOWN_KEY, "route_code": "UNKNOWN", "origin": "UNKNOWN", "dest": "UNKNOWN", "distance": None, "distance_band": "unknown"}])
    return _with_placeholder(
        placeholder, dim, ["route_key", "route_code", "origin", "dest", "distance", "distance_band"]
    )


def build_dim_aircraft(df: pd.DataFrame) -> pd.DataFrame:
    dim = (
        df.groupby("tail_number")
        .agg(first_seen=("FlightDate", "min"), last_seen=("FlightDate", "max"), flights=("flight_key", "count"))
        .reset_index()
        .sort_values("tail_number")
        .reset_index(drop=True)
    )
    dim["aircraft_key"] = range(1, len(dim) + 1)
    placeholder = pd.DataFrame([{"aircraft_key": UNKNOWN_KEY, "tail_number": "UNKNOWN", "first_seen": pd.NaT, "last_seen": pd.NaT, "flights": 0}])
    return _with_placeholder(
        placeholder, dim, ["aircraft_key", "tail_number", "first_seen", "last_seen", "flights"]
    )


def build_dim_cancellation_reason() -> pd.DataFrame:
    rows = [{"reason_key": UNKNOWN_KEY, "reason_code": "UNKNOWN", "description": "Not cancelled"}]
    for index, (code, description) in enumerate(CANCELLATION_REASONS.items(), start=1):
        rows.append({"reason_key": index, "reason_code": code, "description": description})
    return pd.DataFrame(rows)


def build_fact_flight_segment(df: pd.DataFrame, dims: dict[str, pd.DataFrame]) -> pd.DataFrame:
    fact = df.copy()
    fact["date_key"] = fact["FlightDate"].dt.strftime("%Y%m%d").astype("int64")
    fact = fact.merge(dims["dim_airline"][["airline_key", "Reporting_Airline"]], on="Reporting_Airline", how="left")
    fact = fact.merge(dims["dim_airport"][["airport_key", "airport_code"]].rename(
        columns={"airport_key": "origin_airport_key", "airport_code": "Origin"}), on="Origin", how="left")
    fact = fact.merge(dims["dim_airport"][["airport_key", "airport_code"]].rename(
        columns={"airport_key": "dest_airport_key", "airport_code": "Dest"}), on="Dest", how="left")
    fact = fact.merge(dims["dim_route"][["route_key", "route_code"]], on="route_code", how="left")
    fact = fact.merge(dims["dim_aircraft"][["aircraft_key", "tail_number"]], on="tail_number", how="left")
    fact = fact.merge(dims["dim_cancellation_reason"][["reason_key", "reason_code"]],
                      left_on="cancellation_reason_code", right_on="reason_code", how="left")
    fact["reason_key"] = fact["reason_key"].fillna(UNKNOWN_KEY)

    for column in ["airline_key", "origin_airport_key", "dest_airport_key", "route_key", "aircraft_key", "reason_key"]:
        fact[column] = fact[column].fillna(UNKNOWN_KEY).astype("int64")

    out = pd.DataFrame({
        "flight_key": fact["flight_key"],
        "date_key": fact["date_key"],
        "airline_key": fact["airline_key"],
        "origin_airport_key": fact["origin_airport_key"],
        "dest_airport_key": fact["dest_airport_key"],
        "route_key": fact["route_key"],
        "aircraft_key": fact["aircraft_key"],
        "reason_key": fact["reason_key"],
        "flight_number": fact["Flight_Number_Reporting_Airline"],
        "scheduled_dep_minutes": _hhmm_to_minutes(fact["CRSDepTime"]),
        "dep_delay_min": fact["DepDelay"].fillna(0),
        "arr_delay_min": fact["ArrDelay"],
        "taxi_out_min": fact["TaxiOut"],
        "taxi_in_min": fact["TaxiIn"],
        "air_time_min": fact["AirTime"],
        "elapsed_min": fact["CRSElapsedTime"],
        "distance": fact["Distance"],
        "carrier_delay_min": fact["CarrierDelay"].fillna(0),
        "weather_delay_min": fact["WeatherDelay"].fillna(0),
        "nas_delay_min": fact["NASDelay"].fillna(0),
        "security_delay_min": fact["SecurityDelay"].fillna(0),
        "late_aircraft_delay_min": fact["LateAircraftDelay"].fillna(0),
        "is_cancelled": fact["is_cancelled"].astype(bool),
        "is_diverted": fact["is_diverted"].astype(bool),
        "is_arr_del15": fact["is_arr_del15"].astype(bool),
    })
    log.info("fact_flight_segment: %s rows", f"{len(out):,}")
    return out


def build_fact_route_month(df: pd.DataFrame, dims: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Periodic snapshot: one row per airline, route and month.

    The snapshot carries both the surrogate keys (for consistent joins with the
    other facts) and the natural codes (so the row still reads on its own).
    """
    frame = df.copy()
    frame["month_start"] = frame["FlightDate"].dt.to_period("M").dt.to_timestamp()
    frame["on_time"] = (~frame["is_cancelled"]) & (~frame["is_arr_del15"])
    grouped = (
        frame.groupby(["Reporting_Airline", "route_code", "month_start"])
        .agg(
            flights=("flight_key", "count"),
            cancelled=("is_cancelled", "sum"),
            diverted=("is_diverted", "sum"),
            on_time=("on_time", "sum"),
            late_15=("is_arr_del15", "sum"),
            total_arr_delay=("ArrDelay", "sum"),
            avg_arr_delay=("ArrDelay", "mean"),
            avg_distance=("Distance", "mean"),
            delay_carrier=("CarrierDelay", "sum"),
            delay_weather=("WeatherDelay", "sum"),
            delay_nas=("NASDelay", "sum"),
            delay_security=("SecurityDelay", "sum"),
            delay_late_aircraft=("LateAircraftDelay", "sum"),
        )
        .reset_index()
    )
    grouped["on_time_pct"] = (grouped["on_time"] / grouped["flights"]).round(4)
    grouped["cancellation_pct"] = (grouped["cancelled"] / grouped["flights"]).round(4)
    grouped["avg_arr_delay"] = grouped["avg_arr_delay"].round(2)
    grouped["month_key"] = grouped["month_start"].dt.strftime("%Y%m").astype("int64")
    grouped = grouped.rename(columns={"Reporting_Airline": "airline_code"})
    grouped = grouped.merge(
        dims["dim_airline"][["airline_key", "Reporting_Airline"]].rename(columns={"Reporting_Airline": "airline_code"}),
        on="airline_code", how="left",
    )
    grouped = grouped.merge(dims["dim_route"][["route_key", "route_code"]], on="route_code", how="left")
    grouped["airline_key"] = grouped["airline_key"].fillna(UNKNOWN_KEY).astype("int64")
    grouped["route_key"] = grouped["route_key"].fillna(UNKNOWN_KEY).astype("int64")
    grouped = grouped[[
        "airline_key", "route_key", "airline_code", "route_code", "month_key", "month_start",
        "flights", "cancelled", "diverted", "on_time", "late_15", "total_arr_delay",
        "avg_arr_delay", "avg_distance", "delay_carrier", "delay_weather", "delay_nas",
        "delay_security", "delay_late_aircraft", "on_time_pct", "cancellation_pct",
    ]]
    log.info("fact_route_month: %s rows", f"{len(grouped):,}")
    return grouped


def build_fact_flight_lifecycle(df: pd.DataFrame) -> pd.DataFrame:
    """Accumulating snapshot: one row per flight, one column per milestone."""
    frame = df.copy()
    stage = pd.Series("scheduled", index=frame.index, dtype="object")
    stage = stage.mask(frame["actual_dep_ts"].notna(), "departed")
    stage = stage.mask(frame["wheels_off_ts"].notna(), "airborne")
    stage = stage.mask(frame["wheels_on_ts"].notna(), "landed")
    stage = stage.mask(frame["actual_arr_ts"].notna(), "arrived")
    stage = stage.mask(frame["is_cancelled"], "cancelled")
    frame["lifecycle_status"] = stage
    frame["has_time_sequence_issue"] = (
        frame["wheels_on_ts"].notna() & frame["actual_dep_ts"].notna()
        & ((frame["wheels_on_ts"] <= frame["actual_dep_ts"]) | (frame["wheels_off_ts"] > frame["wheels_on_ts"]))
    )
    stage_number = {"scheduled": 1, "departed": 2, "airborne": 3, "landed": 4, "arrived": 5, "cancelled": 0}

    out = pd.DataFrame({
        "flight_key": frame["flight_key"],
        "date_key": frame["FlightDate"].dt.strftime("%Y%m%d").astype("int64"),
        "airline_code": frame["Reporting_Airline"],
        "route_code": frame["route_code"],
        "sched_dep_ts": frame["sched_dep_ts"],
        "sched_arr_ts": frame["sched_arr_ts"],
        "actual_dep_ts": frame["actual_dep_ts"],
        "wheels_off_ts": frame["wheels_off_ts"],
        "wheels_on_ts": frame["wheels_on_ts"],
        "actual_arr_ts": frame["actual_arr_ts"],
        "dep_delay_min": frame["DepDelay"],
        "taxi_out_min": frame["TaxiOut"],
        "air_time_min": frame["AirTime"],
        "taxi_in_min": frame["TaxiIn"],
        "arr_delay_min": frame["ArrDelay"],
        "lifecycle_status": frame["lifecycle_status"],
        "lifecycle_stage_no": frame["lifecycle_status"].map(stage_number).astype("int64"),
        "has_time_sequence_issue": frame["has_time_sequence_issue"].astype(bool),
    })
    log.info("fact_flight_lifecycle: %s rows (%s)", f"{len(out):,}",
             ", ".join(f"{k} {v:,}" for k, v in out["lifecycle_status"].value_counts().items()))
    return out


def build_all(raw: pd.DataFrame) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame], dict]:
    """Return dimensions, facts and cleaning statistics."""
    df, stats = clean(raw)
    dims = {
        "dim_date": build_dim_date(df),
        "dim_airline": build_dim_airline(df),
        "dim_airport": build_dim_airport(df),
        "dim_route": build_dim_route(df),
        "dim_aircraft": build_dim_aircraft(df),
        "dim_cancellation_reason": build_dim_cancellation_reason(),
    }
    facts = {
        "fact_flight_segment": build_fact_flight_segment(df, dims),
        "fact_route_month": build_fact_route_month(df, dims),
        "fact_flight_lifecycle": build_fact_flight_lifecycle(df),
    }
    return dims, facts, stats
