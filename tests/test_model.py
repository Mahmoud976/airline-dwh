"""Unit tests for the cleaning and modelling rules."""
from __future__ import annotations

import pandas as pd

from airline_dwh import model

BASE = {
    "FlightDate": "2024-01-02",
    "Reporting_Airline": "AA",
    "DOT_ID_Reporting_Airline": "19805",
    "IATA_CODE_Reporting_Airline": "AA",
    "Tail_Number": "N123AA",
    "Flight_Number_Reporting_Airline": "100",
    "Origin": "JFK",
    "OriginCityName": "New York, NY",
    "OriginState": "NY",
    "Dest": "LAX",
    "DestCityName": "Los Angeles, CA",
    "DestState": "CA",
    "CRSDepTime": "0900",
    "DepTime": "0915",
    "DepDelay": "15.00",
    "DepDelayMinutes": "15.00",
    "DepDel15": "1.00",
    "TaxiOut": "20.00",
    "WheelsOff": "0935",
    "WheelsOn": "1215",
    "TaxiIn": "7.00",
    "CRSArrTime": "1230",
    "ArrTime": "1222",
    "ArrDelay": "-8.00",
    "ArrDelayMinutes": "0.00",
    "ArrDel15": "0.00",
    "Cancelled": "0.00",
    "CancellationCode": "",
    "Diverted": "0.00",
    "CRSElapsedTime": "390.00",
    "ActualElapsedTime": "367.00",
    "AirTime": "340.00",
    "Distance": "2475.00",
    "CarrierDelay": "",
    "WeatherDelay": "",
    "NASDelay": "",
    "SecurityDelay": "",
    "LateAircraftDelay": "",
}


def _raw(rows):
    return pd.DataFrame(rows, dtype=str)


def test_hhmm_becomes_minutes_and_2400_is_midnight():
    series = pd.Series(["0000", "0930", "2400", "2359"])
    assert model._hhmm_to_minutes(series).tolist() == [0, 570, 0, 1439]


def test_cancelled_flag_reads_the_numeric_value():
    rows = [dict(BASE), dict(BASE, Flight_Number_Reporting_Airline="101", Cancelled="1.00", CancellationCode="B")]
    df, stats = model.clean(_raw(rows))
    assert stats["cancelled_flights"] == 1


def test_duplicate_flights_are_removed():
    df, stats = model.clean(_raw([dict(BASE), dict(BASE)]))
    assert stats["rows_dropped_duplicate_flights"] == 1
    assert len(df) == 1


def test_route_code_and_flight_key_are_stable():
    df, _ = model.clean(_raw([dict(BASE)]))
    assert df.loc[0, "route_code"] == "JFK-LAX"
    assert len(df.loc[0, "flight_key"]) == 16


def test_missing_tail_number_gets_its_own_member():
    df, _ = model.clean(_raw([dict(BASE, Tail_Number="")]))
    assert df.loc[0, "tail_number"] == "NOT REPORTED"


def test_cancelled_flight_stops_at_the_first_milestone():
    rows = [dict(BASE, Cancelled="1.00", CancellationCode="A", DepTime="", ArrTime="",
                 WheelsOff="", WheelsOn="", TaxiOut="", TaxiIn="", AirTime="", ActualElapsedTime="")]
    df, _ = model.clean(_raw(rows))
    lifecycle = model.build_fact_flight_lifecycle(df)
    assert lifecycle.loc[0, "lifecycle_status"] == "cancelled"
    assert lifecycle.loc[0, "lifecycle_stage_no"] == 0


def test_arrived_flight_reaches_the_last_milestone():
    df, _ = model.clean(_raw([dict(BASE)]))
    lifecycle = model.build_fact_flight_lifecycle(df)
    assert lifecycle.loc[0, "lifecycle_status"] == "arrived"
    assert lifecycle.loc[0, "lifecycle_stage_no"] == 5
    assert bool(lifecycle.loc[0, "has_time_sequence_issue"]) is False


def test_backwards_clock_times_are_flagged_not_dropped():
    df, _ = model.clean(_raw([dict(BASE, WheelsOn="0815", ArrTime="0822")]))
    lifecycle = model.build_fact_flight_lifecycle(df)
    assert bool(lifecycle.loc[0, "has_time_sequence_issue"]) is True


def test_route_month_snapshot_counts_every_flight():
    rows = [dict(BASE), dict(BASE, Flight_Number_Reporting_Airline="200", CRSDepTime="1300",
                             DepTime="1300", WheelsOff="1320", WheelsOn="1600", ArrTime="1607")]
    df, _ = model.clean(_raw(rows))
    dims = {"dim_airline": model.build_dim_airline(df), "dim_route": model.build_dim_route(df)}
    snapshot = model.build_fact_route_month(df, dims)
    assert snapshot["flights"].sum() == 2
    assert set(snapshot.columns) >= {"airline_key", "route_key", "on_time_pct"}
