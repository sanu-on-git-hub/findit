from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.common import Coordinate, NamedCoordinate

TrackingSource = Literal["live_gps", "scheduled"]


class RouteSummaryOut(BaseModel):
    route_id: str
    operator_code: str
    route_number: str
    direction_name: str


class StopBriefOut(BaseModel):
    stop_id: str
    operator_code: str
    name: str
    lat: float
    lng: float


class OperatorOut(BaseModel):
    code: str
    name: str
    status: str
    live_gps_available: bool
    last_feed_sync_at: Optional[datetime] = None


class OperatorsResponse(BaseModel):
    operators: list[OperatorOut]


class NearbyStopOut(StopBriefOut):
    walking_distance_m: int
    walking_duration_min: int
    routes: list[RouteSummaryOut] = Field(default_factory=list)


class NearbyStopsResponse(BaseModel):
    origin: Coordinate
    radius_m: int
    stops: list[NearbyStopOut]


TrafficLevel = Literal["clear", "moderate", "heavy"]


class StopArrivalOut(BaseModel):
    route_id: str
    route_number: str
    operator_code: str
    headsign: str
    eta_minutes: int
    expected_arrival_at: datetime
    tracking_source: TrackingSource
    confidence: Literal["high", "medium", "low"]
    vehicle_number: Optional[str] = None
    is_stale: bool = False
    traffic_level: TrafficLevel = "clear"
    traffic_delay_min: int = 0
    traffic_label: str = "Smooth Flow"
    live_speed_kmh: Optional[float] = None
    arrival_time_ist: str = ""
    status: Literal["past", "arriving", "upcoming"] = "upcoming"
    serves_destination: bool = False
    destination_stop_id: Optional[str] = None
    destination_stop_name: Optional[str] = None
    destination_walk_m: Optional[int] = None
    ride_duration_min: Optional[int] = None
    stops_to_destination: Optional[int] = None
    destination_arrival_ist: str = ""


class StopArrivalsResponse(BaseModel):
    stop_id: str
    stop_name: str
    operator_code: str
    generated_at: datetime
    arrivals: list[StopArrivalOut]
    past_arrivals: list[StopArrivalOut] = Field(default_factory=list)


class LocationSearchResult(BaseModel):
    place_id: str
    name: str
    subtitle: str
    lat: float
    lng: float
    source: Literal["saved_place", "transit_stop", "landmark"]


class LocationSearchResponse(BaseModel):
    query: str
    results: list[LocationSearchResult]


class JourneyPlanRequest(BaseModel):
    origin: Coordinate
    destination: NamedCoordinate
    max_walk_m: int = Field(default=1200, ge=100, le=3000)
    max_transfers: int = Field(default=2, ge=0, le=2)
    operator_codes: Optional[list[str]] = None
    travel_mode: Literal[
        "all",
        "bus",
        "city_bus",
        "express_bus",
        "train",
        "local",
        "express_train",
        "metro",
        "mono",
    ] = "all"
    limit: int = Field(default=60, ge=1, le=120)


class WalkLegOut(BaseModel):
    type: Literal["walk"] = "walk"
    duration_min: int
    distance_m: int
    from_name: str
    to_name: str
    to_stop_id: Optional[str] = None


class BusLegOut(BaseModel):
    type: Literal["bus"] = "bus"
    operator_code: str
    route_id: str
    route_number: str
    headsign: str
    tracking_source: TrackingSource
    eta_minutes: int
    ride_duration_min: int
    stops_count: int
    estimated_fare_inr: int = 10
    vehicle_number: Optional[str] = None
    traffic_level: TrafficLevel = "clear"
    traffic_delay_min: int = 0
    traffic_label: str = "Smooth Flow"
    live_speed_kmh: Optional[float] = None
    board_stop: StopBriefOut
    alight_stop: StopBriefOut
    intermediate_stops: list[str] = Field(default_factory=list)
    route_stops: list[StopBriefOut] = Field(default_factory=list)


JourneyLegOut = WalkLegOut | BusLegOut


class JourneyOptionOut(BaseModel):
    option_id: str
    badge: Literal["recommended", "fastest", "fewest_transfers", "alternative"]
    total_duration_min: int
    total_walk_m: int
    transfers: int
    next_bus_eta_min: int
    total_estimated_fare_inr: int = 10
    fare_note: str = "Estimated bus fare"
    tracking_summary: Literal["live_gps", "mixed", "scheduled"]
    traffic_level: TrafficLevel = "clear"
    traffic_delay_min: int = 0
    traffic_label: str = "Smooth Flow"
    route_title: Optional[str] = None
    runs_daily: bool = True
    operating_days: list[str] = Field(default_factory=lambda: ["Daily"])
    departure_time_ist: str = ""
    arrival_time_ist: str = ""
    next_departures_ist: list[str] = Field(default_factory=list)
    is_past: bool = False
    minutes_ago: Optional[int] = None
    summary_line: str
    legs: list[JourneyLegOut]


class MasterHubOut(BaseModel):
    stop_id: str
    operator_code: str
    name: str
    lat: float
    lng: float
    walking_distance_m: int
    walking_duration_min: int
    route_count: int
    sample_routes: list[str] = Field(default_factory=list)


class JourneyPlanResponse(BaseModel):
    origin: Coordinate
    destination: NamedCoordinate
    options: list[JourneyOptionOut]
    one_way_options: list[JourneyOptionOut] = Field(default_factory=list)
    upcoming_options: list[JourneyOptionOut] = Field(default_factory=list)
    master_options: list[JourneyOptionOut] = Field(default_factory=list)
    past_options: list[JourneyOptionOut] = Field(default_factory=list)
    nearest_master_hub: Optional[MasterHubOut] = None
    coverage_note: Optional[str] = None


class RouteTimelineStopOut(BaseModel):
    stop_id: str
    name: str
    sequence: int
    offset_minutes: int
    lat: float
    lng: float


class RouteDeparture24hOut(BaseModel):
    time_24h: str
    period: Literal["Morning", "Afternoon", "Evening", "Night"]
    is_next_upcoming: bool = False


class RouteScheduleResponse(BaseModel):
    route_id: str
    operator_code: str
    route_number: str
    route_name: str
    direction_name: str
    runs_daily: bool
    operating_days: list[str]
    frequency_min: int
    first_bus_time: str
    last_bus_time: str
    estimated_full_fare_inr: int
    fare_note: str
    selected_stop_id: Optional[str] = None
    selected_stop_name: Optional[str] = None
    stops: list[RouteTimelineStopOut]
    departures_24h: list[RouteDeparture24hOut]


class MasterHubRecoveryResponse(BaseModel):
    origin: Coordinate
    hubs: list[MasterHubOut]
    onward_options: list[JourneyOptionOut] = Field(default_factory=list)
    advice: str


class VehicleTelemetryIn(BaseModel):
    route_id: str
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)
    speed_kmh: float = Field(default=18.0, ge=0.0, le=120.0)
    vehicle_number: str = Field(default="ONBOARD-LIVE", max_length=40)


class LiveVehicleOut(BaseModel):
    vehicle_id: str
    operator_code: str
    vehicle_number: str
    route_id: str
    next_stop_id: str
    next_stop_name: str
    eta_minutes: int
    lat: float
    lng: float
    speed_kmh: float
    traffic_level: TrafficLevel
    traffic_label: str
    recorded_at: datetime
    current_stop_id: Optional[str] = None
    current_stop_name: Optional[str] = None
    reached_at_ist: str = ""
    next_arrival_ist: str = ""
    progress_percent: int = 0
    tracking_mode: str = "live_schedule_sync"


class RouteLiveVehiclesResponse(BaseModel):
    route_id: str
    vehicles: list[LiveVehicleOut]
    traffic_level: TrafficLevel
    traffic_label: str


class AssistantExplainRequest(BaseModel):
    query: str = Field(default="Which bus should I catch?", max_length=400)
    journey_option: JourneyOptionOut
    language: Literal["en", "hi", "mr"] = "en"


class AssistantExplainResponse(BaseModel):
    summary: str
    steps: list[str]
    grounded_on_tracking_source: Literal["live_gps", "mixed", "scheduled"]
    provider: str


class SavedPlaceCreate(BaseModel):
    label: str = Field(..., min_length=1, max_length=50)
    place_name: str = Field(..., min_length=1, max_length=200)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)


class SavedPlaceOut(SavedPlaceCreate):
    id: str
    created_at: datetime


class JourneyHistoryCreate(BaseModel):
    origin_name: str
    origin_lat: float
    origin_lng: float
    destination_name: str
    destination_lat: float
    destination_lng: float
    selected_route_summary: dict


class JourneyHistoryOut(JourneyHistoryCreate):
    id: str
    created_at: datetime


class RailRouteCatalogItemOut(BaseModel):
    route_id: str
    operator_code: str
    route_number: str
    route_name: str
    direction_name: str
    origin_stop_id: str
    origin_stop_name: str
    destination_stop_name: str
    stops_count: int
    runs_daily: bool = True
    operating_days: list[str] = Field(default_factory=lambda: ["Daily"])
    frequency_min: int = 30
    next_departure_ist: str = ""
    last_past_departure_ist: str = ""
    eta_minutes: int = 15
    duration_min: int = 60
    estimated_full_fare_inr: int = 10
    fare_note: str = ""
    sample_stops: list[str] = Field(default_factory=list)


class RailStationSearchOut(BaseModel):
    stop_id: str
    operator_code: str
    name: str
    lat: float
    lng: float
    route_count: int
    sample_routes: list[str] = Field(default_factory=list)


class RailSearchResponse(BaseModel):
    query: str
    mode: str = "all"
    routes: list[RailRouteCatalogItemOut] = Field(default_factory=list)
    stations: list[RailStationSearchOut] = Field(default_factory=list)


class CatchVehicleMatchOut(BaseModel):
    route_id: str
    operator_code: str
    route_number: str
    route_name: str
    direction_name: str
    caught_stop_id: str
    caught_stop_name: str
    caught_stop_index: int
    caught_distance_m: Optional[int] = None
    current_stop_id: str
    current_stop_name: str
    current_stop_index: int
    next_stop_id: str
    next_stop_name: str
    eta_to_next_min: int
    speed_kmh: float
    progress_percent: int
    tracking_mode: str
    current_lat: float
    current_lng: float
    trip_departure_ist: str = ""
    reached_at_ist: str = ""
    serves_destination: bool = False
    direct_option: Optional[JourneyOptionOut] = None
    mid_route_transfers: list[JourneyOptionOut] = Field(default_factory=list)


class CatchDetectResponse(BaseModel):
    query: str
    matches: list[CatchVehicleMatchOut] = Field(default_factory=list)
