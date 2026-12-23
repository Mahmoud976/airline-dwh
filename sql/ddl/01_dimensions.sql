-- Dimensions. Portable SQL: the same statements run on DuckDB, PostgreSQL and
-- SQL Server (swap TIMESTAMP for DATETIME2 and BOOLEAN for BIT).
CREATE SCHEMA IF NOT EXISTS warehouse;

CREATE OR REPLACE TABLE warehouse.dim_date (
    date_key     INTEGER PRIMARY KEY,
    full_date    DATE    NOT NULL,
    year_num     INTEGER NOT NULL,
    quarter_num  VARCHAR NOT NULL,
    month_num    INTEGER NOT NULL,
    month_name   VARCHAR NOT NULL,
    year_month   VARCHAR NOT NULL,
    day_of_week  INTEGER NOT NULL,
    day_name     VARCHAR NOT NULL,
    is_weekend   BOOLEAN NOT NULL
);

CREATE OR REPLACE TABLE warehouse.dim_airline (
    airline_key INTEGER PRIMARY KEY,
    Reporting_Airline VARCHAR NOT NULL,
    iata_code   VARCHAR,
    dot_id      VARCHAR,
    first_flight TIMESTAMP,
    last_flight  TIMESTAMP,
    flights      INTEGER NOT NULL
);

-- One airport dimension, referenced twice by the fact table: origin and
-- destination. This is role playing, and it is why the fact carries two keys.
CREATE OR REPLACE TABLE warehouse.dim_airport (
    airport_key INTEGER PRIMARY KEY,
    airport_code VARCHAR NOT NULL,
    city        VARCHAR,
    state       VARCHAR
);

CREATE OR REPLACE TABLE warehouse.dim_route (
    route_key     INTEGER PRIMARY KEY,
    route_code    VARCHAR NOT NULL,
    origin        VARCHAR NOT NULL,
    dest          VARCHAR NOT NULL,
    distance      DOUBLE,
    distance_band VARCHAR
);

CREATE OR REPLACE TABLE warehouse.dim_aircraft (
    aircraft_key INTEGER PRIMARY KEY,
    tail_number  VARCHAR NOT NULL,
    first_seen   TIMESTAMP,
    last_seen    TIMESTAMP,
    flights      INTEGER NOT NULL
);

CREATE OR REPLACE TABLE warehouse.dim_cancellation_reason (
    reason_key  INTEGER PRIMARY KEY,
    reason_code VARCHAR NOT NULL,
    description VARCHAR NOT NULL
);
