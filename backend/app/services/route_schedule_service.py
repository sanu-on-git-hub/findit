from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from app.repositories.transit_repository import RouteRecord, TransitRepository
from app.schemas.transit import (
    RailRouteCatalogItemOut,
    RailSearchResponse,
    RailStationSearchOut,
    RouteDeparture24hOut,
    RouteScheduleResponse,
    RouteTimelineStopOut,
)
from app.services.arrival_engine import ArrivalEngine
from app.services.fare_service import estimate_bus_fare_inr, estimate_route_distance_km
from app.services.india_osm_service import ensure_india_osm_transit
from app.services.location_service import LocationService
from app.services.mumbai_rail_service import is_rail_operator, matches_travel_mode

IST = ZoneInfo("Asia/Kolkata")


def _format_hhmm(total_minutes: int) -> str:
    wrapped = total_minutes % (24 * 60)
    return f"{wrapped // 60:02d}:{wrapped % 60:02d}"


def _period_for_minute(total_minutes: int) -> str:
    hour = (total_minutes // 60) % 24
    if 5 <= hour < 12:
        return "Morning"
    if 12 <= hour < 17:
        return "Afternoon"
    if 17 <= hour < 21:
        return "Evening"
    return "Night"


class RouteScheduleService:
    """Provides full 24-hour route timelines, operating days, and estimated full-route fares."""

    def __init__(self, repo: TransitRepository):
        self.repo = repo

    def get_route_schedule(
        self,
        route_id: str,
        stop_id: Optional[str] = None,
        now_utc: Optional[datetime] = None,
    ) -> RouteScheduleResponse:
        route = self.repo.get_route(route_id)
        if route is None:
            raise LookupError(f"Route {route_id} not found")

        now = (now_utc or datetime.now(timezone.utc)).astimezone(IST)
        minutes_now = now.hour * 60 + now.minute

        stops_out: list[RouteTimelineStopOut] = []
        coords: list[tuple[float, float]] = []
        elapsed = 0
        selected_stop_offset = 0
        selected_stop_name: Optional[str] = None

        for idx, sid in enumerate(route.stop_ids):
            if idx > 0:
                elapsed += route.segment_minutes[idx - 1]
            stop = self.repo.get_stop(sid)
            if stop is None:
                continue
            coords.append((stop.lat, stop.lng))
            stops_out.append(
                RouteTimelineStopOut(
                    stop_id=stop.id,
                    name=stop.name,
                    sequence=idx + 1,
                    offset_minutes=elapsed,
                    lat=stop.lat,
                    lng=stop.lng,
                )
            )
            if stop_id and sid == stop_id:
                selected_stop_offset = elapsed
                selected_stop_name = stop.name

        origin_departures = self._build_origin_departures(route)
        stop_times = sorted({dep + selected_stop_offset for dep in origin_departures})

        upcoming_marked = False
        departures_24h: list[RouteDeparture24hOut] = []
        for t_min in stop_times:
            is_next = False
            if not upcoming_marked and (t_min % (24 * 60)) >= minutes_now:
                is_next = True
                upcoming_marked = True
            departures_24h.append(
                RouteDeparture24hOut(
                    time_24h=_format_hhmm(t_min),
                    period=_period_for_minute(t_min),
                    is_next_upcoming=is_next,
                )
            )
        if departures_24h and not upcoming_marked:
            departures_24h[0] = departures_24h[0].model_copy(update={"is_next_upcoming": True})

        dist_km = estimate_route_distance_km(coords)
        full_fare, fare_note = estimate_bus_fare_inr(
            route.operator_code, route.route_number, dist_km
        )

        return RouteScheduleResponse(
            route_id=route.id,
            operator_code=route.operator_code,
            route_number=route.route_number,
            route_name=route.route_name,
            direction_name=route.direction_name,
            runs_daily=route.runs_daily,
            operating_days=list(route.operating_days),
            frequency_min=route.headway_minutes,
            first_bus_time=_format_hhmm(stop_times[0]) if stop_times else "05:00",
            last_bus_time=_format_hhmm(stop_times[-1]) if stop_times else "23:00",
            estimated_full_fare_inr=full_fare,
            fare_note=fare_note,
            selected_stop_id=stop_id if selected_stop_name else None,
            selected_stop_name=selected_stop_name,
            stops=stops_out,
            departures_24h=departures_24h,
        )

    @staticmethod
    def _build_origin_departures(route: RouteRecord) -> list[int]:
        if route.departure_minutes_ist:
            return list(route.departure_minutes_ist)
        start = route.first_bus_hour_ist * 60
        end = route.last_bus_hour_ist * 60
        step = max(5, route.headway_minutes)
        return list(range(start, end + 1, step))

    def _search_catalog_directory(
        self,
        query: str = "",
        mode: str = "all",
        operator_code: Optional[str] = None,
        limit: int = 30,
        now_utc: Optional[datetime] = None,
        catalog_kind: str = "rail",
    ) -> RailSearchResponse:
        now = now_utc or datetime.now(timezone.utc)
        q_clean = query.strip().lower()
        is_bus_catalog = catalog_kind == "bus"
        mode_norm = (mode or ("bus" if is_bus_catalog else "train")).lower()
        if mode_norm == "all":
            mode_norm = "bus" if is_bus_catalog else "train"
        op_filter = operator_code.upper() if operator_code else None

        matched_routes: list[tuple[int, RailRouteCatalogItemOut]] = []
        for route in self.repo.store.routes.values():
            route_is_rail = is_rail_operator(route.operator_code)
            if is_bus_catalog and route_is_rail:
                continue
            if not is_bus_catalog and not route_is_rail:
                continue
            if op_filter and route.operator_code.upper() != op_filter:
                continue
            if not matches_travel_mode(route.operator_code, mode_norm, route.route_number):
                continue

            stops = [self.repo.get_stop(sid) for sid in route.stop_ids]
            stops = [s for s in stops if s is not None]
            if len(stops) < 2:
                continue

            stop_names_text = " ".join(s.name for s in stops).lower()
            searchable = f"{route.route_number} {route.route_name} {route.direction_name} {route.operator_code} {stop_names_text}".lower()
            if q_clean and q_clean not in searchable:
                continue

            score = 0
            if q_clean:
                if q_clean in route.route_number.lower():
                    score += 5
                if q_clean in route.route_name.lower():
                    score += 4
                if q_clean in stops[0].name.lower() or q_clean in stops[-1].name.lower():
                    score += 2
            if not is_bus_catalog and route.operator_code == "IR":
                score += 1
            elif is_bus_catalog and route.operator_code.upper() in {
                "BEST", "DTC", "BMTC", "MSRTC", "GSRTC", "RSRTC", "UPSRTC", "KSRTC", "APSRTC", "TNSTC"
            }:
                score += 1

            upcoming_slots = ArrivalEngine._compute_scheduled_eta_slots(
                route, 0, now, max_slots=1, window_min=1440
            )
            past_slots = ArrivalEngine._compute_past_minutes_ago_slots(
                route, 0, now, max_slots=1
            )
            next_eta = upcoming_slots[0] if upcoming_slots else 15
            next_ist = (now + timedelta(minutes=next_eta)).astimezone(IST).strftime("%H:%M")
            past_ist = (
                (now - timedelta(minutes=past_slots[0])).astimezone(IST).strftime("%H:%M")
                if past_slots
                else ""
            )
            coords = [(s.lat, s.lng) for s in stops]
            dist_km = estimate_route_distance_km(coords)
            full_fare, fare_note = estimate_bus_fare_inr(
                route.operator_code, route.route_number, dist_km
            )
            total_dur = max(5, sum(route.segment_minutes))

            matched_routes.append(
                (
                    score,
                    RailRouteCatalogItemOut(
                        route_id=route.id,
                        operator_code=route.operator_code,
                        route_number=route.route_number,
                        route_name=route.route_name,
                        direction_name=route.direction_name,
                        origin_stop_id=stops[0].id,
                        origin_stop_name=stops[0].name,
                        destination_stop_name=stops[-1].name,
                        stops_count=len(stops),
                        runs_daily=route.runs_daily,
                        operating_days=list(route.operating_days),
                        frequency_min=route.headway_minutes,
                        next_departure_ist=next_ist,
                        last_past_departure_ist=past_ist,
                        eta_minutes=next_eta,
                        duration_min=total_dur,
                        estimated_full_fare_inr=full_fare,
                        fare_note=fare_note,
                        sample_stops=[s.name for s in stops[:6]],
                    ),
                )
            )

        matched_routes.sort(key=lambda pair: (-pair[0], pair[1].eta_minutes, pair[1].route_number))
        routes_out = [item for _, item in matched_routes[:limit]]

        matched_stations: list[tuple[int, RailStationSearchOut]] = []
        for stop in self.repo.list_stops():
            stop_is_rail = is_rail_operator(stop.operator_code)
            if is_bus_catalog and stop_is_rail:
                continue
            if not is_bus_catalog and not stop_is_rail:
                continue
            if op_filter and stop.operator_code.upper() != op_filter:
                continue
            if not matches_travel_mode(stop.operator_code, mode_norm):
                continue
            if q_clean and q_clean not in stop.name.lower() and q_clean not in stop.operator_code.lower():
                continue
            st_routes = self.repo.list_routes_for_stop(stop.id)
            st_score = 3 if (q_clean and stop.name.lower().startswith(q_clean)) else 1
            matched_stations.append(
                (
                    st_score,
                    RailStationSearchOut(
                        stop_id=stop.id,
                        operator_code=stop.operator_code,
                        name=stop.name,
                        lat=stop.lat,
                        lng=stop.lng,
                        route_count=len(st_routes),
                        sample_routes=list(dict.fromkeys(r.route_number for r in st_routes))[:5],
                    ),
                )
            )

        matched_stations.sort(key=lambda pair: (-pair[0], -pair[1].route_count, pair[1].name))
        stations_out = [item for _, item in matched_stations[:80]]

        return RailSearchResponse(
            query=query,
            mode=mode_norm,
            routes=routes_out,
            stations=stations_out,
        )

    def search_rail_directory(
        self,
        query: str = "",
        mode: str = "all",
        operator_code: Optional[str] = None,
        limit: int = 30,
        now_utc: Optional[datetime] = None,
    ) -> RailSearchResponse:
        return self._search_catalog_directory(
            query=query,
            mode=mode,
            operator_code=operator_code,
            limit=limit,
            now_utc=now_utc,
            catalog_kind="rail",
        )

    def search_bus_directory(
        self,
        query: str = "",
        mode: str = "bus",
        operator_code: Optional[str] = None,
        limit: int = 120,
        now_utc: Optional[datetime] = None,
    ) -> RailSearchResponse:
        return self._search_catalog_directory(
            query=query,
            mode=mode,
            operator_code=operator_code,
            limit=limit,
            now_utc=now_utc,
            catalog_kind="bus",
        )

    async def _search_catalog_directory_async(
        self,
        query: str = "",
        mode: str = "all",
        operator_code: Optional[str] = None,
        limit: int = 30,
        now_utc: Optional[datetime] = None,
        catalog_kind: str = "rail",
    ) -> RailSearchResponse:
        res = self._search_catalog_directory(
            query=query,
            mode=mode,
            operator_code=operator_code,
            limit=limit,
            now_utc=now_utc,
            catalog_kind=catalog_kind,
        )
        cleaned = query.strip()
        if len(cleaned) >= 3 and len(res.stations) < 3:
            suffix = "bus stand" if catalog_kind == "bus" else "railway station"
            geo_mode = "bus" if catalog_kind == "bus" else "train"
            geo_hits = await LocationService._geocode_mumbai_nominatim(
                f"{cleaned} {suffix}", limit=2, mode=geo_mode
            )
            for hit in geo_hits:
                await ensure_india_osm_transit(self.repo, lat=hit.lat, lng=hit.lng, radius_m=4500)
            if geo_hits:
                res = self._search_catalog_directory(
                    query=query,
                    mode=mode,
                    operator_code=operator_code,
                    limit=limit,
                    now_utc=now_utc,
                    catalog_kind=catalog_kind,
                )
        return res

    async def search_rail_directory_async(
        self,
        query: str = "",
        mode: str = "all",
        operator_code: Optional[str] = None,
        limit: int = 30,
        now_utc: Optional[datetime] = None,
    ) -> RailSearchResponse:
        return await self._search_catalog_directory_async(
            query=query,
            mode=mode,
            operator_code=operator_code,
            limit=limit,
            now_utc=now_utc,
            catalog_kind="rail",
        )

    async def search_bus_directory_async(
        self,
        query: str = "",
        mode: str = "bus",
        operator_code: Optional[str] = None,
        limit: int = 120,
        now_utc: Optional[datetime] = None,
    ) -> RailSearchResponse:
        return await self._search_catalog_directory_async(
            query=query,
            mode=mode,
            operator_code=operator_code,
            limit=limit,
            now_utc=now_utc,
            catalog_kind="bus",
        )
