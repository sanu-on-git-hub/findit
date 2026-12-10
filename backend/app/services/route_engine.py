from datetime import datetime, timedelta, timezone
import math
from typing import Optional

from app.core.config import settings
from app.core.geo import estimate_walk_minutes, haversine_distance_m
from app.repositories.transit_repository import (
    OperatorRecord,
    RouteRecord,
    StopRecord,
    TransitRepository,
    _grid_cell,
    deterministic_uuid,
)
from app.schemas.common import Coordinate
from app.schemas.transit import (
    BusLegOut,
    CatchDetectResponse,
    CatchVehicleMatchOut,
    JourneyOptionOut,
    JourneyPlanRequest,
    JourneyPlanResponse,
    MasterHubOut,
    MasterHubRecoveryResponse,
    StopBriefOut,
    WalkLegOut,
)
from app.services.arrival_engine import IST, ArrivalEngine, classify_traffic
from app.services.fare_service import estimate_bus_fare_inr, estimate_route_distance_km
from app.services.india_osm_service import _infer_city_operator, ensure_india_osm_transit
from app.services.mumbai_rail_service import (
    EXPRESS_BUS_OPERATORS,
    is_rail_operator,
    matches_travel_mode,
)

TRANSFER_WALK_MAX_M = 850
TRANSFER_BUFFER_MIN = 4
FALLBACK_WALK_RADIUS_M = 2800


class RouteEngine:
    """Indexed multi-operator journey planner with One Way (Direct) & Master (Interchange) modes."""

    def __init__(self, repo: TransitRepository, arrival_engine: ArrivalEngine):
        self.repo = repo
        self.arrival_engine = arrival_engine

    @staticmethod
    def _to_stop_brief(stop: StopRecord) -> StopBriefOut:
        return StopBriefOut(
            stop_id=stop.id,
            operator_code=stop.operator_code,
            name=stop.name,
            lat=stop.lat,
            lng=stop.lng,
        )

    def _build_bus_leg(
        self,
        route: RouteRecord,
        board_stop: StopRecord,
        alight_stop: StopRecord,
        board_idx: int,
        alight_idx: int,
        now_utc: datetime,
    ) -> BusLegOut:
        eta = self.arrival_engine.estimate_next_arrival(route, board_stop.id, now_utc)
        ride_duration = max(2, sum(route.segment_minutes[board_idx:alight_idx]))
        coords: list[tuple[float, float]] = []
        intermediate_names: list[str] = []
        route_stops: list[StopBriefOut] = []
        for idx in range(board_idx, alight_idx + 1):
            st = self.repo.get_stop(route.stop_ids[idx])
            if st is not None:
                coords.append((st.lat, st.lng))
                route_stops.append(self._to_stop_brief(st))
                if board_idx < idx < alight_idx:
                    intermediate_names.append(st.name)
        dist_km = estimate_route_distance_km(coords)
        fare_inr, _ = estimate_bus_fare_inr(route.operator_code, route.route_number, dist_km)

        return BusLegOut(
            operator_code=route.operator_code,
            route_id=route.id,
            route_number=route.route_number,
            headsign=route.direction_name,
            tracking_source=eta.tracking_source,
            eta_minutes=eta.eta_minutes,
            ride_duration_min=ride_duration,
            stops_count=alight_idx - board_idx,
            estimated_fare_inr=fare_inr,
            vehicle_number=eta.vehicle_number,
            traffic_level=eta.traffic_level,
            traffic_delay_min=eta.traffic_delay_min,
            traffic_label=eta.traffic_label,
            live_speed_kmh=eta.live_speed_kmh,
            board_stop=self._to_stop_brief(board_stop),
            alight_stop=self._to_stop_brief(alight_stop),
            intermediate_stops=intermediate_names,
            route_stops=route_stops,
        )

    @staticmethod
    def _tracking_summary(bus_legs: list[BusLegOut]) -> str:
        sources = {leg.tracking_source for leg in bus_legs}
        if sources == {"live_gps"}:
            return "live_gps"
        if sources == {"scheduled"}:
            return "scheduled"
        return "mixed"

    @staticmethod
    def _route_allowed(
        route: RouteRecord,
        allowed_ops: Optional[set[str]],
        travel_mode: str = "all",
    ) -> bool:
        if allowed_ops and route.operator_code.upper() not in allowed_ops:
            return False
        return matches_travel_mode(route.operator_code, travel_mode, route.route_number)

    def _build_master_hub_out(self, stop: StopRecord, dist_m: float, route_count: int) -> MasterHubOut:
        routes = self.repo.list_routes_for_stop(stop.id)
        sample_routes = list(dict.fromkeys(r.route_number for r in routes))[:6]
        return MasterHubOut(
            stop_id=stop.id,
            operator_code=stop.operator_code,
            name=stop.name,
            lat=stop.lat,
            lng=stop.lng,
            walking_distance_m=round(dist_m),
            walking_duration_min=estimate_walk_minutes(
                dist_m, settings.default_walk_speed_m_per_min
            ),
            route_count=route_count,
            sample_routes=sample_routes,
        )

    def get_master_hub_recovery(
        self,
        lat: float,
        lng: float,
        dest_lat: Optional[float] = None,
        dest_lng: Optional[float] = None,
        dest_name: Optional[str] = None,
        now_utc: Optional[datetime] = None,
    ) -> MasterHubRecoveryResponse:
        raw_hubs = self.repo.find_master_hubs(lat=lat, lng=lng, radius_m=8000, limit=5)
        hubs = [self._build_master_hub_out(s, d, c) for s, d, c in raw_hubs]
        onward: list[JourneyOptionOut] = []
        if hubs and dest_lat is not None and dest_lng is not None:
            for hub in hubs[:2]:
                plan = self.plan_journeys(
                    JourneyPlanRequest(
                        origin=Coordinate(lat=hub.lat, lng=hub.lng),
                        destination={
                            "lat": dest_lat,
                            "lng": dest_lng,
                            "name": dest_name or "Destination",
                        },
                        max_walk_m=1200,
                        max_transfers=1,
                        limit=6,
                    ),
                    now_utc=now_utc,
                )
                onward.extend(plan.one_way_options or plan.options)
                if len(onward) >= 6:
                    break

        if not hubs:
            advice = "No major bus interchange found within 8 km of this location."
        elif onward:
            advice = (
                f"Missed your bus or no direct bus? Head to {hubs[0].name} ({hubs[0].route_count} routes, "
                f"{hubs[0].walking_distance_m} m away) to catch {len(onward)} onward option(s)."
            )
        else:
            advice = (
                f"Nearest high-frequency Junction (Hub) is {hubs[0].name} "
                f"({hubs[0].route_count} routes, {hubs[0].walking_distance_m} m away)."
            )

        return MasterHubRecoveryResponse(
            origin=Coordinate(lat=lat, lng=lng),
            hubs=hubs,
            onward_options=onward[:6],
            advice=advice,
        )

    async def get_master_hub_recovery_async(
        self,
        lat: float,
        lng: float,
        dest_lat: Optional[float] = None,
        dest_lng: Optional[float] = None,
        dest_name: Optional[str] = None,
        now_utc: Optional[datetime] = None,
    ) -> MasterHubRecoveryResponse:
        await ensure_india_osm_transit(self.repo, lat=lat, lng=lng, radius_m=2500)
        if dest_lat is not None and dest_lng is not None:
            await ensure_india_osm_transit(self.repo, lat=dest_lat, lng=dest_lng, radius_m=2200)
        return self.get_master_hub_recovery(
            lat=lat,
            lng=lng,
            dest_lat=dest_lat,
            dest_lng=dest_lng,
            dest_name=dest_name,
            now_utc=now_utc,
        )

    async def plan_journeys_async(
        self, request: JourneyPlanRequest, now_utc: Optional[datetime] = None
    ) -> JourneyPlanResponse:
        await ensure_india_osm_transit(
            self.repo, lat=request.origin.lat, lng=request.origin.lng, radius_m=max(request.max_walk_m, 3000)
        )
        await ensure_india_osm_transit(
            self.repo,
            lat=request.destination.lat,
            lng=request.destination.lng,
            radius_m=max(request.max_walk_m, 3000),
        )
        return self.plan_journeys(request, now_utc=now_utc)

    def _find_direct_candidates(
        self,
        origin_dist_map: dict[str, float],
        dest_dist_map: dict[str, float],
        origin_route_ids: dict[str, RouteRecord],
        dest_route_ids: dict[str, RouteRecord],
        dest_label: str,
        now: datetime,
    ) -> list[tuple[float, JourneyOptionOut]]:
        raw_direct: list[tuple[float, JourneyOptionOut, tuple[str, str]]] = []

        for rid in origin_route_ids.keys() & dest_route_ids.keys():
            route = origin_route_ids[rid]
            best_pair: Optional[tuple[float, int, int, StopRecord, StopRecord]] = None
            for b_idx, b_sid in enumerate(route.stop_ids):
                if b_sid not in origin_dist_map:
                    continue
                for a_idx in range(b_idx + 1, len(route.stop_ids)):
                    a_sid = route.stop_ids[a_idx]
                    if a_sid not in dest_dist_map:
                        continue
                    walk_total = origin_dist_map[b_sid] + dest_dist_map[a_sid]
                    ride_min = sum(route.segment_minutes[b_idx:a_idx])
                    score = walk_total / 75.0 + ride_min
                    if best_pair is None or score < best_pair[0]:
                        b_stop = self.repo.get_stop(b_sid)
                        a_stop = self.repo.get_stop(a_sid)
                        if b_stop and a_stop:
                            best_pair = (score, b_idx, a_idx, b_stop, a_stop)

            if best_pair is None:
                continue
            _, b_idx, a_idx, b_stop, a_stop = best_pair
            sig = (route.operator_code, route.route_number)

            walk1_m = round(origin_dist_map[b_stop.id])
            walk2_m = round(dest_dist_map[a_stop.id])
            walk1_min = estimate_walk_minutes(walk1_m, settings.default_walk_speed_m_per_min)
            walk2_min = estimate_walk_minutes(walk2_m, settings.default_walk_speed_m_per_min)
            bus_leg = self._build_bus_leg(route, b_stop, a_stop, b_idx, a_idx, now)
            coords = [(s.lat, s.lng) for s in bus_leg.route_stops]
            dist_km = estimate_route_distance_km(coords)
            _, fare_note = estimate_bus_fare_inr(route.operator_code, route.route_number, dist_km)

            effective_ride = bus_leg.ride_duration_min + bus_leg.traffic_delay_min
            include_wait = bus_leg.eta_minutes <= 45
            total_dur = (
                walk1_min + bus_leg.eta_minutes + effective_ride + walk2_min
                if include_wait
                else walk1_min + effective_ride + walk2_min
            )
            total_walk = walk1_m + walk2_m
            legs = []
            if walk1_m > 15:
                legs.append(
                    WalkLegOut(
                        duration_min=walk1_min,
                        distance_m=walk1_m,
                        from_name="Your location",
                        to_name=b_stop.name,
                        to_stop_id=b_stop.id,
                    )
                )
            legs.append(bus_leg)
            if walk2_m > 15:
                legs.append(
                    WalkLegOut(
                        duration_min=walk2_min,
                        distance_m=walk2_m,
                        from_name=a_stop.name,
                        to_name=dest_label,
                    )
                )

            dep_dt = now + timedelta(minutes=bus_leg.eta_minutes)
            arr_dt = dep_dt + timedelta(minutes=effective_ride)
            dep_ist = dep_dt.astimezone(IST)
            arr_ist = arr_dt.astimezone(IST)
            day_diff = (arr_ist.date() - dep_ist.date()).days
            dep_clock = dep_ist.strftime("%H:%M")
            arr_clock = arr_ist.strftime("%H:%M") + (f" (+{day_diff}d)" if day_diff > 0 else "")

            followup_labels = self._format_followup_departures(
                route, b_idx, bus_leg.eta_minutes, bus_leg.traffic_delay_min, now
            )

            mode_lbl = (
                "Metro"
                if route.operator_code.upper() == "METRO"
                else (
                    "Monorail"
                    if route.operator_code.upper() == "MONO"
                    else ("Train" if is_rail_operator(route.operator_code) else route.operator_code)
                )
            )
            fare_suffix = "" if bus_leg.estimated_fare_inr <= 0 else f" • ₹{bus_leg.estimated_fare_inr}"
            option = JourneyOptionOut(
                option_id=f"dir-{route.operator_code.lower()}-{route.route_number}",
                badge="fewest_transfers",
                total_duration_min=total_dur,
                total_walk_m=total_walk,
                transfers=0,
                next_bus_eta_min=bus_leg.eta_minutes,
                total_estimated_fare_inr=bus_leg.estimated_fare_inr,
                fare_note=fare_note,
                tracking_summary=self._tracking_summary([bus_leg]),
                traffic_level=bus_leg.traffic_level,
                traffic_delay_min=bus_leg.traffic_delay_min,
                traffic_label=bus_leg.traffic_label,
                route_title=route.route_name,
                runs_daily=route.runs_daily,
                operating_days=list(route.operating_days),
                departure_time_ist=dep_clock,
                arrival_time_ist=arr_clock,
                next_departures_ist=followup_labels,
                summary_line=f"{route.route_name} • Dep {dep_clock} → Arr {arr_clock}{fare_suffix}",
                legs=legs,
            )
            rank_score = bus_leg.eta_minutes + (bus_leg.ride_duration_min * 0.5) + (total_walk / 150.0)
            raw_direct.append((rank_score, option, sig))

        raw_direct.sort(key=lambda item: item[0])
        # Deduplicate by (operator_code, route_number) AFTER sorting so the fastest/closest variant wins
        deduped: list[tuple[float, JourneyOptionOut]] = []
        seen_direct: set[tuple[str, str]] = set()
        for entry in raw_direct:
            score, opt, sig = entry[0], entry[1], entry[2]
            if sig in seen_direct:
                continue
            seen_direct.add(sig)
            deduped.append((score, opt))
        return deduped

    def _expand_upcoming_queue(
        self,
        primary_options: list[JourneyOptionOut],
        now: datetime,
    ) -> list[JourneyOptionOut]:
        """Expand primary direct routes with upcoming follow-up departures in line if user misses #1."""
        queue: list[JourneyOptionOut] = list(primary_options)
        for opt in primary_options:
            bus_leg = next((l for l in opt.legs if isinstance(l, BusLegOut)), None)
            if not bus_leg or not opt.next_departures_ist:
                continue
            walk_total_min = sum(l.duration_min for l in opt.legs if isinstance(l, WalkLegOut))
            for idx_f, slot_str in enumerate(opt.next_departures_ist[:8]):
                # Parse "HH:MM (12m)" or "HH:MM (1h 20m)" or compute delta directly from HH:MM IST
                hhmm = slot_str.split(" ")[0]
                try:
                    hh, mm = map(int, hhmm.split(":"))
                    now_ist = now.astimezone(IST)
                    now_min = now_ist.hour * 60 + now_ist.minute
                    target_min = hh * 60 + mm
                    f_eta = target_min - now_min
                    if f_eta <= 0:
                        f_eta += 1440
                except Exception:
                    continue
                effective_f_ride = bus_leg.ride_duration_min + bus_leg.traffic_delay_min
                f_dep_dt = now + timedelta(minutes=f_eta)
                f_arr_dt = f_dep_dt + timedelta(minutes=effective_f_ride)
                f_dep_ist = f_dep_dt.astimezone(IST)
                f_arr_ist = f_arr_dt.astimezone(IST)
                f_day_diff = (f_arr_ist.date() - f_dep_ist.date()).days
                f_arr_clock = f_arr_ist.strftime("%H:%M") + (f" (+{f_day_diff}d)" if f_day_diff > 0 else "")
                include_w = f_eta <= 45
                f_dur = (
                    walk_total_min + f_eta + effective_f_ride
                    if include_w
                    else walk_total_min + effective_f_ride
                )
                f_leg = bus_leg.model_copy(update={"eta_minutes": f_eta, "tracking_source": "scheduled"})
                f_legs = [f_leg if isinstance(l, BusLegOut) else l for l in opt.legs]
                f_fare_suffix = "" if bus_leg.estimated_fare_inr <= 0 else f" • ₹{bus_leg.estimated_fare_inr}"
                base_title = opt.route_title or f"{bus_leg.operator_code} {bus_leg.route_number}"
                queue.append(
                    JourneyOptionOut(
                        option_id=f"{opt.option_id}-next-{idx_f + 1}",
                        badge="alternative",
                        total_duration_min=f_dur,
                        total_walk_m=opt.total_walk_m,
                        transfers=0,
                        next_bus_eta_min=f_eta,
                        total_estimated_fare_inr=bus_leg.estimated_fare_inr,
                        fare_note=opt.fare_note,
                        tracking_summary="scheduled",
                        traffic_level=bus_leg.traffic_level,
                        traffic_delay_min=bus_leg.traffic_delay_min,
                        traffic_label=bus_leg.traffic_label,
                        route_title=f"{base_title} (Next in line)",
                        runs_daily=opt.runs_daily,
                        operating_days=list(opt.operating_days),
                        departure_time_ist=hhmm,
                        arrival_time_ist=f_arr_clock,
                        next_departures_ist=opt.next_departures_ist[idx_f + 1 :],
                        summary_line=f"{base_title} • Next Dep {hhmm} → Arr {f_arr_clock}{f_fare_suffix}",
                        legs=f_legs,
                    )
                )
        # Keep top recommended primary route first, then order rest chronologically
        if len(queue) <= 1:
            return queue
        head = [o for o in queue if "-next-" not in o.option_id]
        followups = sorted((o for o in queue if "-next-" in o.option_id), key=lambda o: o.next_bus_eta_min)
        return head + followups[:80]

    def _find_past_direct_candidates(
        self,
        origin_dist_map: dict[str, float],
        dest_dist_map: dict[str, float],
        origin_route_ids: dict[str, RouteRecord],
        dest_route_ids: dict[str, RouteRecord],
        dest_label: str,
        now: datetime,
    ) -> list[JourneyOptionOut]:
        shared_ids = set(origin_route_ids.keys()) & set(dest_route_ids.keys())
        past_opts: list[JourneyOptionOut] = []
        seen: set[tuple[str, str, int]] = set()
        for rid in shared_ids:
            route = origin_route_ids[rid]
            best_pair = None
            for b_idx, b_sid in enumerate(route.stop_ids):
                if b_sid not in origin_dist_map:
                    continue
                for a_idx in range(b_idx + 1, len(route.stop_ids)):
                    a_sid = route.stop_ids[a_idx]
                    if a_sid not in dest_dist_map:
                        continue
                    walk_total = origin_dist_map[b_sid] + dest_dist_map[a_sid]
                    ride_min = sum(route.segment_minutes[b_idx:a_idx])
                    score = walk_total / 75.0 + ride_min
                    if best_pair is None or score < best_pair[0]:
                        b_stop = self.repo.get_stop(b_sid)
                        a_stop = self.repo.get_stop(a_sid)
                        if b_stop and a_stop:
                            best_pair = (score, b_idx, a_idx, b_stop, a_stop)
            if best_pair is None:
                continue
            _, b_idx, a_idx, b_stop, a_stop = best_pair
            self._append_past_options_for_route(
                route=route,
                b_stop=b_stop,
                a_stop=a_stop,
                b_idx=b_idx,
                a_idx=a_idx,
                walk1_m=round(origin_dist_map[b_stop.id]),
                walk2_m=round(dest_dist_map[a_stop.id]),
                dest_label=dest_label,
                now=now,
                seen=seen,
                past_opts=past_opts,
            )
        past_opts.sort(key=lambda o: o.minutes_ago or 9999)
        return past_opts[:15]

    @staticmethod
    def _format_followup_departures(
        route: RouteRecord,
        board_idx: int,
        eta_minutes: int,
        delay_min: int,
        now: datetime,
    ) -> list[str]:
        raw_slots = ArrivalEngine._compute_scheduled_eta_slots(
            route, board_idx, now, max_slots=16, window_min=1440
        )
        followup_etas: list[int] = [
            max(1, s + delay_min)
            for s in raw_slots
            if (s + delay_min) > eta_minutes + 2
        ][:12]
        labels: list[str] = []
        for f_eta in followup_etas:
            f_clock = (now + timedelta(minutes=f_eta)).astimezone(IST).strftime("%H:%M")
            if f_eta < 60:
                labels.append(f"{f_clock} ({f_eta}m)")
            else:
                fh, fm = f_eta // 60, f_eta % 60
                dur_s = f"{fh}h" if fm == 0 else f"{fh}h {fm}m"
                labels.append(f"{f_clock} ({dur_s})")
        return labels

    def _append_past_options_for_route(
        self,
        *,
        route: RouteRecord,
        b_stop: StopRecord,
        a_stop: StopRecord,
        b_idx: int,
        a_idx: int,
        walk1_m: int,
        walk2_m: int,
        dest_label: str,
        now: datetime,
        seen: set[tuple[str, str, int]],
        past_opts: list[JourneyOptionOut],
    ) -> None:
        past_slots = ArrivalEngine._compute_past_minutes_ago_slots(
            route, b_idx, now, max_slots=2
        )
        if not past_slots:
            return
        base_leg = self._build_bus_leg(route, b_stop, a_stop, b_idx, a_idx, now)
        coords = [(s.lat, s.lng) for s in base_leg.route_stops]
        dist_km = estimate_route_distance_km(coords)
        _, fare_note = estimate_bus_fare_inr(route.operator_code, route.route_number, dist_km)
        walk1_min = estimate_walk_minutes(walk1_m, settings.default_walk_speed_m_per_min)
        walk2_min = estimate_walk_minutes(walk2_m, settings.default_walk_speed_m_per_min)
        legs = []
        if walk1_m > 15:
            legs.append(
                WalkLegOut(
                    duration_min=walk1_min,
                    distance_m=walk1_m,
                    from_name="Your location",
                    to_name=b_stop.name,
                    to_stop_id=b_stop.id,
                )
            )
        legs.append(
            base_leg.model_copy(
                update={"eta_minutes": -past_slots[0], "tracking_source": "scheduled"}
            )
        )
        if walk2_m > 15:
            legs.append(
                WalkLegOut(
                    duration_min=walk2_min,
                    distance_m=walk2_m,
                    from_name=a_stop.name,
                    to_name=dest_label,
                )
            )
        fare_suffix = "" if base_leg.estimated_fare_inr <= 0 else f" • ₹{base_leg.estimated_fare_inr}"
        for ago in past_slots:
            key = (route.operator_code, route.route_number, ago)
            if key in seen:
                continue
            seen.add(key)
            dep_ist = (now - timedelta(minutes=ago)).astimezone(IST)
            arr_ist = dep_ist + timedelta(minutes=base_leg.ride_duration_min)
            day_diff = (arr_ist.date() - dep_ist.date()).days
            dep_clock = dep_ist.strftime("%H:%M")
            arr_clock = arr_ist.strftime("%H:%M") + (f" (+{day_diff}d)" if day_diff > 0 else "")
            total_dur = walk1_min + base_leg.ride_duration_min + walk2_min
            past_opts.append(
                JourneyOptionOut(
                    option_id=f"past-{route.operator_code.lower()}-{route.route_number}-{ago}",
                    badge="alternative",
                    total_duration_min=total_dur,
                    total_walk_m=walk1_m + walk2_m,
                    transfers=0,
                    next_bus_eta_min=-ago,
                    total_estimated_fare_inr=base_leg.estimated_fare_inr,
                    fare_note=fare_note,
                    tracking_summary="scheduled",
                    traffic_level="clear",
                    traffic_delay_min=0,
                    traffic_label="Departed on timetable",
                    route_title=route.route_name,
                    runs_daily=route.runs_daily,
                    operating_days=list(route.operating_days),
                    departure_time_ist=dep_clock,
                    arrival_time_ist=arr_clock,
                    is_past=True,
                    minutes_ago=ago,
                    summary_line=f"{route.route_name} • Departed {dep_clock} ({ago}m ago){fare_suffix}",
                    legs=legs,
                )
            )

    def _collect_corridor_stops(
        self,
        b_stop: StopRecord,
        a_stop: StopRecord,
        mode_kind: str,
    ) -> list[StopRecord]:
        """Collect real intermediate same-mode stations along the corridor for accurate tracking."""
        dx = a_stop.lng - b_stop.lng
        dy = a_stop.lat - b_stop.lat
        denom = dx * dx + dy * dy
        if denom <= 1e-8 or b_stop.id == a_stop.id:
            return []

        norm = math.sqrt(denom)
        if mode_kind in {"rail_express", "rail_local"}:
            max_perp_km = 38.0 if mode_kind == "rail_express" else 4.0

            def _ok(s: StopRecord) -> bool:
                return is_rail_operator(s.operator_code) and s.operator_code.upper() not in {
                    "METRO",
                    "MONO",
                }
        elif mode_kind == "metro":
            max_perp_km = 3.5

            def _ok(s: StopRecord) -> bool:
                return s.operator_code.upper() == "METRO"
        elif mode_kind == "mono":
            max_perp_km = 3.0

            def _ok(s: StopRecord) -> bool:
                return s.operator_code.upper() == "MONO"
        else:
            max_perp_km = 32.0 if mode_kind == "bus_express" else 2.2

            def _ok(s: StopRecord) -> bool:
                return not is_rail_operator(s.operator_code)

        candidates: list[tuple[float, float, StopRecord]] = []
        for s in self.repo.store.stops.values():
            if s.id in {b_stop.id, a_stop.id} or not _ok(s):
                continue
            if (
                haversine_distance_m(b_stop.lat, b_stop.lng, s.lat, s.lng) < 600
                or haversine_distance_m(a_stop.lat, a_stop.lng, s.lat, s.lng) < 600
            ):
                continue
            vx = s.lng - b_stop.lng
            vy = s.lat - b_stop.lat
            t = (vx * dx + vy * dy) / denom
            if not (0.06 <= t <= 0.94):
                continue
            perp_km = abs(vx * dy - vy * dx) / norm * 111.0
            if perp_km <= max_perp_km:
                candidates.append((t, perp_km, s))

        candidates.sort(key=lambda item: (item[0], item[1]))
        selected: list[StopRecord] = []
        last_t = -1.0
        for t, _, stop in candidates:
            if t - last_t < 0.055:
                continue
            if any(stop.name.lower() == prev.name.lower() for prev in selected):
                continue
            selected.append(stop)
            last_t = t

        if len(selected) > 8:
            step = len(selected) / 8.0
            selected = [selected[int(i * step)] for i in range(8)]
        return selected

    def _register_pan_india_route(
        self,
        *,
        route_id: str,
        op_code: str,
        route_num: str,
        route_name: str,
        direction_name: str,
        b_stop: StopRecord,
        a_stop: StopRecord,
        mid_stops: list[StopRecord],
        speed_kmh: float,
        mode_kind: str,
        departure_minutes_override: tuple[int, ...] = (),
        now: datetime,
    ) -> RouteRecord:
        """Persist synthetic corridor stops & route in store so /live and /schedule never 404."""
        if op_code not in self.repo.store.operators:
            self.repo.store.operators[op_code] = OperatorRecord(
                id=deterministic_uuid(f"op:{op_code}"),
                code=op_code,
                name=op_code,
                status="active",
                live_gps_available=False,
                last_feed_sync_at=now,
            )

        chain = [b_stop, *mid_stops]
        if a_stop.id == b_stop.id:
            terminal_clone = StopRecord(
                id=deterministic_uuid(f"{a_stop.id}:terminal"),
                operator_code=a_stop.operator_code,
                external_id=f"{a_stop.external_id}-dest",
                name=f"{a_stop.name} Terminus",
                lat=a_stop.lat + 0.005,
                lng=a_stop.lng + 0.005,
            )
            chain.append(terminal_clone)
        else:
            chain.append(a_stop)

        for st in chain:
            if st.id not in self.repo.store.stops:
                self.repo.store.stops[st.id] = st

        seg_mins: list[int] = []
        for s1, s2 in zip(chain[:-1], chain[1:]):
            seg_km = max(
                0.8,
                (haversine_distance_m(s1.lat, s1.lng, s2.lat, s2.lng) / 1000.0) * 1.25,
            )
            seg_mins.append(max(3, round((seg_km / speed_kmh) * 60.0)))

        headway_map = {
            "rail_express": 120,
            "rail_local": 20,
            "metro": 8,
            "mono": 12,
            "bus_express": 45,
            "bus_city": 15,
        }
        first_hr = 4 if mode_kind == "rail_express" else (6 if mode_kind in {"metro", "mono"} else 5)
        route = RouteRecord(
            id=route_id,
            operator_code=op_code,
            external_id=f"pan-india-{mode_kind}-{route_num}",
            route_number=route_num,
            route_name=route_name,
            direction_name=direction_name,
            stop_ids=tuple(s.id for s in chain),
            segment_minutes=tuple(seg_mins),
            headway_minutes=headway_map.get(mode_kind, 20),
            first_bus_hour_ist=first_hr,
            last_bus_hour_ist=23,
            departure_minutes_ist=departure_minutes_override,
            operating_days=("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
            runs_daily=True,
        )
        self.repo.store.routes[route_id] = route
        return route

    def _build_single_pan_india_option(
        self,
        *,
        mode_kind: str,
        b_stop: StopRecord,
        a_stop: StopRecord,
        walk1_dist: float,
        walk2_dist: float,
        road_km: float,
        dest_label: str,
        now: datetime,
        badge: str = "recommended",
        custom_route_number: Optional[str] = None,
        custom_title: Optional[str] = None,
        departure_minutes_override: tuple[int, ...] = (),
    ) -> JourneyOptionOut:
        is_intercity = road_km > 40.0
        if mode_kind == "rail_express":
            op_code = "IR"
            route_num = custom_route_number or ("SF-EXP" if road_km > 150 else "EXP-RAIL")
            speed_kmh = 72.0 if road_km > 80 else 58.0
            fare_inr, fare_note = estimate_bus_fare_inr(op_code, route_num, road_km)
        elif mode_kind == "rail_local":
            op_code = "IR"
            route_num = custom_route_number or "LOCAL-EMU"
            speed_kmh = 46.0
            fare_inr, fare_note = estimate_bus_fare_inr("RAIL", route_num, road_km)
        elif mode_kind == "metro":
            op_code = "METRO"
            route_num = custom_route_number or "METRO-LINE"
            speed_kmh = 40.0
            fare_inr, fare_note = estimate_bus_fare_inr("METRO", "METRO-LINE", road_km)
        elif mode_kind == "mono":
            op_code = "MONO"
            route_num = custom_route_number or "MONO-LINE"
            speed_kmh = 34.0
            fare_inr, fare_note = estimate_bus_fare_inr("MONO", "MONO-LINE", road_km)
        elif mode_kind == "bus_express":
            in_mh = 15.6 <= b_stop.lat <= 22.1 and 72.6 <= b_stop.lng <= 80.9
            op_code = "MSRTC" if in_mh else "STATE BUS"
            route_num = custom_route_number or "EXPRESS"
            speed_kmh = 50.0
            fare_inr, fare_note = estimate_bus_fare_inr(op_code, route_num, road_km)
        else:  # bus_city
            op_code, _ = _infer_city_operator(b_stop.lat, b_stop.lng)
            route_num = custom_route_number or "CITY BUS"
            speed_kmh = 18.0
            fare_inr, fare_note = estimate_bus_fare_inr(op_code, route_num, road_km)

        mid_stops = self._collect_corridor_stops(b_stop, a_stop, mode_kind)
        title_str = custom_title or f"{op_code} {route_num} ({b_stop.name} → {a_stop.name})"
        route_id = deterministic_uuid(f"pan-india:{mode_kind}:{route_num}:{b_stop.id}:{a_stop.id}")
        synth_route = self._register_pan_india_route(
            route_id=route_id,
            op_code=op_code,
            route_num=route_num,
            route_name=title_str,
            direction_name=f"Towards {dest_label}",
            b_stop=b_stop,
            a_stop=a_stop,
            mid_stops=mid_stops,
            speed_kmh=speed_kmh,
            mode_kind=mode_kind,
            departure_minutes_override=departure_minutes_override,
            now=now,
        )

        eta = self.arrival_engine.estimate_next_arrival(synth_route, b_stop.id, now)
        eta_wait = eta.eta_minutes
        base_ride_min = max(5, sum(synth_route.segment_minutes))
        t_level, delay_min, t_label = classify_traffic(
            None, now, base_minutes=base_ride_min, operator_code=op_code
        )
        ride_min = base_ride_min + delay_min

        walk1_m = round(walk1_dist)
        walk2_m = round(walk2_dist)
        walk1_min = estimate_walk_minutes(walk1_m, settings.default_walk_speed_m_per_min)
        walk2_min = estimate_walk_minutes(walk2_m, settings.default_walk_speed_m_per_min)

        chain_briefs = [
            self._to_stop_brief(self.repo.store.stops[sid])
            for sid in synth_route.stop_ids
            if sid in self.repo.store.stops
        ]
        b_brief = chain_briefs[0]
        a_brief = chain_briefs[-1]
        leg = BusLegOut(
            operator_code=op_code,
            route_id=synth_route.id,
            route_number=route_num,
            headsign=f"Towards {dest_label}",
            tracking_source=eta.tracking_source,
            eta_minutes=eta_wait,
            ride_duration_min=ride_min,
            stops_count=max(1, len(chain_briefs) - 1),
            estimated_fare_inr=fare_inr,
            vehicle_number=eta.vehicle_number,
            traffic_level=t_level,
            traffic_delay_min=delay_min,
            traffic_label=t_label,
            live_speed_kmh=eta.live_speed_kmh,
            board_stop=b_brief,
            alight_stop=a_brief,
            intermediate_stops=[s.name for s in chain_briefs[1:-1]],
            route_stops=chain_briefs,
        )

        legs = []
        if walk1_m > 15:
            legs.append(
                WalkLegOut(
                    duration_min=walk1_min,
                    distance_m=walk1_m,
                    from_name="Your location",
                    to_name=b_stop.name,
                    to_stop_id=b_stop.id,
                )
            )
        legs.append(leg)
        if walk2_m > 15:
            legs.append(
                WalkLegOut(
                    duration_min=walk2_min,
                    distance_m=walk2_m,
                    from_name=a_stop.name,
                    to_name=dest_label,
                )
            )

        include_wait = eta_wait <= 45
        total_dur = (
            walk1_min + eta_wait + ride_min + walk2_min
            if include_wait
            else walk1_min + ride_min + walk2_min
        )
        dep_dt = now + timedelta(minutes=eta_wait)
        arr_dt = dep_dt + timedelta(minutes=ride_min)
        dep_ist = dep_dt.astimezone(IST)
        arr_ist = arr_dt.astimezone(IST)
        day_diff = (arr_ist.date() - dep_ist.date()).days
        dep_clock = dep_ist.strftime("%H:%M")
        arr_clock = arr_ist.strftime("%H:%M") + (f" (+{day_diff}d)" if day_diff > 0 else "")
        next_deps = self._format_followup_departures(
            synth_route, 0, eta_wait, delay_min, now
        )
        fare_suffix = "" if fare_inr <= 0 else f" • ₹{fare_inr}"

        return JourneyOptionOut(
            option_id=f"india-{mode_kind}-{op_code.lower()}-{route_num.lower().replace(' ', '-')}",
            badge=badge,
            total_duration_min=total_dur,
            total_walk_m=walk1_m + walk2_m,
            transfers=1 if is_intercity else 0,
            next_bus_eta_min=eta_wait,
            total_estimated_fare_inr=fare_inr,
            fare_note=fare_note,
            tracking_summary=eta.tracking_source,
            traffic_level=t_level,
            traffic_delay_min=delay_min,
            traffic_label=t_label,
            route_title=title_str,
            runs_daily=True,
            operating_days=["Daily"],
            departure_time_ist=dep_clock,
            arrival_time_ist=arr_clock,
            next_departures_ist=next_deps,
            summary_line=f"{title_str} • Dep {dep_clock} → Arr {arr_clock}{fare_suffix}",
            legs=legs,
        )

    def _build_pan_india_fallback(
        self,
        request: JourneyPlanRequest,
        origin_stops: list[tuple[StopRecord, float]],
        dest_stops: list[tuple[StopRecord, float]],
        nearest_hub: Optional[MasterHubOut],
        now: datetime,
    ) -> tuple[list[JourneyOptionOut], list[JourneyOptionOut], str]:
        dest_label = request.destination.name or "Destination"
        travel_mode = (request.travel_mode or "all").lower()
        prefer_rail = travel_mode in {"train", "local", "metro", "mono", "express_train"}

        mode_origin = [p for p in origin_stops if matches_travel_mode(p[0].operator_code, travel_mode)]
        mode_dest = [p for p in dest_stops if matches_travel_mode(p[0].operator_code, travel_mode)]
        chosen_origins = mode_origin or origin_stops
        chosen_dests = mode_dest or dest_stops

        if chosen_origins:
            b_stop, walk1_dist = chosen_origins[0]
        elif nearest_hub is not None and not prefer_rail:
            b_stop = StopRecord(
                id=nearest_hub.stop_id,
                operator_code=nearest_hub.operator_code,
                external_id=nearest_hub.stop_id,
                name=nearest_hub.name,
                lat=nearest_hub.lat,
                lng=nearest_hub.lng,
            )
            walk1_dist = float(nearest_hub.walking_distance_m)
        else:
            op_code = "IR" if prefer_rail else _infer_city_operator(request.origin.lat, request.origin.lng)[0]
            station_suffix = "Railway Junction" if travel_mode in {"train", "express_train"} else (
                "Metro Station" if travel_mode == "metro" else (
                    "Local Station" if travel_mode == "local" else "Bus Stand"
                )
            )
            b_stop = StopRecord(
                id=deterministic_uuid(f"virt:{travel_mode}:{request.origin.lat:.4f}:{request.origin.lng:.4f}"),
                operator_code=op_code,
                external_id="virt-origin",
                name=f"Nearest {station_suffix}",
                lat=request.origin.lat,
                lng=request.origin.lng,
            )
            walk1_dist = 200.0 if prefer_rail else 150.0

        if chosen_dests:
            a_stop, walk2_dist = chosen_dests[0]
        else:
            dest_op = "IR" if prefer_rail else _infer_city_operator(request.destination.lat, request.destination.lng)[0]
            dest_suffix = "Junction" if travel_mode in {"train", "express_train"} else (
                "Metro" if travel_mode == "metro" else (
                    "Station" if travel_mode == "local" else "Stop"
                )
            )
            a_stop = StopRecord(
                id=deterministic_uuid(f"virt:{travel_mode}:{request.destination.lat:.4f}:{request.destination.lng:.4f}"),
                operator_code=dest_op,
                external_id="virt-dest",
                name=f"{dest_label} {dest_suffix}",
                lat=request.destination.lat,
                lng=request.destination.lng,
            )
            walk2_dist = 200.0 if prefer_rail else 150.0

        road_km = max(
            1.0,
            (haversine_distance_m(b_stop.lat, b_stop.lng, a_stop.lat, a_stop.lng) / 1000.0) * 1.25,
        )
        is_intercity = road_km > 40.0

        def _make(
            kind: str,
            badge: str = "recommended",
            *,
            custom_route_number: Optional[str] = None,
            custom_title: Optional[str] = None,
            departure_minutes_override: tuple[int, ...] = (),
        ) -> JourneyOptionOut:
            return self._build_single_pan_india_option(
                mode_kind=kind,
                b_stop=b_stop,
                a_stop=a_stop,
                walk1_dist=walk1_dist,
                walk2_dist=walk2_dist,
                road_km=road_km,
                dest_label=dest_label,
                now=now,
                badge=badge,
                custom_route_number=custom_route_number,
                custom_title=custom_title,
                departure_minutes_override=departure_minutes_override,
            )

        if travel_mode == "express_train":
            sf_opt = _make("rail_express", "recommended")
            mail_opt = _make(
                "rail_express",
                "fastest" if road_km < 120 else "alternative",
                custom_route_number="EXP-MAIL",
                custom_title=f"Indian Railways Mail / Express ({b_stop.name} → {a_stop.name})",
                departure_minutes_override=(300, 450, 600, 750, 900, 1050, 1200, 1350),
            )
            note = f"Indian Railways intercity corridor to {dest_label} (~{road_km:.0f} km)."
            return [sf_opt, mail_opt], [], note
        if travel_mode == "local":
            opt = _make("rail_express" if road_km > 90 else "rail_local", "recommended")
            note = f"Rail corridor to {dest_label} (~{road_km:.0f} km)."
            return [opt], [], note
        if travel_mode == "metro":
            opt = _make("metro", "recommended")
            note = f"Rapid Metro corridor estimate to {dest_label} (~{road_km:.0f} km)."
            return [opt], [], note
        if travel_mode == "mono":
            opt = _make("mono", "recommended")
            note = f"Monorail corridor estimate to {dest_label} (~{road_km:.0f} km)."
            return [opt], [], note
        if travel_mode == "express_bus":
            opt = _make("bus_express", "recommended")
            note = f"Intercity State Express Bus corridor to {dest_label} (~{road_km:.0f} km)."
            return [opt], [], note
        if travel_mode == "city_bus":
            opt = _make("bus_city", "recommended")
            alt_opt = _make(
                "bus_city",
                "fastest",
                custom_route_number="AC-EXP",
                custom_title=f"{op_code if 'op_code' in locals() else _infer_city_operator(b_stop.lat, b_stop.lng)[0]} AC Express ({b_stop.name} → {a_stop.name})",
            )
            note = f"City Bus corridor from {b_stop.name} to {dest_label} (~{road_km:.0f} km)."
            return [opt, alt_opt], [], note
        if travel_mode == "train":
            primary = _make("rail_express" if is_intercity else "rail_local", "recommended")
            secondary = _make("rail_local" if is_intercity else "metro", "alternative")
            note = f"Pan-India Rail corridor to {dest_label} (~{road_km:.0f} km)."
            return [primary], [secondary], note
        if travel_mode == "bus":
            primary = _make("bus_express" if is_intercity else "bus_city", "recommended")
            secondary = _make(
                "bus_express" if is_intercity else "bus_city",
                "fastest" if not is_intercity else "alternative",
                custom_route_number="AC-VOLVO" if is_intercity else "AC-EXP",
            )
            note = f"Pan-India Bus corridor from {b_stop.name} to {dest_label} (~{road_km:.0f} km)."
            return ([], [primary, secondary], note) if is_intercity else ([primary, secondary], [], note)

        # travel_mode == "all"
        if is_intercity:
            rail_opt = _make("rail_express", "fastest")
            bus_opt = _make("bus_express", "alternative")
            note = f"Pan-India Express Train & State Bus options to {dest_label} (~{road_km:.0f} km)."
            return [rail_opt], [bus_opt], note

        bus_opt = _make("bus_city", "recommended")
        rail_opt = _make("rail_local", "alternative")
        note = (
            f"Using Pan-India stops ({b_stop.name} → {a_stop.name}, ~{road_km:.1f} km)."
        )
        return [bus_opt], [rail_opt], note

    def _build_fallback_past_options(
        self,
        fb_options: list[JourneyOptionOut],
        dest_label: str,
        now: datetime,
    ) -> list[JourneyOptionOut]:
        past_opts: list[JourneyOptionOut] = []
        seen: set[tuple[str, str, int]] = set()
        for opt in fb_options:
            bus_leg = next((l for l in opt.legs if isinstance(l, BusLegOut)), None)
            if not bus_leg:
                continue
            route = self.repo.get_route(bus_leg.route_id)
            if route is None or len(route.stop_ids) < 2:
                continue
            b_stop = self.repo.get_stop(route.stop_ids[0])
            a_stop = self.repo.get_stop(route.stop_ids[-1])
            if not b_stop or not a_stop:
                continue
            walk1_m = next((l.distance_m for l in opt.legs if isinstance(l, WalkLegOut) and l.to_stop_id == b_stop.id), 0)
            walk2_m = next((l.distance_m for l in opt.legs if isinstance(l, WalkLegOut) and l.from_name == a_stop.name), 0)
            self._append_past_options_for_route(
                route=route,
                b_stop=b_stop,
                a_stop=a_stop,
                b_idx=0,
                a_idx=len(route.stop_ids) - 1,
                walk1_m=walk1_m,
                walk2_m=walk2_m,
                dest_label=dest_label,
                now=now,
                seen=seen,
                past_opts=past_opts,
            )
        past_opts.sort(key=lambda o: o.minutes_ago or 9999)
        return past_opts[:10]

    def _merge_nearby_rail_stops(
        self,
        base_stops: list[tuple[StopRecord, float]],
        lat: float,
        lng: float,
        allowed_ops: Optional[set[str]],
        travel_mode: str = "all",
        include_intercity_terminals: bool = False,
    ) -> list[tuple[StopRecord, float]]:
        if travel_mode == "city_bus":
            return base_stops
        seen_ids = {s.id for s, _ in base_stops}
        merged = list(base_stops)
        wide = self.repo.find_nearby_stops(lat, lng, radius_m=2800, limit=340)
        for stop, dist in wide:
            if stop.id in seen_ids:
                continue
            is_special_hub = (
                is_rail_operator(stop.operator_code)
                or stop.operator_code.upper() in EXPRESS_BUS_OPERATORS
            )
            if is_special_hub:
                mode_ok = matches_travel_mode(stop.operator_code, travel_mode)
                op_ok = allowed_ops is None or stop.operator_code.upper() in allowed_ops
                if mode_ok and op_ok:
                    merged.append((stop, dist))
                    seen_ids.add(stop.id)

        if include_intercity_terminals and travel_mode in {
            "all",
            "train",
            "express_train",
            "bus",
            "express_bus",
        }:
            intercity_wide = self.repo.find_nearby_stops(lat, lng, radius_m=15000, limit=480)
            for stop, dist in intercity_wide:
                if stop.id in seen_ids:
                    continue
                op_u = stop.operator_code.upper()
                if op_u != "IR" and op_u not in EXPRESS_BUS_OPERATORS:
                    continue
                mode_ok = matches_travel_mode(stop.operator_code, travel_mode)
                op_ok = allowed_ops is None or stop.operator_code.upper() in allowed_ops
                if mode_ok and op_ok:
                    merged.append((stop, dist))
                    seen_ids.add(stop.id)
        return merged

    def plan_journeys(
        self, request: JourneyPlanRequest, now_utc: Optional[datetime] = None
    ) -> JourneyPlanResponse:
        now = now_utc or datetime.now(timezone.utc)
        travel_mode = (request.travel_mode or "all").lower()
        allowed_ops = (
            {code.upper() for code in request.operator_codes}
            if request.operator_codes
            else None
        )
        od_dist_m = haversine_distance_m(
            request.origin.lat,
            request.origin.lng,
            request.destination.lat,
            request.destination.lng,
        )
        is_intercity_query = od_dist_m > 30000 or travel_mode in {
            "express_train",
            "express_bus",
        }
        hubs = self.repo.find_master_hubs(request.origin.lat, request.origin.lng, radius_m=6000, limit=3)
        nearest_hub = self._build_master_hub_out(*hubs[0]) if hubs else None

        origin_stops = self.repo.find_nearby_stops(
            request.origin.lat, request.origin.lng, radius_m=request.max_walk_m, limit=250
        )
        if not origin_stops and request.max_walk_m < FALLBACK_WALK_RADIUS_M:
            origin_stops = self.repo.find_nearby_stops(
                request.origin.lat, request.origin.lng, radius_m=FALLBACK_WALK_RADIUS_M, limit=250
            )
        origin_stops = self._merge_nearby_rail_stops(
            origin_stops,
            request.origin.lat,
            request.origin.lng,
            allowed_ops,
            travel_mode,
            include_intercity_terminals=is_intercity_query,
        )

        dest_stops = self.repo.find_nearby_stops(
            request.destination.lat, request.destination.lng, radius_m=request.max_walk_m, limit=250
        )
        if not dest_stops and request.max_walk_m < FALLBACK_WALK_RADIUS_M:
            dest_stops = self.repo.find_nearby_stops(
                request.destination.lat, request.destination.lng, radius_m=FALLBACK_WALK_RADIUS_M, limit=250
            )
        dest_stops = self._merge_nearby_rail_stops(
            dest_stops,
            request.destination.lat,
            request.destination.lng,
            allowed_ops,
            travel_mode,
            include_intercity_terminals=is_intercity_query,
        )

        if not origin_stops or not dest_stops:
            fb_one_way, fb_master, note = self._build_pan_india_fallback(
                request, origin_stops, dest_stops, nearest_hub, now
            )
            combined_fb = (fb_one_way + fb_master)[: request.limit]
            dest_label_fb = request.destination.name or "Destination"
            return JourneyPlanResponse(
                origin=Coordinate(lat=request.origin.lat, lng=request.origin.lng),
                destination=request.destination,
                options=combined_fb,
                one_way_options=fb_one_way,
                upcoming_options=self._expand_upcoming_queue(fb_one_way, now),
                master_options=fb_master,
                past_options=self._build_fallback_past_options(
                    fb_one_way + fb_master, dest_label_fb, now
                ),
                nearest_master_hub=nearest_hub,
                coverage_note=note,
            )

        origin_dist_map = {stop.id: dist for stop, dist in origin_stops}
        dest_dist_map = {stop.id: dist for stop, dist in dest_stops}
        dest_label = request.destination.name or "Destination"

        origin_route_ids: dict[str, RouteRecord] = {}
        for stop, _ in origin_stops:
            for route in self.repo.list_routes_for_stop(stop.id):
                if self._route_allowed(route, allowed_ops, travel_mode):
                    origin_route_ids[route.id] = route

        dest_route_ids: dict[str, RouteRecord] = {}
        for stop, _ in dest_stops:
            for route in self.repo.list_routes_for_stop(stop.id):
                if self._route_allowed(route, allowed_ops, travel_mode):
                    dest_route_ids[route.id] = route

        # 1. One Way (Direct 0-transfer buses — widen to 2.5 km arterial stops if fewer than 6 direct options)
        raw_direct = self._find_direct_candidates(
            origin_dist_map,
            dest_dist_map,
            origin_route_ids,
            dest_route_ids,
            dest_label,
            now,
        )
        if len(raw_direct) < 6 and request.max_walk_m < 2500:
            wide_origin = self.repo.find_nearby_stops(
                request.origin.lat, request.origin.lng, radius_m=2500, limit=350
            )
            wide_dest = self.repo.find_nearby_stops(
                request.destination.lat, request.destination.lng, radius_m=2500, limit=350
            )
            wide_origin = self._merge_nearby_rail_stops(
                wide_origin,
                request.origin.lat,
                request.origin.lng,
                allowed_ops,
                travel_mode,
                include_intercity_terminals=is_intercity_query,
            )
            wide_dest = self._merge_nearby_rail_stops(
                wide_dest,
                request.destination.lat,
                request.destination.lng,
                allowed_ops,
                travel_mode,
                include_intercity_terminals=is_intercity_query,
            )
            wide_o_map = {s.id: d for s, d in wide_origin}
            wide_d_map = {s.id: d for s, d in wide_dest}
            wide_o_routes = {
                r.id: r
                for s, _ in wide_origin
                for r in self.repo.list_routes_for_stop(s.id)
                if self._route_allowed(r, allowed_ops, travel_mode)
            }
            wide_d_routes = {
                r.id: r
                for s, _ in wide_dest
                for r in self.repo.list_routes_for_stop(s.id)
                if self._route_allowed(r, allowed_ops, travel_mode)
            }
            wide_direct = self._find_direct_candidates(
                wide_o_map,
                wide_d_map,
                wide_o_routes,
                wide_d_routes,
                dest_label,
                now,
            )
            seen_direct_ids = {opt.option_id for _, opt in raw_direct}
            for score, opt in wide_direct:
                if opt.option_id not in seen_direct_ids:
                    seen_direct_ids.add(opt.option_id)
                    raw_direct.append((score + 8.0, opt))
            raw_direct.sort(key=lambda item: item[0])
            if wide_o_map and wide_d_map:
                for sid, d in wide_o_map.items():
                    origin_dist_map.setdefault(sid, d)
                for sid, d in wide_d_map.items():
                    dest_dist_map.setdefault(sid, d)
                origin_route_ids.update(wide_o_routes)
                dest_route_ids.update(wide_d_routes)

        one_way_options: list[JourneyOptionOut] = []
        for idx, (_, opt) in enumerate(raw_direct[:55]):
            badge = "recommended" if idx == 0 else ("fastest" if idx == 1 else "fewest_transfers")
            one_way_options.append(opt.model_copy(update={"badge": badge}))

        past_options = self._find_past_direct_candidates(
            origin_dist_map,
            dest_dist_map,
            origin_route_ids,
            dest_route_ids,
            dest_label,
            now,
        )

        # 2. Master (Multi-bus interchange + Master Hub onward connections)
        raw_master: list[tuple[float, JourneyOptionOut]] = []
        seen_master: set[tuple] = set()

        if request.max_transfers >= 1:
            dest_route_id_set = set(dest_route_ids.keys())
            for r1 in origin_route_ids.values():
                best_board = None
                for b_idx, b_sid in enumerate(r1.stop_ids):
                    if b_sid in origin_dist_map:
                        if best_board is None or origin_dist_map[b_sid] < best_board[0]:
                            best_board = (origin_dist_map[b_sid], b_idx, b_sid)
                if best_board is None:
                    continue
                _, b_idx, b_sid = best_board
                b_stop = self.repo.get_stop(b_sid)
                if not b_stop:
                    continue

                for t1_idx in range(b_idx + 1, len(r1.stop_ids)):
                    t1_stop = self.repo.get_stop(r1.stop_ids[t1_idx])
                    if not t1_stop:
                        continue

                    nearby_x = self.repo.find_nearby_stops(
                        t1_stop.lat, t1_stop.lng, radius_m=TRANSFER_WALK_MAX_M, limit=14
                    )
                    for t2_stop, transfer_dist_m in nearby_x:
                        for r2 in self.repo.list_routes_for_stop(t2_stop.id):
                            if r2.id == r1.id or r2.id not in dest_route_id_set:
                                continue
                            sig = (
                                "1t",
                                r1.operator_code,
                                r1.route_number,
                                r2.operator_code,
                                r2.route_number,
                                t1_stop.name.lower(),
                            )
                            if sig in seen_master:
                                continue

                            t2_idx = r2.stop_ids.index(t2_stop.id)
                            a_idx_best = None
                            for a_idx in range(t2_idx + 1, len(r2.stop_ids)):
                                a_sid = r2.stop_ids[a_idx]
                                if a_sid in dest_dist_map:
                                    if a_idx_best is None or dest_dist_map[a_sid] < a_idx_best[0]:
                                        a_idx_best = (dest_dist_map[a_sid], a_idx, a_sid)
                            if a_idx_best is None:
                                continue
                            _, a_idx, a_sid = a_idx_best
                            a_stop = self.repo.get_stop(a_sid)
                            if not a_stop:
                                continue

                            seen_master.add(sig)
                            walk1_m = round(origin_dist_map[b_stop.id])
                            walk_x_m = round(transfer_dist_m)
                            walk2_m = round(dest_dist_map[a_stop.id])

                            walk1_min = estimate_walk_minutes(walk1_m)
                            walk_x_min = estimate_walk_minutes(walk_x_m)
                            walk2_min = estimate_walk_minutes(walk2_m)

                            leg1 = self._build_bus_leg(r1, b_stop, t1_stop, b_idx, t1_idx, now)
                            leg2 = self._build_bus_leg(r2, t2_stop, a_stop, t2_idx, a_idx, now)

                            transfer_wait = max(TRANSFER_BUFFER_MIN, min(leg2.eta_minutes, 10))
                            total_dur = (
                                walk1_min
                                + leg1.eta_minutes
                                + leg1.ride_duration_min
                                + walk_x_min
                                + transfer_wait
                                + leg2.ride_duration_min
                                + walk2_min
                            )
                            total_walk = walk1_m + walk_x_m + walk2_m
                            total_fare = leg1.estimated_fare_inr + leg2.estimated_fare_inr

                            legs = []
                            if walk1_m > 15:
                                legs.append(
                                    WalkLegOut(
                                        duration_min=walk1_min,
                                        distance_m=walk1_m,
                                        from_name="Your location",
                                        to_name=b_stop.name,
                                        to_stop_id=b_stop.id,
                                    )
                                )
                            legs.append(leg1)
                            legs.append(
                                WalkLegOut(
                                    duration_min=max(1, walk_x_min),
                                    distance_m=walk_x_m,
                                    from_name=t1_stop.name,
                                    to_name=t2_stop.name,
                                    to_stop_id=t2_stop.id,
                                )
                            )
                            legs.append(leg2)
                            if walk2_m > 15:
                                legs.append(
                                    WalkLegOut(
                                        duration_min=walk2_min,
                                        distance_m=walk2_m,
                                        from_name=a_stop.name,
                                        to_name=dest_label,
                                    )
                                )

                            via_slug = "".join(
                                ch if ch.isalnum() else "-" for ch in t1_stop.name.lower()
                            ).strip("-")[:18]
                            option = JourneyOptionOut(
                                option_id=f"1t-{r1.operator_code.lower()}-{r1.route_number}-{via_slug}-{r2.operator_code.lower()}-{r2.route_number}",
                                badge="alternative",
                                total_duration_min=total_dur,
                                total_walk_m=total_walk,
                                transfers=1,
                                next_bus_eta_min=leg1.eta_minutes,
                                total_estimated_fare_inr=total_fare,
                                fare_note=f"Via {t1_stop.name} (Change {r1.operator_code} → {r2.operator_code})",
                                tracking_summary=self._tracking_summary([leg1, leg2]),
                                traffic_level="heavy" if "heavy" in (leg1.traffic_level, leg2.traffic_level) else ("moderate" if "moderate" in (leg1.traffic_level, leg2.traffic_level) else "clear"),
                                traffic_delay_min=leg1.traffic_delay_min + leg2.traffic_delay_min,
                                traffic_label=leg1.traffic_label if leg1.traffic_delay_min >= leg2.traffic_delay_min else leg2.traffic_label,
                                route_title=f"Via {t1_stop.name}: {r1.route_number} → {r2.route_number}",
                                summary_line=(
                                    f"Via {t1_stop.name} • {r1.operator_code} {r1.route_number} → "
                                    f"{r2.operator_code} {r2.route_number} • {total_dur} min"
                                    + ("" if total_fare <= 0 else f" • ₹{total_fare}")
                                ),
                                legs=legs,
                            )
                            rank_score = total_dur + (total_walk / 150.0)
                            raw_master.append((rank_score, option))

        if request.max_transfers >= 2:
            self._append_two_transfer_bridge_options(
                origin_dist_map=origin_dist_map,
                dest_dist_map=dest_dist_map,
                origin_route_ids=origin_route_ids,
                dest_route_ids=dest_route_ids,
                dest_label=dest_label,
                now=now,
                raw_master=raw_master,
                seen_master=seen_master,
                allowed_ops=allowed_ops,
                travel_mode=travel_mode,
            )

        # If direct/1-transfer options are sparse, also include routes departing from nearby Master Hubs
        if len(raw_master) < 4 and hubs:
            for hub_stop, hub_dist_m, _ in hubs:
                hub_nearby = self.repo.find_nearby_stops(
                    hub_stop.lat, hub_stop.lng, radius_m=500, limit=15
                )
                hub_dist_map = {s.id: d + hub_dist_m for s, d in hub_nearby}
                hub_routes: dict[str, RouteRecord] = {}
                for s, _ in hub_nearby:
                    for r in self.repo.list_routes_for_stop(s.id):
                        if self._route_allowed(r, allowed_ops, travel_mode):
                            hub_routes[r.id] = r
                hub_direct = self._find_direct_candidates(
                    hub_dist_map,
                    dest_dist_map,
                    hub_routes,
                    dest_route_ids,
                    dest_label,
                    now,
                )
                for score, opt in hub_direct[:3]:
                    bus_legs = [l for l in opt.legs if isinstance(l, BusLegOut)]
                    if not bus_legs:
                        continue
                    sig = ("hub", hub_stop.id, bus_legs[0].operator_code, bus_legs[0].route_number)
                    if sig in seen_master:
                        continue
                    seen_master.add(sig)
                    raw_master.append(
                        (
                            score + 12.0,
                            opt.model_copy(
                                update={
                                    "option_id": f"hub-{hub_stop.external_id}-{bus_legs[0].route_number}",
                                    "badge": "alternative",
                                    "fare_note": f"Via Junction (Hub) {hub_stop.name}" + ("" if opt.total_estimated_fare_inr <= 0 else f" • ₹{opt.total_estimated_fare_inr}"),
                                    "summary_line": f"Head to {hub_stop.name} → {bus_legs[0].operator_code} {bus_legs[0].route_number}",
                                }
                            ),
                        )
                    )

        raw_master.sort(key=lambda item: item[0])
        master_options: list[JourneyOptionOut] = []
        for idx, (_, opt) in enumerate(raw_master[:30]):
            badge = "recommended" if idx == 0 and not one_way_options else ("fastest" if idx == 0 else "alternative")
            master_options.append(opt.model_copy(update={"badge": badge}))

        coverage_note: Optional[str] = None
        if not one_way_options and not master_options:
            one_way_options, master_options, coverage_note = self._build_pan_india_fallback(
                request, origin_stops, dest_stops, nearest_hub, now
            )
            if not past_options:
                past_options = self._build_fallback_past_options(
                    one_way_options + master_options, dest_label, now
                )

        combined = (one_way_options + master_options)[: request.limit]
        upcoming_options = self._expand_upcoming_queue(one_way_options, now)
        return JourneyPlanResponse(
            origin=Coordinate(lat=request.origin.lat, lng=request.origin.lng),
            destination=request.destination,
            options=combined,
            one_way_options=one_way_options,
            upcoming_options=upcoming_options,
            master_options=master_options,
            past_options=past_options,
            nearest_master_hub=nearest_hub,
            coverage_note=coverage_note,
        )

    def _append_two_transfer_bridge_options(
        self,
        *,
        origin_dist_map: dict[str, float],
        dest_dist_map: dict[str, float],
        origin_route_ids: dict[str, RouteRecord],
        dest_route_ids: dict[str, RouteRecord],
        dest_label: str,
        now: datetime,
        raw_master: list[tuple[float, JourneyOptionOut]],
        seen_master: set[tuple],
        allowed_ops: Optional[set[str]],
        travel_mode: str,
    ) -> None:
        """Discover 2-transfer hub bridges (e.g. Diva -> Thane -> Vashi -> Mankhurd)."""
        hub_keywords = (
            "thane",
            "kurla",
            "dadar",
            "vashi",
            "sanpada",
            "nerul",
            "panvel",
            "andheri",
            "csmt",
            "kalyan",
            "ghatkopar",
            "bandra",
            "borivali",
            "wadala",
            "sion",
            "chembur",
        )

        def _is_interchange_hub(st: StopRecord) -> bool:
            if is_rail_operator(st.operator_code) and any(
                k in st.name.lower() for k in hub_keywords
            ):
                return True
            return len(self.repo.list_routes_for_stop(st.id)) >= 5

        # Map hub stop cells near destinations: cell -> list of (t2_board_stop, r3, t2_idx, a_idx, a_stop)
        dest_bridge_by_stop: dict[str, tuple[StopRecord, RouteRecord, int, int, StopRecord]] = {}
        for r3 in list(dest_route_ids.values())[:45]:
            a_best: Optional[tuple[float, int, str]] = None
            for a_idx, a_sid in enumerate(r3.stop_ids):
                if a_sid in dest_dist_map:
                    d_m = dest_dist_map[a_sid]
                    if a_best is None or d_m < a_best[0]:
                        a_best = (d_m, a_idx, a_sid)
            if a_best is None:
                continue
            _, a_idx, a_sid = a_best
            a_stop = self.repo.get_stop(a_sid)
            if a_stop is None:
                continue
            for t2_idx in range(a_idx):
                t2_stop = self.repo.get_stop(r3.stop_ids[t2_idx])
                if t2_stop and _is_interchange_hub(t2_stop):
                    dest_bridge_by_stop.setdefault(t2_stop.id, (t2_stop, r3, t2_idx, a_idx, a_stop))

        if not dest_bridge_by_stop:
            return

        added = 0
        for r1 in list(origin_route_ids.values())[:25]:
            b_best: Optional[tuple[float, int, str]] = None
            for b_idx, b_sid in enumerate(r1.stop_ids):
                if b_sid in origin_dist_map:
                    d_m = origin_dist_map[b_sid]
                    if b_best is None or d_m < b_best[0]:
                        b_best = (d_m, b_idx, b_sid)
            if b_best is None:
                continue
            _, b_idx, b_sid = b_best
            b_stop = self.repo.get_stop(b_sid)
            if b_stop is None:
                continue

            for t1_idx in range(b_idx + 1, len(r1.stop_ids)):
                t1_stop = self.repo.get_stop(r1.stop_ids[t1_idx])
                if t1_stop is None or not _is_interchange_hub(t1_stop):
                    continue
                if t1_stop.name.lower() == b_stop.name.lower():
                    continue
                near_t1 = self.repo.find_nearby_stops(
                    t1_stop.lat, t1_stop.lng, radius_m=TRANSFER_WALK_MAX_M, limit=12
                )
                for mid_b_stop, walk_x1_m in near_t1:
                    for r_mid in self.repo.list_routes_for_stop(mid_b_stop.id):
                        if r_mid.id == r1.id or not self._route_allowed(r_mid, allowed_ops, travel_mode):
                            continue
                        mid_b_idx = r_mid.stop_ids.index(mid_b_stop.id)
                        for m_idx in range(mid_b_idx + 1, len(r_mid.stop_ids)):
                            m_stop = self.repo.get_stop(r_mid.stop_ids[m_idx])
                            if m_stop is None or not _is_interchange_hub(m_stop):
                                continue
                            near_t2 = self.repo.find_nearby_stops(
                                m_stop.lat, m_stop.lng, radius_m=TRANSFER_WALK_MAX_M, limit=10
                            )
                            for t2_cand, walk_x2_m in near_t2:
                                entry = dest_bridge_by_stop.get(t2_cand.id)
                                if not entry:
                                    continue
                                t2_b_stop, r3, t2_idx, a_idx, a_stop = entry
                                if r3.id == r_mid.id or r3.id == r1.id:
                                    continue
                                if (
                                    r1.route_number == r_mid.route_number
                                    or r_mid.route_number == r3.route_number
                                ):
                                    continue
                                via1_key = t1_stop.name.split("(")[0].strip().lower()
                                via2_key = m_stop.name.split("(")[0].strip().lower()
                                if via1_key == via2_key:
                                    continue
                                sig = ("2t", via1_key, via2_key, r1.operator_code, r_mid.operator_code, r3.operator_code)
                                if sig in seen_master:
                                    continue
                                seen_master.add(sig)

                                walk1_m = round(origin_dist_map[b_stop.id])
                                walk2_m = round(dest_dist_map[a_stop.id])
                                leg1 = self._build_bus_leg(r1, b_stop, t1_stop, b_idx, t1_idx, now)
                                leg2 = self._build_bus_leg(r_mid, mid_b_stop, m_stop, mid_b_idx, m_idx, now)
                                leg3 = self._build_bus_leg(r3, t2_b_stop, a_stop, t2_idx, a_idx, now)

                                w1 = estimate_walk_minutes(walk1_m)
                                wx1 = estimate_walk_minutes(walk_x1_m)
                                wx2 = estimate_walk_minutes(walk_x2_m)
                                w2 = estimate_walk_minutes(walk2_m)
                                total_dur = (
                                    w1
                                    + leg1.eta_minutes
                                    + leg1.ride_duration_min
                                    + wx1
                                    + TRANSFER_BUFFER_MIN
                                    + leg2.ride_duration_min
                                    + wx2
                                    + TRANSFER_BUFFER_MIN
                                    + leg3.ride_duration_min
                                    + w2
                                )
                                total_walk = walk1_m + round(walk_x1_m) + round(walk_x2_m) + walk2_m
                                total_fare = leg1.estimated_fare_inr + leg2.estimated_fare_inr + leg3.estimated_fare_inr
                                legs = []
                                if walk1_m > 15:
                                    legs.append(
                                        WalkLegOut(
                                            duration_min=w1,
                                            distance_m=walk1_m,
                                            from_name="Your location",
                                            to_name=b_stop.name,
                                            to_stop_id=b_stop.id,
                                        )
                                    )
                                legs.append(leg1)
                                legs.append(
                                    WalkLegOut(
                                        duration_min=max(1, wx1),
                                        distance_m=round(walk_x1_m),
                                        from_name=t1_stop.name,
                                        to_name=mid_b_stop.name,
                                        to_stop_id=mid_b_stop.id,
                                    )
                                )
                                legs.append(leg2)
                                legs.append(
                                    WalkLegOut(
                                        duration_min=max(1, wx2),
                                        distance_m=round(walk_x2_m),
                                        from_name=m_stop.name,
                                        to_name=t2_b_stop.name,
                                        to_stop_id=t2_b_stop.id,
                                    )
                                )
                                legs.append(leg3)
                                if walk2_m > 15:
                                    legs.append(
                                        WalkLegOut(
                                            duration_min=w2,
                                            distance_m=walk2_m,
                                            from_name=a_stop.name,
                                            to_name=dest_label,
                                        )
                                    )

                                via_label = f"Via {t1_stop.name} & {m_stop.name}"
                                opt = JourneyOptionOut(
                                    option_id=f"2t-{via1_key[:8]}-{via2_key[:8]}-{r1.route_number}-{r3.route_number}",
                                    badge="alternative",
                                    total_duration_min=total_dur,
                                    total_walk_m=total_walk,
                                    transfers=2,
                                    next_bus_eta_min=leg1.eta_minutes,
                                    total_estimated_fare_inr=total_fare,
                                    fare_note=f"{via_label} (2 changes)",
                                    tracking_summary=self._tracking_summary([leg1, leg2, leg3]),
                                    traffic_level="clear",
                                    traffic_delay_min=leg1.traffic_delay_min + leg2.traffic_delay_min + leg3.traffic_delay_min,
                                    traffic_label=leg1.traffic_label,
                                    route_title=f"{via_label}: {r1.route_number} → {r_mid.route_number} → {r3.route_number}",
                                    summary_line=(
                                        f"{via_label} • {r1.operator_code} {r1.route_number} → "
                                        f"{r_mid.operator_code} {r_mid.route_number} → "
                                        f"{r3.operator_code} {r3.route_number} • {total_dur} min"
                                        + ("" if total_fare <= 0 else f" • ₹{total_fare}")
                                    ),
                                    legs=legs,
                                )
                                raw_master.append((total_dur + (total_walk / 150.0) + 6.0, opt))
                                added += 1
                                if added >= 12:
                                    return

    def detect_caught_vehicle_and_transfers(
        self,
        *,
        query: str,
        lat: Optional[float] = None,
        lng: Optional[float] = None,
        dest_lat: Optional[float] = None,
        dest_lng: Optional[float] = None,
        dest_name: Optional[str] = None,
        now_utc: Optional[datetime] = None,
    ) -> CatchDetectResponse:
        """Auto-detect which running trip/stop a commuter caught by bus/train number + GPS/time, plus mid-route transfers."""
        now = now_utc or datetime.now(timezone.utc)
        q_clean = " ".join(query.strip().lower().split())
        if not q_clean:
            return CatchDetectResponse(query=query, matches=[])

        scored_routes: list[tuple[int, RouteRecord]] = []
        for route in self.repo.list_all_routes():
            r_num = route.route_number.lower()
            r_name = route.route_name.lower()
            if r_num == q_clean:
                score = 100
            elif r_num.startswith(q_clean):
                score = 80
            elif q_clean in r_num:
                score = 65
            elif q_clean in r_name:
                score = 45
            else:
                continue
            scored_routes.append((score, route))

        scored_routes.sort(key=lambda item: item[0], reverse=True)
        has_dest = dest_lat is not None and dest_lng is not None
        dest_label = (dest_name or "Destination").strip()

        dest_stop_ids: dict[str, tuple[StopRecord, float]] = {}
        dest_routes_map: dict[str, RouteRecord] = {}
        if has_dest:
            for d_stop, d_dist in self.repo.find_nearby_stops(dest_lat, dest_lng, radius_m=1500, limit=160):
                dest_stop_ids[d_stop.id] = (d_stop, d_dist)
                for dr in self.repo.list_routes_for_stop(d_stop.id):
                    dest_routes_map[dr.id] = dr

        matches: list[CatchVehicleMatchOut] = []
        for _, route in scored_routes[:8]:
            if len(route.stop_ids) < 2:
                continue
            live_positions = self.arrival_engine.compute_live_route_positions(route, now_utc=now)
            stops = [self.repo.get_stop(sid) for sid in route.stop_ids]
            stops = [s for s in stops if s is not None]
            if len(stops) < 2:
                continue

            # Determine which stop was caught (closest GPS stop if inside 3.5 km, else active vehicle's stop)
            caught_idx = 0
            caught_dist_m: Optional[int] = None
            if lat is not None and lng is not None:
                best_d = float("inf")
                for idx, st in enumerate(stops):
                    d = haversine_distance_m(lat, lng, st.lat, st.lng)
                    if d < best_d:
                        best_d = d
                        caught_idx = idx
                caught_dist_m = round(best_d)

            # Pick closest active trip to user GPS (or caught stop)
            chosen_veh = live_positions[0] if live_positions else None
            if live_positions:
                ref_lat = lat if lat is not None else stops[caught_idx].lat
                ref_lng = lng if lng is not None else stops[caught_idx].lng
                chosen_veh = min(
                    live_positions,
                    key=lambda v: haversine_distance_m(ref_lat, ref_lng, v.lat, v.lng),
                )

            if chosen_veh is not None:
                curr_id = chosen_veh.current_stop_id or route.stop_ids[0]
                curr_idx = route.stop_ids.index(curr_id) if curr_id in route.stop_ids else 0
                next_idx = (
                    route.stop_ids.index(chosen_veh.next_stop_id)
                    if chosen_veh.next_stop_id in route.stop_ids
                    else min(curr_idx + 1, len(stops) - 1)
                )
                if lat is None or lng is None or (caught_dist_m is not None and caught_dist_m > 3500):
                    caught_idx = curr_idx
                    caught_dist_m = None
                curr_stop = stops[min(curr_idx, len(stops) - 1)]
                next_stop = stops[min(next_idx, len(stops) - 1)]
                eta_next = chosen_veh.eta_minutes
                speed_kmh = chosen_veh.speed_kmh
                prog_pct = chosen_veh.progress_percent
                track_mode = chosen_veh.tracking_mode
                v_lat, v_lng = chosen_veh.lat, chosen_veh.lng
                reached_ist = chosen_veh.reached_at_ist
            else:
                curr_idx = caught_idx
                next_idx = min(caught_idx + 1, len(stops) - 1)
                curr_stop = stops[curr_idx]
                next_stop = stops[next_idx]
                eta_next = route.segment_minutes[curr_idx] if curr_idx < len(route.segment_minutes) else 4
                speed_kmh = 22.0 if not is_rail_operator(route.operator_code) else 38.0
                prog_pct = round((curr_idx / max(1, len(stops) - 1)) * 100)
                track_mode = "scheduled"
                v_lat, v_lng = curr_stop.lat, curr_stop.lng
                reached_ist = now.astimezone(IST).strftime("%H:%M")

            caught_stop = stops[min(caught_idx, len(stops) - 1)]

            # Check if caught route directly reaches destination OR find mid-route interchange stops ahead
            direct_opt: Optional[JourneyOptionOut] = None
            mid_transfers: list[JourneyOptionOut] = []
            serves_dest = False
            if has_dest and caught_idx < len(stops) - 1:
                best_direct_a: Optional[tuple[float, int, StopRecord]] = None
                for a_idx in range(caught_idx + 1, len(stops)):
                    st_a = stops[a_idx]
                    d_dest = haversine_distance_m(st_a.lat, st_a.lng, dest_lat, dest_lng)
                    if d_dest <= 1300.0 and (best_direct_a is None or d_dest < best_direct_a[0]):
                        best_direct_a = (d_dest, a_idx, st_a)
                if best_direct_a is not None:
                    serves_dest = True
                    d_walk_m, a_idx, a_stop = best_direct_a
                    leg1 = self._build_bus_leg(route, caught_stop, a_stop, caught_idx, a_idx, now)
                    w2_min = estimate_walk_minutes(d_walk_m)
                    total_dur = leg1.ride_duration_min + leg1.traffic_delay_min + w2_min
                    legs_d = [leg1]
                    if d_walk_m > 15:
                        legs_d.append(
                            WalkLegOut(
                                duration_min=w2_min,
                                distance_m=round(d_walk_m),
                                from_name=a_stop.name,
                                to_name=dest_label,
                            )
                        )
                    direct_opt = JourneyOptionOut(
                        option_id=f"caught-{route.operator_code.lower()}-{route.route_number}",
                        badge="recommended",
                        total_duration_min=total_dur,
                        total_walk_m=round(d_walk_m),
                        transfers=0,
                        next_bus_eta_min=0,
                        total_estimated_fare_inr=leg1.estimated_fare_inr,
                        fare_note=f"Inside {route.operator_code} {route.route_number}",
                        tracking_summary=self._tracking_summary([leg1]),
                        traffic_level=leg1.traffic_level,
                        traffic_delay_min=leg1.traffic_delay_min,
                        traffic_label=leg1.traffic_label,
                        route_title=f"Direct to {a_stop.name} ({route.operator_code} {route.route_number})",
                        runs_daily=route.runs_daily,
                        operating_days=list(route.operating_days),
                        departure_time_ist=reached_ist,
                        arrival_time_ist=(now + timedelta(minutes=total_dur)).astimezone(IST).strftime("%H:%M"),
                        summary_line=f"Stay inside {route.operator_code} {route.route_number} → Get off at {a_stop.name} ({total_dur} min)",
                        legs=legs_d,
                    )
                else:
                    # Caught route does NOT reach destination -> find mid-route stops ahead to switch buses/trains!
                    seen_mid: set[tuple[str, str, str]] = set()
                    best_hub: Optional[tuple[int, int, StopRecord]] = None
                    for mid_idx in range(caught_idx + 1, len(stops)):
                        mid_stop = stops[mid_idx]
                        r_count = len(self.repo.list_routes_for_stop(mid_stop.id))
                        if best_hub is None or r_count > best_hub[0]:
                            best_hub = (r_count, mid_idx, mid_stop)
                        for t2_stop, walk_x_m in self.repo.find_nearby_stops(
                            mid_stop.lat, mid_stop.lng, radius_m=700, limit=12
                        ):
                            for r2 in self.repo.list_routes_for_stop(t2_stop.id):
                                if r2.id == route.id or r2.id not in dest_routes_map:
                                    continue
                                t2_idx = r2.stop_ids.index(t2_stop.id)
                                a_best_m: Optional[tuple[float, int, StopRecord]] = None
                                for a2_idx in range(t2_idx + 1, len(r2.stop_ids)):
                                    s2 = self.repo.get_stop(r2.stop_ids[a2_idx])
                                    if s2 and s2.id in dest_stop_ids:
                                        dm = dest_stop_ids[s2.id][1]
                                        if a_best_m is None or dm < a_best_m[0]:
                                            a_best_m = (dm, a2_idx, s2)
                                if a_best_m is None:
                                    continue
                                sig_m = (mid_stop.name.lower(), r2.operator_code, r2.route_number)
                                if sig_m in seen_mid:
                                    continue
                                seen_mid.add(sig_m)
                                _, a2_idx, a2_stop = a_best_m
                                leg1 = self._build_bus_leg(route, caught_stop, mid_stop, caught_idx, mid_idx, now)
                                leg2 = self._build_bus_leg(r2, t2_stop, a2_stop, t2_idx, a2_idx, now)
                                wx_min = estimate_walk_minutes(walk_x_m)
                                w2_m = round(dest_stop_ids[a2_stop.id][1])
                                w2_min = estimate_walk_minutes(w2_m)
                                total_d = leg1.ride_duration_min + wx_min + min(leg2.eta_minutes, 12) + leg2.ride_duration_min + w2_min
                                legs_m = [
                                    leg1,
                                    WalkLegOut(
                                        duration_min=max(1, wx_min),
                                        distance_m=round(walk_x_m),
                                        from_name=mid_stop.name,
                                        to_name=t2_stop.name,
                                        to_stop_id=t2_stop.id,
                                    ),
                                    leg2,
                                ]
                                if w2_m > 15:
                                    legs_m.append(
                                        WalkLegOut(
                                            duration_min=w2_min,
                                            distance_m=w2_m,
                                            from_name=a2_stop.name,
                                            to_name=dest_label,
                                        )
                                    )
                                mid_transfers.append(
                                    JourneyOptionOut(
                                        option_id=f"mid-{route.route_number}-{r2.route_number}-{mid_idx}",
                                        badge="alternative",
                                        total_duration_min=total_d,
                                        total_walk_m=round(walk_x_m) + w2_m,
                                        transfers=1,
                                        next_bus_eta_min=0,
                                        total_estimated_fare_inr=leg1.estimated_fare_inr + leg2.estimated_fare_inr,
                                        fare_note=f"Get off mid-route at {mid_stop.name} → Catch {r2.operator_code} {r2.route_number}",
                                        tracking_summary=self._tracking_summary([leg1, leg2]),
                                        traffic_level=leg2.traffic_level,
                                        traffic_delay_min=leg1.traffic_delay_min + leg2.traffic_delay_min,
                                        traffic_label=leg2.traffic_label,
                                        route_title=f"Via {mid_stop.name}: Switch to {r2.operator_code} {r2.route_number}",
                                        summary_line=f"Get off at {mid_stop.name} → Catch {r2.operator_code} {r2.route_number} to {a2_stop.name} (~{total_d} min)",
                                        legs=legs_m,
                                    )
                                )
                                if len(mid_transfers) >= 8:
                                    break
                        if len(mid_transfers) >= 8:
                            break
                    if not mid_transfers and best_hub is not None:
                        _, hub_idx, hub_stop = best_hub
                        onward_plan = self.plan_journeys(
                            JourneyPlanRequest(
                                origin=Coordinate(lat=hub_stop.lat, lng=hub_stop.lng),
                                destination={
                                    "lat": dest_lat,
                                    "lng": dest_lng,
                                    "name": dest_label,
                                },
                                max_walk_m=1200,
                                max_transfers=1,
                                limit=4,
                            ),
                            now_utc=now,
                        )
                        leg1 = self._build_bus_leg(route, caught_stop, hub_stop, caught_idx, hub_idx, now)
                        for on_opt in (onward_plan.one_way_options or onward_plan.options)[:3]:
                            on_legs = [
                                l for l in on_opt.legs if not (isinstance(l, WalkLegOut) and l.from_name == "Your location")
                            ]
                            first_walk = next(
                                (l for l in on_opt.legs if isinstance(l, WalkLegOut) and l.from_name == "Your location"),
                                None,
                            )
                            combined_legs = [leg1]
                            if first_walk is not None:
                                combined_legs.append(
                                    first_walk.model_copy(update={"from_name": hub_stop.name})
                                )
                            combined_legs.extend(on_legs)
                            tot_d = leg1.ride_duration_min + on_opt.total_duration_min
                            tot_f = leg1.estimated_fare_inr + on_opt.total_estimated_fare_inr
                            on_first = next((l for l in on_legs if isinstance(l, BusLegOut)), None)
                            on_label = (
                                f"{on_first.operator_code} {on_first.route_number}"
                                if on_first is not None
                                else (on_opt.route_title or "Next Ride")
                            )
                            mid_transfers.append(
                                JourneyOptionOut(
                                    option_id=f"midhub-{route.route_number}-{on_opt.option_id}",
                                    badge="alternative",
                                    total_duration_min=tot_d,
                                    total_walk_m=on_opt.total_walk_m,
                                    transfers=1 + on_opt.transfers,
                                    next_bus_eta_min=0,
                                    total_estimated_fare_inr=tot_f,
                                    fare_note=f"Get off at {hub_stop.name} → Catch {on_label}",
                                    tracking_summary=self._tracking_summary([l for l in combined_legs if isinstance(l, BusLegOut)]),
                                    traffic_level=on_opt.traffic_level,
                                    traffic_delay_min=leg1.traffic_delay_min + on_opt.traffic_delay_min,
                                    traffic_label=on_opt.traffic_label,
                                    route_title=f"Via {hub_stop.name}: Catch {on_label}",
                                    summary_line=f"Get off at {hub_stop.name} → {on_opt.summary_line}",
                                    legs=combined_legs,
                                )
                            )
                    mid_transfers.sort(key=lambda o: o.total_duration_min)

            matches.append(
                CatchVehicleMatchOut(
                    route_id=route.id,
                    operator_code=route.operator_code,
                    route_number=route.route_number,
                    route_name=route.route_name,
                    direction_name=route.direction_name,
                    caught_stop_id=caught_stop.id,
                    caught_stop_name=caught_stop.name,
                    caught_stop_index=caught_idx,
                    caught_distance_m=caught_dist_m,
                    current_stop_id=curr_stop.id,
                    current_stop_name=curr_stop.name,
                    current_stop_index=curr_idx,
                    next_stop_id=next_stop.id,
                    next_stop_name=next_stop.name,
                    eta_to_next_min=eta_next,
                    speed_kmh=round(speed_kmh, 1),
                    progress_percent=prog_pct,
                    tracking_mode=track_mode,
                    current_lat=v_lat,
                    current_lng=v_lng,
                    trip_departure_ist=reached_ist,
                    reached_at_ist=reached_ist,
                    serves_destination=serves_dest,
                    direct_option=direct_opt,
                    mid_route_transfers=mid_transfers,
                )
            )

        # Prioritize matches closer to user's GPS if GPS was provided
        if lat is not None and lng is not None:
            matches.sort(
                key=lambda m: (
                    not m.serves_destination,
                    m.caught_distance_m if m.caught_distance_m is not None else 999999,
                )
            )
        return CatchDetectResponse(query=query, matches=matches)

