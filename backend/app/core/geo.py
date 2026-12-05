import math

EARTH_RADIUS_M = 6_371_000.0

# Mumbai Metropolitan Region (MMR) sanity bounding box (Alibaug-Uran to Dahanu-Palghar, Arabian Sea to Karjat/Kasara/Khopoli)
MMR_MIN_LAT = 18.60
MMR_MAX_LAT = 20.05
MMR_MIN_LNG = 72.65
MMR_MAX_LNG = 73.60


def haversine_distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Calculate great-circle distance in meters between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_M * c


def estimate_walk_minutes(distance_m: float, walk_speed_m_per_min: float = 75.0) -> int:
    """Estimate walking time in whole minutes (minimum 1 min for non-zero walks)."""
    if distance_m <= 15:
        return 0
    return max(1, math.ceil(distance_m / walk_speed_m_per_min))


def is_within_mmr(lat: float, lng: float) -> bool:
    """Return True if coordinates fall inside the Mumbai Metropolitan Region bounding box."""
    return MMR_MIN_LAT <= lat <= MMR_MAX_LAT and MMR_MIN_LNG <= lng <= MMR_MAX_LNG
