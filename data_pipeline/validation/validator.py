from dataclasses import dataclass

from app.core.geo import is_within_mmr
from app.repositories.transit_repository import InMemoryTransitStore


@dataclass
class ValidationReport:
    valid: bool
    errors: list[str]
    warnings: list[str]
    operators_count: int
    stops_count: int
    routes_count: int


def validate_transit_store(store: InMemoryTransitStore) -> ValidationReport:
    """Validate geographic bounds, route stop references, and segment integrity."""
    errors: list[str] = []
    warnings: list[str] = []

    for stop in store.stops.values():
        if not is_within_mmr(stop.lat, stop.lng):
            errors.append(f"Stop {stop.operator_code}:{stop.external_id} outside Mumbai MMR bounds.")

    for route in store.routes.values():
        if len(route.stop_ids) < 2:
            errors.append(f"Route {route.operator_code}:{route.route_number} has fewer than 2 stops.")
        if len(route.segment_minutes) != max(0, len(route.stop_ids) - 1):
            errors.append(
                f"Route {route.operator_code}:{route.route_number} segment_minutes count mismatch."
            )
        for sid in route.stop_ids:
            if sid not in store.stops:
                errors.append(f"Route {route.route_number} references unknown stop_id {sid}.")

    if not store.live_vehicles:
        warnings.append("No live GPS vehicles currently loaded; scheduled fallback only.")

    return ValidationReport(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        operators_count=len(store.operators),
        stops_count=len(store.stops),
        routes_count=len(store.routes),
    )
