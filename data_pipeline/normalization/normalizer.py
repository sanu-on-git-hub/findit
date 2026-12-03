from dataclasses import dataclass


@dataclass(frozen=True)
class NormalizedStop:
    operator_code: str
    external_id: str
    name: str
    lat: float
    lng: float


def normalize_gtfs_stop(operator_code: str, raw: dict) -> NormalizedStop:
    """Normalize a GTFS stops.txt row into TRACKER's operator-scoped schema."""
    return NormalizedStop(
        operator_code=operator_code.upper().strip(),
        external_id=str(raw["stop_id"]).strip(),
        name=" ".join(str(raw["stop_name"]).split()),
        lat=float(raw["stop_lat"]),
        lng=float(raw["stop_lon"]),
    )
