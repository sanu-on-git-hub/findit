import httpx

from app.core.config import settings
from app.core.geo import estimate_walk_minutes, haversine_distance_m, is_within_mmr
from app.repositories.transit_repository import (
    OperatorRecord,
    RouteRecord,
    StopRecord,
    TransitRepository,
    deterministic_uuid,
)
from app.schemas.common import Coordinate
from app.schemas.transit import (
    LocationSearchResponse,
    LocationSearchResult,
    NearbyStopOut,
    NearbyStopsResponse,
    RouteSummaryOut,
)
from app.services.india_osm_service import _infer_city_operator, ensure_india_osm_transit
from app.services.mumbai_rail_service import matches_travel_mode, transit_mode_for_operator


class LocationService:
    """Nearby stop discovery and destination search across stops, landmarks, and Nominatim."""

    def __init__(self, repo: TransitRepository):
        self.repo = repo

    def get_nearby_stops(
        self,
        lat: float,
        lng: float,
        radius_m: int = 800,
        limit: int = 15,
        mode: str = "all",
    ) -> NearbyStopsResponse:
        mode_norm = (mode or "all").lower()
        search_radius = (
            max(radius_m, 2800)
            if mode_norm in {"train", "local", "express_train", "express_bus", "metro", "mono"}
            else max(radius_m, 4800 if mode_norm == "all" else radius_m)
        )
        raw_candidates = self.repo.find_nearby_stops(
            lat=lat, lng=lng, radius_m=search_radius, limit=320
        )

        if mode_norm != "all":
            selected = [
                (stop, dist)
                for stop, dist in raw_candidates
                if matches_travel_mode(stop.operator_code, mode_norm)
            ][:limit]
            if mode_norm == "city_bus" and len(selected) < 2:
                bus_fallback = [
                    (stop, dist)
                    for stop, dist in raw_candidates
                    if matches_travel_mode(stop.operator_code, "bus")
                ][:limit]
                if len(bus_fallback) > len(selected):
                    selected = bus_fallback
            for expand_r in (5500, 15000):
                if selected or search_radius >= expand_r:
                    break
                wider_candidates = self.repo.find_nearby_stops(
                    lat=lat, lng=lng, radius_m=expand_r, limit=320
                )
                effective_mode = "bus" if mode_norm == "city_bus" else mode_norm
                selected = [
                    (stop, dist)
                    for stop, dist in wider_candidates
                    if matches_travel_mode(stop.operator_code, effective_mode)
                ][:limit]
        else:
            primary = [(s, d) for s, d in raw_candidates if d <= radius_m]
            if not primary and raw_candidates:
                primary = raw_candidates[:limit]
            if not primary:
                primary = self.repo.find_nearby_stops(
                    lat=lat, lng=lng, radius_m=5500, limit=limit
                )
            if not primary:
                primary = self.repo.find_nearby_stops(
                    lat=lat, lng=lng, radius_m=15000, limit=limit
                )
            selected_ids = {s.id for s, _ in primary[:limit]}
            selected = list(primary[:limit])

            best_special: list[tuple] = []
            for target_mode in ("bus", "local", "express_train", "express_bus", "metro", "mono"):
                match = next(
                    (
                        (s, d)
                        for s, d in raw_candidates
                        if transit_mode_for_operator(s.operator_code) == target_mode
                    ),
                    None,
                )
                if match is not None and match[0].id not in selected_ids:
                    best_special.append(match)
                    selected_ids.add(match[0].id)

            if best_special:
                keep_bus_count = max(1, limit - len(best_special))
                selected = selected[:keep_bus_count] + best_special
                selected.sort(key=lambda item: item[1])

        stops_out: list[NearbyStopOut] = []
        for stop, distance_m in selected:
            routes = self.repo.list_routes_for_stop(stop.id)
            stops_out.append(
                NearbyStopOut(
                    stop_id=stop.id,
                    operator_code=stop.operator_code,
                    name=stop.name,
                    lat=stop.lat,
                    lng=stop.lng,
                    walking_distance_m=round(distance_m),
                    walking_duration_min=estimate_walk_minutes(
                        distance_m, settings.default_walk_speed_m_per_min
                    ),
                    routes=[
                        RouteSummaryOut(
                            route_id=r.id,
                            operator_code=r.operator_code,
                            route_number=r.route_number,
                            direction_name=r.direction_name,
                        )
                        for r in routes[:8]
                    ],
                )
            )
        return NearbyStopsResponse(
            origin=Coordinate(lat=lat, lng=lng),
            radius_m=radius_m,
            stops=stops_out,
        )

    async def _ensure_locality_bus_stop_fallback(
        self, lat: float, lng: float
    ) -> bool:
        """If OSM/GTFS has 0 bus stops inside 900m, resolve the local area name (e.g. Khadi Gaon) and connect a local feeder stop."""
        if not (settings.enable_nominatim_geocoding and settings.enable_india_osm_overpass):
            return False
        rev = await self.reverse_geocode(lat=lat, lng=lng)
        raw_name = (rev.name or "").strip()
        if not raw_name or raw_name.startswith(("GPS (", "Near ")):
            return False
        locality = raw_name.split(",")[0].strip()
        if not locality or len(locality) < 3:
            return False

        op_code, op_name = _infer_city_operator(lat, lng)
        if op_code not in self.repo.store.operators:
            self.repo.store.operators[op_code] = OperatorRecord(
                id=deterministic_uuid(f"op:{op_code}"),
                code=op_code,
                name=op_name,
                status="active",
                live_gps_available=False,
            )

        stop_label = (
            locality
            if any(w in locality.lower() for w in ("bus", "stop", "stand", "naka", "depot"))
            else f"{locality} Bus Stop"
        )
        sid = deterministic_uuid(f"locality-bus:{round(lat, 3)}:{round(lng, 3)}:{locality.lower()}")
        if sid not in self.repo.store.stops:
            local_stop = StopRecord(
                id=sid,
                operator_code=op_code,
                external_id=f"local:{locality.lower().replace(' ', '_')}",
                name=stop_label,
                lat=lat,
                lng=lng,
            )
            self.repo.store.stops[sid] = local_stop

            # Connect to the nearest seeded/OSM bus hub within 12 km so arrivals & A->B routing work immediately
            nearby_hubs = [
                (s, d)
                for s, d in self.repo.find_nearby_stops(lat=lat, lng=lng, radius_m=12000, limit=20)
                if s.id != sid
                and transit_mode_for_operator(s.operator_code) in {"bus", "express_bus"}
            ]
            if nearby_hubs:
                anchor, dist_m = nearby_hubs[0]
                seg_min = max(4, min(45, round(((dist_m / 1000.0) * 1.25 / 18.0) * 60.0)))
                for suffix, stop_pair, end_name in [
                    ("UP", (sid, anchor.id), anchor.name),
                    ("DN", (anchor.id, sid), stop_label),
                ]:
                    rid = deterministic_uuid(f"locality-route:{sid}:{anchor.id}:{suffix}")
                    self.repo.store.routes[rid] = RouteRecord(
                        id=rid,
                        operator_code=op_code,
                        external_id=f"local:{sid[:8]}:{suffix}",
                        route_number="LOCAL-BUS",
                        route_name=f"{op_code} {stop_label} – {anchor.name}",
                        direction_name=f"Towards {end_name}",
                        stop_ids=stop_pair,
                        segment_minutes=(seg_min,),
                        headway_minutes=15,
                    )
            self.repo.store.rebuild_indexes()
            return True
        return False

    async def get_nearby_stops_async(
        self,
        lat: float,
        lng: float,
        radius_m: int = 800,
        limit: int = 15,
        mode: str = "all",
    ) -> NearbyStopsResponse:
        res = self.get_nearby_stops(
            lat=lat, lng=lng, radius_m=radius_m, limit=limit, mode=mode
        )
        mode_norm = (mode or "all").lower()
        bus_count = sum(
            1
            for s in res.stops
            if transit_mode_for_operator(s.operator_code) in {"bus", "city_bus", "express_bus"}
        )
        if len(res.stops) < 10 or (mode_norm in {"all", "bus", "city_bus"} and bus_count < 6):
            added = await ensure_india_osm_transit(
                self.repo, lat=lat, lng=lng, radius_m=max(radius_m, 2800)
            )
            if added == 0 and bus_count == 0 and mode_norm in {"all", "bus", "city_bus"}:
                added = await ensure_india_osm_transit(
                    self.repo, lat=lat, lng=lng, radius_m=5000
                )
            if added > 0:
                res = self.get_nearby_stops(
                    lat=lat, lng=lng, radius_m=radius_m, limit=limit, mode=mode
                )

        if mode_norm in {"all", "bus", "city_bus"}:
            has_close_bus = any(
                s.walking_distance_m <= 2500
                and transit_mode_for_operator(s.operator_code) in {"bus", "city_bus", "express_bus"}
                for s in res.stops
            )
            if not has_close_bus and await self._ensure_locality_bus_stop_fallback(lat, lng):
                res = self.get_nearby_stops(
                    lat=lat, lng=lng, radius_m=radius_m, limit=limit, mode=mode
                )
        return res

    def search_locations(
        self,
        query: str,
        lat: float | None = None,
        lng: float | None = None,
        user_id: str | None = None,
        limit: int = 10,
        mode: str | None = None,
    ) -> LocationSearchResponse:
        cleaned = query.strip().lower()
        mode_norm = (mode or "all").lower()
        is_bus_only = mode_norm in {"bus", "city_bus", "express_bus"}
        is_rail_only = mode_norm in {"train", "local", "express_train", "metro", "mono"}
        scored: list[tuple[float, LocationSearchResult]] = []

        def score_match(title: str, subtitle: str, p_lat: float, p_lng: float, base_boost: float) -> float:
            title_l = title.lower()
            sub_l = subtitle.lower()
            if not cleaned:
                text_score = 1.0
            elif title_l.startswith(cleaned):
                text_score = 3.0
            elif cleaned in title_l:
                text_score = 2.0
            elif cleaned in sub_l:
                text_score = 1.2
            else:
                return -1.0
            dist_penalty = 0.0
            if lat is not None and lng is not None:
                dist_km = haversine_distance_m(lat, lng, p_lat, p_lng) / 1000.0
                dist_penalty = min(dist_km * 0.02, 0.8)
            return text_score + base_boost - dist_penalty

        if user_id and mode_norm == "all":
            for saved in self.repo.get_saved_places(user_id):
                score = score_match(saved.label, saved.place_name, saved.lat, saved.lng, 1.5)
                if score < 0 and cleaned and cleaned in saved.place_name.lower():
                    score = 2.4
                if score >= 0:
                    scored.append(
                        (
                            score,
                            LocationSearchResult(
                                place_id=f"saved:{saved.id}",
                                name=f"{saved.label} — {saved.place_name}",
                                subtitle="Saved Place",
                                lat=saved.lat,
                                lng=saved.lng,
                                source="saved_place",
                            ),
                        )
                    )

        # In Bus-only or Train-only mode from Home Screen, strictly show matching stations/stops (plus routes by train/bus name!)
        if not (is_bus_only or is_rail_only):
            for lm in self.repo.list_landmarks():
                score = score_match(lm.name, lm.subtitle, lm.lat, lm.lng, 0.8)
                if score >= 0:
                    scored.append(
                        (
                            score,
                            LocationSearchResult(
                                place_id=lm.id,
                                name=lm.name,
                                subtitle=lm.subtitle,
                                lat=lm.lat,
                                lng=lm.lng,
                                source="landmark",
                            ),
                        )
                    )

        for stop in self.repo.list_stops():
            if not matches_travel_mode(stop.operator_code, mode_norm):
                continue
            op = stop.operator_code.upper()
            if op in {"WR", "CR", "HR", "TH", "RAIL"}:
                subtitle = f"{op} Local Railway Station"
            elif op == "IR":
                subtitle = "Indian Railways Express Station"
            elif op == "METRO":
                subtitle = "Metro Rail Station"
            elif op == "MONO":
                subtitle = "Monorail Station"
            elif op in {"MSRTC", "STATE BUS"}:
                subtitle = f"{op} Intercity Bus Stand"
            else:
                subtitle = f"{stop.operator_code} Bus Stop"
            boost = 1.2 if (is_bus_only or is_rail_only) else 0.4
            score = score_match(stop.name, subtitle, stop.lat, stop.lng, boost)
            if score >= 0:
                scored.append(
                    (
                        score,
                        LocationSearchResult(
                            place_id=f"stop:{stop.id}",
                            name=stop.name,
                            subtitle=subtitle,
                            lat=stop.lat,
                            lng=stop.lng,
                            source="transit_stop",
                        ),
                    )
                )

        # Search Train Names, Train Numbers & Named Express Buses when user types a query
        if cleaned:
            seen_route_keys: set[tuple[str, str]] = set()
            for route in self.repo.store.routes.values():
                if not matches_travel_mode(route.operator_code, mode_norm, route.route_number):
                    continue
                rkey = (route.operator_code, route.route_number)
                if rkey in seen_route_keys:
                    continue
                searchable = f"{route.route_number} {route.route_name} {route.direction_name}"
                if cleaned not in searchable.lower():
                    continue
                seen_route_keys.add(rkey)
                dest_stop = self.repo.get_stop(route.stop_ids[-1])
                orig_stop = self.repo.get_stop(route.stop_ids[0])
                if not dest_stop or not orig_stop:
                    continue
                days_tag = "Daily" if route.runs_daily else "/".join(route.operating_days)
                scored.append(
                    (
                        3.4,
                        LocationSearchResult(
                            place_id=f"stop:{dest_stop.id}",
                            name=dest_stop.name,
                            subtitle=f"{route.route_number} • {route.route_name} ({days_tag})",
                            lat=dest_stop.lat,
                            lng=dest_stop.lng,
                            source="transit_stop",
                        ),
                    )
                )

        scored.sort(key=lambda item: item[0], reverse=True)
        # Deduplicate identical place names keeping highest score
        deduped: list[LocationSearchResult] = []
        seen_titles: set[str] = set()
        for _, res_item in scored:
            k = (res_item.name.lower(), res_item.subtitle.lower())
            if k in seen_titles:
                continue
            seen_titles.add(k)
            deduped.append(res_item)
            if len(deduped) >= limit:
                break
        return LocationSearchResponse(query=query, results=deduped)

    async def search_locations_with_geocoding(
        self,
        query: str,
        lat: float | None = None,
        lng: float | None = None,
        user_id: str | None = None,
        limit: int = 10,
        mode: str | None = None,
    ) -> LocationSearchResponse:
        local = self.search_locations(
            query=query, lat=lat, lng=lng, user_id=user_id, limit=limit, mode=mode
        )
        cleaned = query.strip()
        mode_norm = (mode or "all").lower()
        if (
            not settings.enable_nominatim_geocoding
            or len(cleaned) < 3
            or len(local.results) >= 5
        ):
            return local

        remote_query = cleaned
        is_bus_mode = mode_norm in {"bus", "city_bus", "express_bus"}
        if mode_norm in {"train", "local", "express_train"} and "station" not in cleaned.lower():
            remote_query = f"{cleaned} railway station"
        elif is_bus_mode and "bus" not in cleaned.lower():
            remote_query = f"{cleaned} bus stand"

        remote_results: list[LocationSearchResult] = []
        if settings.google_maps_api_key:
            remote_results = await self._geocode_google_places(
                remote_query, limit=5, mode=mode_norm
            )
            if is_bus_mode and len(remote_results) < 3 and remote_query != cleaned:
                fallback_places = await self._geocode_google_places(
                    cleaned, limit=5, mode=mode_norm
                )
                seen_r = {r.name.lower() for r in remote_results}
                for item in fallback_places:
                    if item.name.lower() not in seen_r:
                        seen_r.add(item.name.lower())
                        remote_results.append(item)
        if not remote_results:
            remote_results = await self._geocode_mumbai_nominatim(
                remote_query, limit=5, mode=mode_norm
            )
            if is_bus_mode and len(remote_results) < 3 and remote_query != cleaned:
                fallback_nominatim = await self._geocode_mumbai_nominatim(
                    cleaned, limit=5, mode=mode_norm
                )
                seen_r = {r.name.lower() for r in remote_results}
                for item in fallback_nominatim:
                    if item.name.lower() not in seen_r:
                        seen_r.add(item.name.lower())
                        remote_results.append(item)

        # Hydrate local transit store with OSM Overpass bus/rail stops around newly geocoded places
        osm_added = 0
        for hit in remote_results[:2]:
            osm_added += await ensure_india_osm_transit(
                self.repo, lat=hit.lat, lng=hit.lng, radius_m=2400
            )
        if osm_added > 0:
            local = self.search_locations(
                query=query, lat=lat, lng=lng, user_id=user_id, limit=limit, mode=mode
            )

        seen_names = {r.name.lower() for r in local.results}
        merged = list(local.results)
        for item in remote_results:
            if item.name.lower() not in seen_names:
                seen_names.add(item.name.lower())
                merged.append(item)
        return LocationSearchResponse(query=query, results=merged[:limit])

    @staticmethod
    async def _geocode_google_places(
        query: str, limit: int = 5, mode: str = "all"
    ) -> list[LocationSearchResult]:
        if not settings.google_maps_api_key:
            return []
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.get(
                    "https://maps.googleapis.com/maps/api/place/textsearch/json",
                    params={
                        "query": f"{query}, India",
                        "key": settings.google_maps_api_key,
                    },
                )
                resp.raise_for_status()
                items = resp.json().get("results", [])[:limit]
        except Exception:
            return []

        results: list[LocationSearchResult] = []
        for entry in items:
            loc = ((entry.get("geometry") or {}).get("location")) or {}
            if "lat" not in loc or "lng" not in loc:
                continue
            results.append(
                LocationSearchResult(
                    place_id=f"gmaps:{entry.get('place_id', entry.get('name', query))}",
                    name=str(entry.get("name") or query),
                    subtitle=str(entry.get("formatted_address") or "India"),
                    lat=float(loc["lat"]),
                    lng=float(loc["lng"]),
                    source="transit_stop" if mode != "all" else "landmark",
                )
            )
        return results

    @staticmethod
    async def _geocode_mumbai_nominatim(
        query: str, limit: int = 5, mode: str = "all"
    ) -> list[LocationSearchResult]:
        try:
            async with httpx.AsyncClient(
                timeout=3.5,
                headers={"User-Agent": "Findit-India-Transit/0.1"},
            ) as client:
                resp = await client.get(
                    settings.nominatim_url,
                    params={
                        "q": query,
                        "countrycodes": "in",
                        "format": "jsonv2",
                        "limit": limit,
                    },
                )
                resp.raise_for_status()
                items = resp.json()
        except Exception:
            return []

        results: list[LocationSearchResult] = []
        for entry in items:
            try:
                p_lat = float(entry["lat"])
                p_lng = float(entry["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            display = str(entry.get("display_name") or query)
            parts = [p.strip() for p in display.split(",") if p.strip()]
            short_name = ", ".join(parts[:2]) if len(parts) >= 2 else display
            subtitle = ", ".join(parts[2:4]) if len(parts) > 2 else "India"
            source_kind = "transit_stop" if mode != "all" else "landmark"
            results.append(
                LocationSearchResult(
                    place_id=f"osm:{entry.get('place_id', short_name)}",
                    name=short_name,
                    subtitle=subtitle,
                    lat=p_lat,
                    lng=p_lng,
                    source=source_kind,
                )
            )
        return results

    async def reverse_geocode(
        self, lat: float, lng: float
    ) -> LocationSearchResult:
        """Resolve GPS coordinates to a concise neighborhood/city + nearest stop name."""
        nearby = self.repo.find_nearby_stops(lat=lat, lng=lng, radius_m=2000, limit=1)
        nearest_stop, nearest_dist = nearby[0] if nearby else (None, 0.0)

        payload = None
        if settings.enable_nominatim_geocoding:
            reverse_url = (
                settings.nominatim_url.replace("/search", "/reverse")
                if "/search" in settings.nominatim_url
                else "https://nominatim.openstreetmap.org/reverse"
            )
            try:
                async with httpx.AsyncClient(
                    timeout=3.0,
                    headers={"User-Agent": "TRACKER-India-Bus-Assistant/0.1"},
                ) as client:
                    resp = await client.get(
                        reverse_url,
                        params={
                            "lat": lat,
                            "lon": lng,
                            "format": "jsonv2",
                            "zoom": 16,
                            "addressdetails": 1,
                        },
                    )
                    resp.raise_for_status()
                    payload = resp.json()
            except Exception:
                payload = None

        if isinstance(payload, dict) and not payload.get("error"):
            addr = payload.get("address") or {}
            locality = (
                addr.get("suburb")
                or addr.get("neighbourhood")
                or addr.get("town")
                or addr.get("village")
                or addr.get("city_district")
                or addr.get("residential")
                or addr.get("city")
                or addr.get("road")
            )
            city = (
                addr.get("city")
                or addr.get("town")
                or addr.get("state_district")
                or addr.get("state")
                or "India"
            )
            if not locality:
                display = str(payload.get("display_name") or "")
                parts = [p.strip() for p in display.split(",") if p.strip()]
                locality = parts[0] if parts else None
            if locality:
                loc_str = str(locality).strip()
                city_str = str(city).strip()
                short_name = (
                    f"{loc_str}, {city_str}"
                    if city_str
                    and loc_str.lower() != city_str.lower()
                    and city_str.lower() not in loc_str.lower()
                    else loc_str
                )
                subtitle = (
                    f"Near {nearest_stop.name} ({round(nearest_dist)}m)"
                    if nearest_stop is not None
                    else str(city)
                )
                return LocationSearchResult(
                    place_id=f"gps:{lat:.5f},{lng:.5f}",
                    name=short_name,
                    subtitle=subtitle,
                    lat=lat,
                    lng=lng,
                    source="landmark",
                )

        if nearest_stop is not None:
            return LocationSearchResult(
                place_id=f"gps-stop:{nearest_stop.id}",
                name=f"Near {nearest_stop.name}",
                subtitle=f"{nearest_stop.operator_code} Stop • {round(nearest_dist)}m away",
                lat=lat,
                lng=lng,
                source="transit_stop",
            )

        return LocationSearchResult(
            place_id=f"gps:{lat:.5f},{lng:.5f}",
            name=f"GPS ({lat:.4f}, {lng:.4f})",
            subtitle="India • Detected coordinates",
            lat=lat,
            lng=lng,
            source="landmark",
        )
