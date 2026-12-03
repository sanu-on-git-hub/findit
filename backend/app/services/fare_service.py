from app.core.geo import haversine_distance_m


def estimate_route_distance_km(coords: list[tuple[float, float]]) -> float:
    """Estimate path distance in kilometers along ordered (lat, lng) coordinates."""
    if len(coords) < 2:
        return 1.0
    total_m = 0.0
    for (lat1, lng1), (lat2, lng2) in zip(coords, coords[1:]):
        total_m += haversine_distance_m(lat1, lng1, lat2, lng2)
    # Apply 1.25x road-winding factor over straight-line segments
    return max(0.8, (total_m / 1000.0) * 1.25)


def estimate_bus_fare_inr(operator_code: str, route_number: str, distance_km: float) -> tuple[int, str]:
    """Return accurate (estimated_fare_inr, fare_note) for BUSES only; Rail/Metro/Mono return 0 (no pricing shown)."""
    op = operator_code.upper()
    rnum = route_number.upper()
    is_ac = rnum.startswith(("A-", "AC", "C-", "KIA-")) or any(
        tag in rnum for tag in ("AC", "SHIVNERI", "VOLVO", "VAJRA", "GARUDA", "HIMSUTA", "JANRATH", "CHARTED")
    )
    dist = max(0.8, distance_km)

    # Trains, Suburban Locals, Indian Railways, Metro & Monorail: DO NOT display ticket prices
    if op in {"WR", "CR", "HR", "TH", "RAIL", "IR", "METRO", "MONO"}:
        return 0, f"{op} Schedule & Route (~{dist:.1f} km)"

    # Express & Interstate State Buses across India (MSRTC, GSRTC, KSRTC, RSRTC, UPSRTC, HRTC, APSRTC, OSRTC, etc.)
    express_ops = {
        "MSRTC",
        "STATE BUS",
        "GSRTC",
        "KSRTC",
        "APSRTC",
        "TNSTC",
        "UPSRTC",
        "RSRTC",
        "HRTC",
        "PRTC",
        "OSRTC",
        "ASTC",
        "BSRTC",
        "JKSRTC",
        "AICTSL",
    }
    if op in express_ops or "EXP" in rnum or "SHIVNERI" in rnum or "VOLVO" in rnum or "GARUDA" in rnum:
        if is_ac:
            fare = max(55, min(2800, round((30.0 + dist * 2.60) / 5.0) * 5))
            return fare, f"{op} AC Volvo / Express Bus ₹{fare} (~{dist:.0f} km)"
        fare = max(25, min(1600, round((15.0 + dist * 1.28) / 5.0) * 5))
        return fare, f"{op} Express Non-AC Bus ₹{fare} (~{dist:.0f} km)"

    # BEST Mumbai City Bus (Official tariff slabs: Non-AC 5/10/15/20, AC 6/13/19/25)
    if op == "BEST":
        if is_ac:
            fare = 6 if dist <= 5.0 else (13 if dist <= 10.0 else (19 if dist <= 15.0 else 25))
            return fare, f"BEST AC city bus ₹{fare} (~{dist:.1f} km)"
        fare = 5 if dist <= 5.0 else (10 if dist <= 10.0 else (15 if dist <= 15.0 else 20))
        return fare, f"BEST Non-AC city bus ₹{fare} (~{dist:.1f} km)"

    # Delhi DTC (5/10/15 Non-AC, 10/15/25 AC)
    if op == "DTC":
        if is_ac:
            fare = 10 if dist <= 4.0 else (15 if dist <= 10.0 else 25)
            return fare, f"DTC AC city bus ₹{fare} (~{dist:.1f} km)"
        fare = 5 if dist <= 4.0 else (10 if dist <= 10.0 else 15)
        return fare, f"DTC Non-AC bus ₹{fare} (~{dist:.1f} km)"

    # Bengaluru BMTC (Ordinary 6-30, Vajra AC 15-65)
    if op == "BMTC":
        if is_ac:
            fare = min(65, max(15, round((15.0 + max(0.0, dist - 2.0) * 2.3) / 5.0) * 5))
            return fare, f"BMTC Vajra AC bus ₹{fare} (~{dist:.1f} km)"
        fare = min(32, max(6, round(6.0 + max(0.0, dist - 2.0) * 1.3)))
        return fare, f"BMTC Non-AC bus ₹{fare} (~{dist:.1f} km)"

    # Pune PMPML / Chennai MTC / Hyderabad TSRTC / Ahmedabad AMTS / MMR (TMT, NMMT, KDMT)
    if is_ac:
        fare = min(55, max(10, round((10.0 + max(0.0, dist - 2.0) * 2.0) / 5.0) * 5))
        return fare, f"{op} AC city bus ₹{fare} (~{dist:.1f} km)"
    fare = min(35, max(5, round((5.0 + max(0.0, dist - 2.0) * 1.35) / 5.0) * 5))
    return fare, f"{op} city bus ₹{fare} (~{dist:.1f} km)"
