import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.core.geo import haversine_distance_m
from app.repositories.transit_repository import (
    RouteRecord,
    TransitRepository,
    deterministic_uuid,
)
from app.schemas.transit import (
    LiveVehicleOut,
    StopArrivalOut,
    StopArrivalsResponse,
    TrackingSource,
    TrafficLevel,
)

IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class ComputedEta:
    eta_minutes: int
    expected_arrival_at: datetime
    tracking_source: TrackingSource
    confidence: str
    vehicle_number: Optional[str]
    is_stale: bool
    traffic_level: TrafficLevel = "clear"
    traffic_delay_min: int = 0
    traffic_label: str = "Smooth Flow"
    live_speed_kmh: Optional[float] = None


RAIL_OPERATORS = frozenset({"WR", "CR", "HR", "TH", "METRO", "MONO", "IR", "RAIL"})


def classify_traffic(
    speed_kmh: Optional[float],
    now_utc: datetime,
    base_minutes: int = 10,
    operator_code: str = "",
) -> tuple[TrafficLevel, int, str]:
    """Classify real-time speed/traffic; rail runs on dedicated tracks free of road traffic."""
    is_rail = operator_code.upper() in RAIL_OPERATORS
    if is_rail and speed_kmh is None:
        return "clear", 0, "Rail Track Clear • On Schedule"

    if speed_kmh is not None:
        if speed_kmh < 11.0:
            delay = max(3, round(base_minutes * 0.6))
            return "heavy", delay, f"{'Rail Delay' if is_rail else 'Heavy Traffic'} ({round(speed_kmh)} km/h)"
        if speed_kmh < 19.0:
            delay = max(1, round(base_minutes * 0.25))
            return "moderate", delay, f"{'Moderate Speed' if is_rail else 'Moderate Traffic'} ({round(speed_kmh)} km/h)"
        return "clear", 0, f"{'Fast Rail' if is_rail else 'Smooth Flow'} ({round(speed_kmh)} km/h)"

    now_ist = now_utc.astimezone(IST)
    hhmm = now_ist.hour * 60 + now_ist.minute
    if (18 * 60 <= hhmm <= 20 * 60 + 15) or (9 * 60 <= hhmm <= 10 * 60 + 30):
        delay = max(2, round(base_minutes * 0.35))
        return "heavy", delay, "Peak Heavy Traffic"
    if (8 * 60 + 15 <= hhmm < 9 * 60) or (17 * 60 <= hhmm < 18 * 60) or (20 * 60 + 15 < hhmm <= 21 * 60):
        delay = max(1, round(base_minutes * 0.18))
        return "moderate", delay, "Moderate Peak Traffic"
    return "clear", 0, "Smooth Flow"


class ArrivalEngine:
    """Predicts bus arrivals using live GPS + traffic speed, falling back to schedules."""

    def __init__(self, repo: TransitRepository):
        self.repo = repo

    def estimate_next_arrival(
        self, route: RouteRecord, stop_id: str, now_utc: Optional[datetime] = None
    ) -> ComputedEta:
        now = now_utc or datetime.now(timezone.utc)
        if stop_id not in route.stop_ids:
            raise ValueError(f"Stop {stop_id} is not served by route {route.route_number}")

        target_idx = route.stop_ids.index(stop_id)

        # 1. Check fresh live GPS vehicles assigned to this route at or upstream of target_idx
        best_live: Optional[ComputedEta] = None
        for vehicle in self.repo.list_live_vehicles_for_route(route.id):
            if vehicle.next_stop_id not in route.stop_ids:
                continue
            veh_next_idx = route.stop_ids.index(vehicle.next_stop_id)
            if veh_next_idx > target_idx:
                continue

            age_seconds = (now - vehicle.recorded_at).total_seconds()
            is_stale = age_seconds > settings.live_gps_stale_seconds
            if is_stale or age_seconds < -60:
                continue

            elapsed_since_ping = max(0, int(age_seconds // 60))
            remaining_to_next = max(1, vehicle.eta_minutes - elapsed_since_ping)
            upstream_minutes = sum(route.segment_minutes[veh_next_idx:target_idx])
            base_eta = max(1, remaining_to_next + upstream_minutes)
            t_level, delay_min, t_label = classify_traffic(
                vehicle.speed_kmh, now, base_minutes=base_eta, operator_code=route.operator_code
            )
            total_eta = max(1, base_eta + delay_min)
            candidate = ComputedEta(
                eta_minutes=total_eta,
                expected_arrival_at=now + timedelta(minutes=total_eta),
                tracking_source="live_gps",
                confidence="high",
                vehicle_number=vehicle.vehicle_number,
                is_stale=False,
                traffic_level=t_level,
                traffic_delay_min=delay_min,
                traffic_label=t_label,
                live_speed_kmh=round(vehicle.speed_kmh, 1),
            )
            if best_live is None or candidate.eta_minutes < best_live.eta_minutes:
                best_live = candidate

        if best_live is not None:
            return best_live

        # 2. Scheduled fallback adjusted for Mumbai peak-hour traffic
        scheduled_eta = self._compute_scheduled_eta_minutes(route, target_idx, now)
        t_level, delay_min, t_label = classify_traffic(
            None, now, base_minutes=scheduled_eta, operator_code=route.operator_code
        )
        adjusted_eta = max(1, scheduled_eta + delay_min)
        return ComputedEta(
            eta_minutes=adjusted_eta,
            expected_arrival_at=now + timedelta(minutes=adjusted_eta),
            tracking_source="scheduled",
            confidence="medium",
            vehicle_number=None,
            is_stale=False,
            traffic_level=t_level,
            traffic_delay_min=delay_min,
            traffic_label=t_label,
            live_speed_kmh=None,
        )

    @staticmethod
    def _compute_scheduled_eta_minutes(
        route: RouteRecord, stop_index: int, now_utc: datetime
    ) -> int:
        slots = ArrivalEngine._compute_scheduled_eta_slots(
            route, stop_index, now_utc, max_slots=1, window_min=1440
        )
        return slots[0] if slots else 15

    @staticmethod
    def _compute_scheduled_eta_slots(
        route: RouteRecord,
        stop_index: int,
        now_utc: datetime,
        max_slots: int = 5,
        window_min: int = 180,
    ) -> list[int]:
        now_ist = now_utc.astimezone(IST)
        offset_from_origin = sum(route.segment_minutes[:stop_index])
        minutes_now = now_ist.hour * 60 + now_ist.minute
        candidates: list[int] = []

        if route.departure_minutes_ist:
            # Check yesterday's trips still reaching downstream stops after midnight, today's trips, and tomorrow's trips
            all_arr_mins: list[int] = []
            for day_shift in (-1440, 0, 1440):
                for dep_min in route.departure_minutes_ist:
                    arr_min = dep_min + offset_from_origin + day_shift
                    if arr_min > minutes_now:
                        all_arr_mins.append(arr_min - minutes_now)
            all_arr_mins.sort()
            for delta in all_arr_mins:
                if delta <= window_min or not candidates:
                    candidates.append(max(1, delta))
                if len(candidates) >= max_slots:
                    break
            return candidates

        headway = max(5, route.headway_minutes)
        first_dep = route.first_bus_hour_ist * 60
        last_dep = route.last_bus_hour_ist * 60
        all_arr_mins = []
        for day_shift in (-1440, 0, 1440):
            t = first_dep
            while t <= last_dep:
                arr = t + offset_from_origin + day_shift
                if arr > minutes_now:
                    all_arr_mins.append(arr - minutes_now)
                t += headway
        all_arr_mins.sort()
        for delta in all_arr_mins:
            if delta <= window_min or not candidates:
                if delta not in candidates:
                    candidates.append(max(1, delta))
            if len(candidates) >= max_slots:
                break
        return candidates or [max(1, (24 * 60 - minutes_now) + first_dep + offset_from_origin)]

    @staticmethod
    def _compute_past_minutes_ago_slots(
        route: RouteRecord,
        stop_index: int,
        now_utc: datetime,
        max_slots: int = 3,
    ) -> list[int]:
        now_ist = now_utc.astimezone(IST)
        offset_from_origin = sum(route.segment_minutes[:stop_index])
        minutes_now = now_ist.hour * 60 + now_ist.minute
        lookback_limit = 720 if (route.departure_minutes_ist or route.headway_minutes >= 60) else 240

        if route.departure_minutes_ist:
            past_deps: list[int] = []
            for day_shift in (-1440, 0):
                for dep in route.departure_minutes_ist:
                    ago = minutes_now - (dep + offset_from_origin + day_shift)
                    if 1 <= ago <= lookback_limit:
                        past_deps.append(ago)
            return sorted(set(past_deps))[:max_slots]

        headway = max(5, route.headway_minutes)
        first_dep = route.first_bus_hour_ist * 60
        last_dep = route.last_bus_hour_ist * 60
        past_headway: list[int] = []
        for day_shift in (-1440, 0):
            t = first_dep
            while t <= last_dep:
                ago = minutes_now - (t + offset_from_origin + day_shift)
                if 1 <= ago <= lookback_limit:
                    past_headway.append(ago)
                t += headway
        return sorted(set(past_headway))[:max_slots]

    @classmethod
    def _compute_last_past_minutes_ago(
        cls, route: RouteRecord, stop_index: int, now_utc: datetime
    ) -> Optional[int]:
        slots = cls._compute_past_minutes_ago_slots(route, stop_index, now_utc, max_slots=1)
        return slots[0] if slots else None

    def _match_downstream_destination(
        self,
        route: RouteRecord,
        board_idx: int,
        dest_lat: Optional[float],
        dest_lng: Optional[float],
        dest_stop_id: Optional[str],
        dest_name: Optional[str],
    ) -> Optional[tuple[str, str, int, int, int]]:
        """Find best matching downstream alight stop for (dest_stop_id / dest_lat,dest_lng / dest_name)."""
        if dest_stop_id is None and dest_lat is None and not (dest_name and dest_name.strip()):
            return None

        clean_name = (dest_name or "").strip().lower()
        best: Optional[tuple[float, int, str, str]] = None
        for idx in range(board_idx + 1, len(route.stop_ids)):
            st = self.repo.get_stop(route.stop_ids[idx])
            if st is None:
                continue
            if dest_stop_id and st.id == dest_stop_id:
                best = (0.0, idx, st.id, st.name)
                break
            if dest_lat is not None and dest_lng is not None:
                d_m = haversine_distance_m(st.lat, st.lng, dest_lat, dest_lng)
                if d_m <= 1100.0 and (best is None or d_m < best[0]):
                    best = (d_m, idx, st.id, st.name)
            elif clean_name and clean_name in st.name.lower():
                best = (100.0, idx, st.id, st.name)
                break

        if best is None:
            return None
        d_m, d_idx, d_id, d_name = best
        base_ride_min = max(2, sum(route.segment_minutes[board_idx:d_idx]))
        stops_to_dest = d_idx - board_idx
        return d_id, d_name, round(d_m), base_ride_min, stops_to_dest

    def get_stop_arrivals(
        self,
        stop_id: str,
        window_min: int = 120,
        now_utc: Optional[datetime] = None,
        dest_lat: Optional[float] = None,
        dest_lng: Optional[float] = None,
        dest_stop_id: Optional[str] = None,
        dest_name: Optional[str] = None,
    ) -> StopArrivalsResponse:
        now = now_utc or datetime.now(timezone.utc)
        stop = self.repo.get_stop(stop_id)
        if stop is None:
            raise LookupError(f"Stop {stop_id} not found")

        routes = self.repo.list_routes_for_stop(stop_id)
        arrivals: list[StopArrivalOut] = []
        past_arrivals: list[StopArrivalOut] = []
        has_dest_filter = bool(
            dest_stop_id or (dest_lat is not None and dest_lng is not None) or (dest_name and dest_name.strip())
        )

        for route in routes:
            if route.stop_ids[-1] == stop_id:
                continue
            stop_idx = route.stop_ids.index(stop_id)
            dest_match = (
                self._match_downstream_destination(
                    route, stop_idx, dest_lat, dest_lng, dest_stop_id, dest_name
                )
                if has_dest_filter
                else None
            )
            eff_window = max(
                window_min,
                1440
                if (
                    route.operator_code.upper() in {"IR", "MSRTC", "STATE BUS"}
                    or route.headway_minutes >= 60
                )
                else max(window_min, 720),
            )

            def _dest_fields(dep_dt: datetime, speed_kmh: Optional[float] = None) -> dict:
                if dest_match is None:
                    return {}
                d_id, d_name, d_walk_m, base_ride, stops_to_d = dest_match
                _, r_delay, _ = classify_traffic(
                    speed_kmh, dep_dt, base_minutes=base_ride, operator_code=route.operator_code
                )
                ride_total = max(2, base_ride + r_delay)
                dest_arr_ist = (dep_dt + timedelta(minutes=ride_total)).astimezone(IST).strftime("%H:%M")
                return {
                    "serves_destination": True,
                    "destination_stop_id": d_id,
                    "destination_stop_name": d_name,
                    "destination_walk_m": d_walk_m,
                    "ride_duration_min": ride_total,
                    "stops_to_destination": stops_to_d,
                    "destination_arrival_ist": dest_arr_ist,
                }

            eta = self.estimate_next_arrival(route, stop_id, now)
            if eta.eta_minutes <= eff_window:
                arr_ist = eta.expected_arrival_at.astimezone(IST).strftime("%H:%M")
                arrivals.append(
                    StopArrivalOut(
                        route_id=route.id,
                        route_number=route.route_number,
                        operator_code=route.operator_code,
                        headsign=route.direction_name,
                        eta_minutes=eta.eta_minutes,
                        expected_arrival_at=eta.expected_arrival_at,
                        tracking_source=eta.tracking_source,
                        confidence=eta.confidence,
                        vehicle_number=eta.vehicle_number,
                        is_stale=eta.is_stale,
                        traffic_level=eta.traffic_level,
                        traffic_delay_min=eta.traffic_delay_min,
                        traffic_label=eta.traffic_label,
                        live_speed_kmh=eta.live_speed_kmh,
                        arrival_time_ist=arr_ist,
                        status="arriving" if eta.eta_minutes <= 3 else "upcoming",
                        **_dest_fields(eta.expected_arrival_at, eta.live_speed_kmh),
                    )
                )

            # Emit subsequent scheduled timetable slots (m-Indicator style chronological sequence)
            sched_slots = self._compute_scheduled_eta_slots(
                route, stop_idx, now, max_slots=4, window_min=eff_window
            )
            for slot_min in sched_slots:
                t_level, delay_min, t_label = classify_traffic(
                    None, now, base_minutes=slot_min, operator_code=route.operator_code
                )
                adj_min = max(1, slot_min + delay_min)
                if adj_min > eff_window or adj_min <= eta.eta_minutes + 2:
                    continue
                exp_dt = now + timedelta(minutes=adj_min)
                arrivals.append(
                    StopArrivalOut(
                        route_id=route.id,
                        route_number=route.route_number,
                        operator_code=route.operator_code,
                        headsign=route.direction_name,
                        eta_minutes=adj_min,
                        expected_arrival_at=exp_dt,
                        tracking_source="scheduled",
                        confidence="medium",
                        vehicle_number=None,
                        is_stale=False,
                        traffic_level=t_level,
                        traffic_delay_min=delay_min,
                        traffic_label=t_label,
                        live_speed_kmh=None,
                        arrival_time_ist=exp_dt.astimezone(IST).strftime("%H:%M"),
                        status="arriving" if adj_min <= 3 else "upcoming",
                        **_dest_fields(exp_dt),
                    )
                )

            past_slots = self._compute_past_minutes_ago_slots(route, stop_idx, now, max_slots=3)
            for past_ago in past_slots:
                past_dt = now - timedelta(minutes=past_ago)
                past_ist = past_dt.astimezone(IST).strftime("%H:%M")
                past_arrivals.append(
                    StopArrivalOut(
                        route_id=route.id,
                        route_number=route.route_number,
                        operator_code=route.operator_code,
                        headsign=route.direction_name,
                        eta_minutes=-past_ago,
                        expected_arrival_at=past_dt,
                        tracking_source="scheduled",
                        confidence="medium",
                        vehicle_number=None,
                        is_stale=False,
                        traffic_level="clear",
                        traffic_delay_min=0,
                        traffic_label="Departed on timetable",
                        live_speed_kmh=None,
                        arrival_time_ist=past_ist,
                        status="past",
                        **_dest_fields(past_dt),
                    )
                )

        if has_dest_filter:
            arrivals.sort(key=lambda a: (not a.serves_destination, a.eta_minutes))
            past_arrivals.sort(key=lambda a: (not a.serves_destination, -a.eta_minutes))
        else:
            arrivals.sort(key=lambda a: a.eta_minutes)
            past_arrivals.sort(key=lambda a: a.eta_minutes, reverse=True)
        return StopArrivalsResponse(
            stop_id=stop.id,
            stop_name=stop.name,
            operator_code=stop.operator_code,
            generated_at=now,
            arrivals=arrivals,
            past_arrivals=past_arrivals,
        )

    def compute_live_route_positions(
        self, route: RouteRecord, now_utc: Optional[datetime] = None
    ) -> list[LiveVehicleOut]:
        """Return real-time live vehicles on a route (crowd GPS telemetry + exact second-level active schedule sync)."""
        now = now_utc or datetime.now(timezone.utc)
        now_ist = now.astimezone(IST)
        stops = [self.repo.get_stop(sid) for sid in route.stop_ids]
        stops = [s for s in stops if s is not None]
        if len(stops) < 2:
            return []

        out: list[LiveVehicleOut] = []
        crowd_vehicles = self.repo.list_live_vehicles_for_route(route.id)
        for rec in crowd_vehicles:
            age_sec = (now - rec.recorded_at).total_seconds()
            if age_sec > settings.live_gps_stale_seconds or age_sec < -60:
                continue
            next_idx = (
                route.stop_ids.index(rec.next_stop_id)
                if rec.next_stop_id in route.stop_ids
                else 1
            )
            curr_idx = max(0, next_idx - 1)
            curr_stop = self.repo.get_stop(route.stop_ids[curr_idx]) or stops[0]
            next_stop = self.repo.get_stop(rec.next_stop_id) or stops[-1]
            # Project GPS coordinate onto active segment with cos(lat) scaling for exact progress & ETA
            cos_lat = math.cos(math.radians(rec.lat))
            vx = (next_stop.lng - curr_stop.lng) * cos_lat
            vy = next_stop.lat - curr_stop.lat
            denom = vx * vx + vy * vy
            frac = 0.0
            if denom > 1e-12:
                frac = min(
                    1.0,
                    max(
                        0.0,
                        (((rec.lng - curr_stop.lng) * cos_lat) * vx + (rec.lat - curr_stop.lat) * vy)
                        / denom,
                    ),
                )

            seg_min = route.segment_minutes[curr_idx] if curr_idx < len(route.segment_minutes) else 5
            seg_km = max(0.2, (haversine_distance_m(curr_stop.lat, curr_stop.lng, next_stop.lat, next_stop.lng) / 1000.0) * 1.15)
            sched_kmh = max(12.0, min(95.0, seg_km / (max(1, seg_min) / 60.0)))
            dist_to_next_km = max(0.05, (haversine_distance_m(rec.lat, rec.lng, next_stop.lat, next_stop.lng) / 1000.0) * 1.15)
            eff_speed = (
                max(8.0, rec.speed_kmh * 0.75 + sched_kmh * 0.25)
                if rec.speed_kmh >= 5.0
                else max(8.0, sched_kmh * 0.7)
            )
            dyn_eta = max(1, math.ceil((dist_to_next_km / eff_speed) * 60.0))

            t_level, _, t_label = classify_traffic(
                rec.speed_kmh, now, operator_code=route.operator_code
            )
            elapsed_seg_min = max(0, round(frac * seg_min))
            approx_reached_dt = (now - timedelta(minutes=elapsed_seg_min)).astimezone(IST)
            next_arr_dt = (now + timedelta(minutes=dyn_eta)).astimezone(IST)
            prog = round(((curr_idx + frac) / max(1, len(stops) - 1)) * 100)
            out.append(
                LiveVehicleOut(
                    vehicle_id=rec.vehicle_id,
                    operator_code=rec.operator_code,
                    vehicle_number=rec.vehicle_number,
                    route_id=rec.route_id,
                    next_stop_id=next_stop.id,
                    next_stop_name=next_stop.name,
                    eta_minutes=dyn_eta,
                    lat=rec.lat,
                    lng=rec.lng,
                    speed_kmh=round(rec.speed_kmh, 1),
                    traffic_level=t_level,
                    traffic_label=t_label,
                    recorded_at=rec.recorded_at,
                    current_stop_id=curr_stop.id,
                    current_stop_name=curr_stop.name,
                    reached_at_ist=approx_reached_dt.strftime("%H:%M"),
                    next_arrival_ist=next_arr_dt.strftime("%H:%M"),
                    progress_percent=min(99, max(1, prog)),
                    tracking_mode="live_gps",
                )
            )

        # Real-time active trip computation using exact second-of-day IST
        sec_now = now_ist.hour * 3600 + now_ist.minute * 60 + now_ist.second
        departures_min = (
            list(route.departure_minutes_ist)
            if route.departure_minutes_ist
            else list(
                range(
                    route.first_bus_hour_ist * 60,
                    route.last_bus_hour_ist * 60 + 1,
                    max(5, route.headway_minutes),
                )
            )
        )
        cum_secs = [0]
        for seg_m in route.segment_minutes:
            cum_secs.append(cum_secs[-1] + max(1, seg_m) * 60)
        total_route_sec = max(60, cum_secs[-1])

        active_runs: list[tuple[int, int]] = []  # (elapsed_sec, dep_abs_sec)
        for day_shift_sec in (-86400, 0):
            for dep_m in departures_min:
                dep_sec = dep_m * 60 + day_shift_sec
                elapsed = sec_now - dep_sec
                if 0 <= elapsed < total_route_sec:
                    active_runs.append((elapsed, dep_sec))

        active_runs.sort(key=lambda item: item[0])
        crowd_next_ids = {v.next_stop_id for v in out}
        max_sync_runs = max(0, 2 - len(out)) if len(active_runs) <= 1 else max(1, 3 - len(out))
        for run_idx, (elapsed_sec, dep_sec) in enumerate(active_runs[:max_sync_runs]):
            seg_idx = 0
            for idx in range(len(cum_secs) - 1):
                if cum_secs[idx] <= elapsed_sec < cum_secs[idx + 1]:
                    seg_idx = idx
                    break
            seg_start = cum_secs[seg_idx]
            seg_end = cum_secs[seg_idx + 1]
            seg_dur = max(60, seg_end - seg_start)
            frac = min(1.0, max(0.0, (elapsed_sec - seg_start) / seg_dur))
            c_stop = stops[seg_idx]
            n_stop = stops[min(seg_idx + 1, len(stops) - 1)]
            if out and n_stop.id in crowd_next_ids and len(out) >= 1:
                continue

            lat = c_stop.lat + frac * (n_stop.lat - c_stop.lat)
            lng = c_stop.lng + frac * (n_stop.lng - c_stop.lng)
            seg_km = max(0.3, haversine_distance_m(c_stop.lat, c_stop.lng, n_stop.lat, n_stop.lng) / 1000.0)
            speed_kmh = min(115.0, max(10.0, round(seg_km / (seg_dur / 3600.0), 1)))
            eta_min = max(1, math.ceil((seg_end - elapsed_sec) / 60.0))
            reached_sec = (dep_sec + seg_start) % 86400
            next_arr_sec = (dep_sec + seg_end) % 86400
            t_level, _, t_label = classify_traffic(
                speed_kmh, now, operator_code=route.operator_code
            )

            out.append(
                LiveVehicleOut(
                    vehicle_id=deterministic_uuid(f"live-sync:{route.id}:{run_idx}"),
                    operator_code=route.operator_code,
                    vehicle_number=f"{route.route_number}#{run_idx + 1}",
                    route_id=route.id,
                    next_stop_id=n_stop.id,
                    next_stop_name=n_stop.name,
                    eta_minutes=eta_min,
                    lat=round(lat, 6),
                    lng=round(lng, 6),
                    speed_kmh=speed_kmh,
                    traffic_level=t_level,
                    traffic_label=t_label,
                    recorded_at=now,
                    current_stop_id=c_stop.id,
                    current_stop_name=c_stop.name,
                    reached_at_ist=f"{reached_sec // 3600:02d}:{(reached_sec % 3600) // 60:02d}",
                    next_arrival_ist=f"{next_arr_sec // 3600:02d}:{(next_arr_sec % 3600) // 60:02d}",
                    progress_percent=min(99, max(1, round((elapsed_sec / total_route_sec) * 100))),
                    tracking_mode="live_schedule_sync",
                )
            )

        if not out:
            # Staged at origin for next departure so live board always reports real-time clock status
            next_eta = self._compute_scheduled_eta_minutes(route, 0, now)
            dep_dt = (now + timedelta(minutes=next_eta)).astimezone(IST)
            t_level, _, t_label = classify_traffic(None, now, operator_code=route.operator_code)
            out.append(
                LiveVehicleOut(
                    vehicle_id=deterministic_uuid(f"staged:{route.id}"),
                    operator_code=route.operator_code,
                    vehicle_number=route.route_number,
                    route_id=route.id,
                    next_stop_id=stops[1].id,
                    next_stop_name=stops[1].name,
                    eta_minutes=next_eta,
                    lat=stops[0].lat,
                    lng=stops[0].lng,
                    speed_kmh=0.0,
                    traffic_level=t_level,
                    traffic_label=t_label,
                    recorded_at=now,
                    current_stop_id=stops[0].id,
                    current_stop_name=stops[0].name,
                    reached_at_ist=f"Departs {dep_dt.strftime('%H:%M')}",
                    next_arrival_ist=(dep_dt + timedelta(minutes=route.segment_minutes[0] if route.segment_minutes else 5)).strftime("%H:%M"),
                    progress_percent=0,
                    tracking_mode="live_schedule_sync",
                )
            )
        return out
