"""Initial PostGIS transit and user schema.

Revision ID: 001_initial_schema
Revises:
Create Date: 2026-11-28
"""
from alembic import op

revision = "001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE EXTENSION IF NOT EXISTS postgis;

        CREATE TABLE operators (
            id UUID PRIMARY KEY,
            code VARCHAR(30) UNIQUE NOT NULL,
            name VARCHAR(150) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'active',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );

        CREATE TABLE bus_stops (
            id UUID PRIMARY KEY,
            operator_id UUID NOT NULL REFERENCES operators(id) ON DELETE CASCADE,
            external_id VARCHAR(100) NOT NULL,
            name VARCHAR(200) NOT NULL,
            location GEOGRAPHY(POINT, 4326) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE(operator_id, external_id)
        );
        CREATE INDEX idx_bus_stops_location ON bus_stops USING GIST(location);

        CREATE TABLE bus_routes (
            id UUID PRIMARY KEY,
            operator_id UUID NOT NULL REFERENCES operators(id) ON DELETE CASCADE,
            external_id VARCHAR(100) NOT NULL,
            route_number VARCHAR(50) NOT NULL,
            route_name VARCHAR(200),
            direction_name VARCHAR(200),
            UNIQUE(operator_id, external_id)
        );
        CREATE INDEX idx_bus_routes_operator_num ON bus_routes(operator_id, route_number);

        CREATE TABLE service_calendars (
            id UUID PRIMARY KEY,
            operator_id UUID NOT NULL REFERENCES operators(id) ON DELETE CASCADE,
            external_service_id VARCHAR(100) NOT NULL,
            monday BOOLEAN NOT NULL DEFAULT FALSE,
            tuesday BOOLEAN NOT NULL DEFAULT FALSE,
            wednesday BOOLEAN NOT NULL DEFAULT FALSE,
            thursday BOOLEAN NOT NULL DEFAULT FALSE,
            friday BOOLEAN NOT NULL DEFAULT FALSE,
            saturday BOOLEAN NOT NULL DEFAULT FALSE,
            sunday BOOLEAN NOT NULL DEFAULT FALSE,
            start_date DATE NOT NULL,
            end_date DATE NOT NULL,
            UNIQUE(operator_id, external_service_id)
        );

        CREATE TABLE service_calendar_exceptions (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            service_calendar_id UUID NOT NULL REFERENCES service_calendars(id) ON DELETE CASCADE,
            exception_date DATE NOT NULL,
            exception_type SMALLINT NOT NULL CHECK (exception_type IN (1, 2)),
            UNIQUE(service_calendar_id, exception_date)
        );

        CREATE TABLE bus_trips (
            id UUID PRIMARY KEY,
            route_id UUID NOT NULL REFERENCES bus_routes(id) ON DELETE CASCADE,
            external_trip_id VARCHAR(100) NOT NULL,
            service_id VARCHAR(100),
            service_calendar_id UUID REFERENCES service_calendars(id),
            direction_id SMALLINT CHECK (direction_id IN (0, 1)),
            headsign VARCHAR(200),
            UNIQUE(route_id, external_trip_id)
        );

        CREATE TABLE trip_stops (
            trip_id UUID NOT NULL REFERENCES bus_trips(id) ON DELETE CASCADE,
            stop_id UUID NOT NULL REFERENCES bus_stops(id) ON DELETE CASCADE,
            stop_sequence INTEGER NOT NULL,
            PRIMARY KEY(trip_id, stop_sequence)
        );
        CREATE INDEX idx_trip_stops_stop ON trip_stops(stop_id, trip_id);

        CREATE TABLE stop_times (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            trip_id UUID NOT NULL REFERENCES bus_trips(id) ON DELETE CASCADE,
            stop_id UUID NOT NULL REFERENCES bus_stops(id) ON DELETE CASCADE,
            stop_sequence INTEGER NOT NULL,
            arrival_time INTERVAL NOT NULL,
            departure_time INTERVAL NOT NULL
        );
        CREATE INDEX idx_stop_times_stop_dep ON stop_times(stop_id, departure_time);
        CREATE INDEX idx_stop_times_trip_seq ON stop_times(trip_id, stop_sequence);

        CREATE TABLE vehicles (
            id UUID PRIMARY KEY,
            operator_id UUID NOT NULL REFERENCES operators(id) ON DELETE CASCADE,
            external_vehicle_id VARCHAR(100) NOT NULL,
            vehicle_number VARCHAR(40),
            trip_id UUID REFERENCES bus_trips(id) ON DELETE SET NULL,
            UNIQUE(operator_id, external_vehicle_id)
        );

        CREATE TABLE current_vehicle_positions (
            vehicle_id UUID PRIMARY KEY REFERENCES vehicles(id) ON DELETE CASCADE,
            trip_id UUID REFERENCES bus_trips(id) ON DELETE SET NULL,
            route_id UUID REFERENCES bus_routes(id) ON DELETE SET NULL,
            location GEOGRAPHY(POINT, 4326) NOT NULL,
            speed_kmh DOUBLE PRECISION,
            heading DOUBLE PRECISION,
            recorded_at TIMESTAMPTZ NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX idx_current_vehicle_location ON current_vehicle_positions USING GIST(location);
        CREATE INDEX idx_current_vehicle_route ON current_vehicle_positions(route_id);

        CREATE TABLE vehicle_positions (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            vehicle_id UUID NOT NULL REFERENCES vehicles(id) ON DELETE CASCADE,
            location GEOGRAPHY(POINT, 4326) NOT NULL,
            recorded_at TIMESTAMPTZ NOT NULL,
            speed_kmh DOUBLE PRECISION,
            heading DOUBLE PRECISION
        );
        CREATE INDEX idx_vehicle_positions_time ON vehicle_positions(vehicle_id, recorded_at DESC);

        CREATE TABLE data_feeds (
            id UUID PRIMARY KEY,
            operator_id UUID NOT NULL REFERENCES operators(id) ON DELETE CASCADE,
            feed_type VARCHAR(30) NOT NULL,
            status VARCHAR(30) NOT NULL,
            last_success_at TIMESTAMPTZ,
            last_error TEXT
        );

        CREATE TABLE users (
            id UUID PRIMARY KEY,
            firebase_uid VARCHAR(128) UNIQUE NOT NULL,
            email VARCHAR(255),
            display_name VARCHAR(120),
            preferred_language VARCHAR(10) NOT NULL DEFAULT 'en',
            notifications_enabled BOOLEAN NOT NULL DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );

        CREATE TABLE saved_places (
            id UUID PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            label VARCHAR(50) NOT NULL,
            place_name VARCHAR(200) NOT NULL,
            location GEOGRAPHY(POINT, 4326) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX idx_saved_places_user ON saved_places(user_id);

        CREATE TABLE journey_history (
            id UUID PRIMARY KEY,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            origin_name VARCHAR(200),
            origin_location GEOGRAPHY(POINT, 4326) NOT NULL,
            destination_name VARCHAR(200) NOT NULL,
            destination_location GEOGRAPHY(POINT, 4326) NOT NULL,
            selected_route_summary JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX idx_journey_history_user_time ON journey_history(user_id, created_at DESC);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS journey_history;
        DROP TABLE IF EXISTS saved_places;
        DROP TABLE IF EXISTS users;
        DROP TABLE IF EXISTS data_feeds;
        DROP TABLE IF EXISTS vehicle_positions;
        DROP TABLE IF EXISTS current_vehicle_positions;
        DROP TABLE IF EXISTS vehicles;
        DROP TABLE IF EXISTS stop_times;
        DROP TABLE IF EXISTS trip_stops;
        DROP TABLE IF EXISTS bus_trips;
        DROP TABLE IF EXISTS service_calendar_exceptions;
        DROP TABLE IF EXISTS service_calendars;
        DROP TABLE IF EXISTS bus_routes;
        DROP TABLE IF EXISTS bus_stops;
        DROP TABLE IF EXISTS operators;
        """
    )
