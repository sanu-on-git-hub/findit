"""Seed PostgreSQL + PostGIS with the canonical Mumbai (BEST, TMT, NMMT) dataset."""
from datetime import timedelta
from pathlib import Path
import sys
from uuid import UUID

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.database import get_engine  # noqa: E402
from app.repositories.transit_repository import (  # noqa: E402
    build_mumbai_seed_store,
    deterministic_uuid,
)


def seed() -> None:
    store = build_mumbai_seed_store()
    engine = get_engine()
    with engine.begin() as conn:
        for op in store.operators.values():
            conn.execute(
                text(
                    """
                    INSERT INTO operators (id, code, name, status)
                    VALUES (:id, :code, :name, :status)
                    ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, status = EXCLUDED.status
                    """
                ),
                {"id": UUID(op.id), "code": op.code, "name": op.name, "status": op.status},
            )
            conn.execute(
                text(
                    """
                    INSERT INTO data_feeds (id, operator_id, feed_type, status, last_success_at)
                    VALUES (:id, :op_id, 'live_gps', :status, :synced_at)
                    ON CONFLICT (id) DO UPDATE SET status = EXCLUDED.status, last_success_at = EXCLUDED.last_success_at
                    """
                ),
                {
                    "id": UUID(deterministic_uuid(f"feed:{op.code}")),
                    "op_id": UUID(op.id),
                    "status": "healthy" if op.live_gps_available else "scheduled_only",
                    "synced_at": op.last_feed_sync_at,
                },
            )

        for stop in store.stops.values():
            op = store.operators[stop.operator_code]
            conn.execute(
                text(
                    """
                    INSERT INTO bus_stops (id, operator_id, external_id, name, location)
                    VALUES (:id, :op_id, :ext_id, :name, ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography)
                    ON CONFLICT (operator_id, external_id) DO UPDATE
                    SET name = EXCLUDED.name, location = EXCLUDED.location
                    """
                ),
                {
                    "id": UUID(stop.id),
                    "op_id": UUID(op.id),
                    "ext_id": stop.external_id,
                    "name": stop.name,
                    "lat": stop.lat,
                    "lng": stop.lng,
                },
            )

        for route in store.routes.values():
            op = store.operators[route.operator_code]
            conn.execute(
                text(
                    """
                    INSERT INTO bus_routes (id, operator_id, external_id, route_number, route_name, direction_name)
                    VALUES (:id, :op_id, :ext_id, :num, :name, :dir)
                    ON CONFLICT (operator_id, external_id) DO UPDATE
                    SET route_number = EXCLUDED.route_number, route_name = EXCLUDED.route_name, direction_name = EXCLUDED.direction_name
                    """
                ),
                {
                    "id": UUID(route.id),
                    "op_id": UUID(op.id),
                    "ext_id": route.external_id,
                    "num": route.route_number,
                    "name": route.route_name,
                    "dir": route.direction_name,
                },
            )

            trip_id = UUID(deterministic_uuid(f"trip:{route.id}:0600"))
            conn.execute(
                text(
                    """
                    INSERT INTO bus_trips (id, route_id, external_trip_id, service_id, direction_id, headsign)
                    VALUES (:id, :route_id, :ext_trip, 'DAILY', 0, :headsign)
                    ON CONFLICT (route_id, external_trip_id) DO NOTHING
                    """
                ),
                {
                    "id": trip_id,
                    "route_id": UUID(route.id),
                    "ext_trip": f"{route.external_id}_0600",
                    "headsign": route.direction_name,
                },
            )

            elapsed_min = 0
            for seq, stop_id in enumerate(route.stop_ids, start=1):
                if seq > 1:
                    elapsed_min += route.segment_minutes[seq - 2]
                conn.execute(
                    text(
                        """
                        INSERT INTO trip_stops (trip_id, stop_id, stop_sequence)
                        VALUES (:trip_id, :stop_id, :seq)
                        ON CONFLICT (trip_id, stop_sequence) DO NOTHING
                        """
                    ),
                    {"trip_id": trip_id, "stop_id": UUID(stop_id), "seq": seq},
                )
                dep = timedelta(hours=6, minutes=elapsed_min)
                conn.execute(
                    text(
                        """
                        INSERT INTO stop_times (trip_id, stop_id, stop_sequence, arrival_time, departure_time)
                        VALUES (:trip_id, :stop_id, :seq, :arr, :dep)
                        """
                    ),
                    {"trip_id": trip_id, "stop_id": UUID(stop_id), "seq": seq, "arr": dep, "dep": dep},
                )

    print(
        f"Seeded {len(store.operators)} operators, {len(store.stops)} stops, {len(store.routes)} routes."
    )


if __name__ == "__main__":
    seed()
