# TRACKER — Database Design

## 1. Engine & Extensions
- **PostgreSQL 16 + PostGIS 3.4**
- Spatial coordinates stored as `GEOGRAPHY(POINT, 4326)` with `GIST` indexes for accurate meter-based distance queries (`ST_DWithin`, `ST_Distance`).
- All timestamps stored in **UTC** (`TIMESTAMPTZ`); formatted in `Asia/Kolkata` at presentation time.
- GTFS timetable offsets stored as PostgreSQL `INTERVAL` to handle post-midnight trips cleanly (e.g., `25:10:00`).

## 2. Core Entities
- **Transit Static:** `operators`, `bus_stops`, `bus_routes`, `service_calendars`, `service_calendar_exceptions`, `bus_trips`, `trip_stops`, `stop_times`
- **Transit Live & Ingestion:** `vehicles`, `current_vehicle_positions`, `vehicle_positions` (historical), `data_feeds`
- **Users:** `users`, `saved_places`, `journey_history`

See `backend/migrations/versions/001_initial_schema.py` for the canonical Alembic migration.
