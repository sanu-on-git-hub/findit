from datetime import date, datetime, timedelta
from typing import Optional
from uuid import UUID

from geoalchemy2 import Geography
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Interval,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Operator(Base):
    """Bus transport operator (e.g., BEST, TMT, NMMT)."""

    __tablename__ = "operators"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    stops: Mapped[list["BusStop"]] = relationship(back_populates="operator")
    routes: Mapped[list["BusRoute"]] = relationship(back_populates="operator")


class BusStop(Base):
    """Operator-scoped bus stop with PostGIS geography coordinates."""

    __tablename__ = "bus_stops"
    __table_args__ = (UniqueConstraint("operator_id", "external_id", name="uq_bus_stops_op_ext"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    operator_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("operators.id"), nullable=False)
    external_id: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    location: Mapped[object] = mapped_column(Geography(geometry_type="POINT", srid=4326), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    operator: Mapped[Operator] = relationship(back_populates="stops")


class BusRoute(Base):
    """Operator-scoped bus route."""

    __tablename__ = "bus_routes"
    __table_args__ = (UniqueConstraint("operator_id", "external_id", name="uq_bus_routes_op_ext"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    operator_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("operators.id"), nullable=False)
    external_id: Mapped[str] = mapped_column(String(100), nullable=False)
    route_number: Mapped[str] = mapped_column(String(50), nullable=False)
    route_name: Mapped[Optional[str]] = mapped_column(String(200))
    direction_name: Mapped[Optional[str]] = mapped_column(String(200))

    operator: Mapped[Operator] = relationship(back_populates="routes")


class ServiceCalendar(Base):
    """GTFS-compatible weekly service schedule."""

    __tablename__ = "service_calendars"
    __table_args__ = (UniqueConstraint("operator_id", "external_service_id", name="uq_calendar_op_ext"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    operator_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("operators.id"), nullable=False)
    external_service_id: Mapped[str] = mapped_column(String(100), nullable=False)
    monday: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    tuesday: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    wednesday: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    thursday: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    friday: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    saturday: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sunday: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)


class ServiceCalendarException(Base):
    """Date-level service additions or removals."""

    __tablename__ = "service_calendar_exceptions"
    __table_args__ = (
        UniqueConstraint("service_calendar_id", "exception_date", name="uq_cal_exception_date"),
        CheckConstraint("exception_type IN (1, 2)", name="ck_cal_exception_type"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    service_calendar_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("service_calendars.id"), nullable=False
    )
    exception_date: Mapped[date] = mapped_column(Date, nullable=False)
    exception_type: Mapped[int] = mapped_column(SmallInteger, nullable=False)


class BusTrip(Base):
    """Scheduled trip along a bus route."""

    __tablename__ = "bus_trips"
    __table_args__ = (UniqueConstraint("route_id", "external_trip_id", name="uq_trips_route_ext"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    route_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("bus_routes.id"), nullable=False)
    external_trip_id: Mapped[str] = mapped_column(String(100), nullable=False)
    service_id: Mapped[Optional[str]] = mapped_column(String(100))
    service_calendar_id: Mapped[Optional[UUID]] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("service_calendars.id")
    )
    direction_id: Mapped[Optional[int]] = mapped_column(SmallInteger)
    headsign: Mapped[Optional[str]] = mapped_column(String(200))


class TripStop(Base):
    """Ordered stop sequence for a trip."""

    __tablename__ = "trip_stops"

    trip_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("bus_trips.id"), primary_key=True)
    stop_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("bus_stops.id"), nullable=False)
    stop_sequence: Mapped[int] = mapped_column(Integer, primary_key=True)


class StopTime(Base):
    """Scheduled arrival/departure offsets for a stop along a trip."""

    __tablename__ = "stop_times"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trip_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("bus_trips.id"), nullable=False)
    stop_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("bus_stops.id"), nullable=False)
    stop_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    arrival_time: Mapped[timedelta] = mapped_column(Interval, nullable=False)
    departure_time: Mapped[timedelta] = mapped_column(Interval, nullable=False)


class Vehicle(Base):
    """Tracked transit vehicle scoped by operator."""

    __tablename__ = "vehicles"
    __table_args__ = (UniqueConstraint("operator_id", "external_vehicle_id", name="uq_vehicles_op_ext"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    operator_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("operators.id"), nullable=False)
    external_vehicle_id: Mapped[str] = mapped_column(String(100), nullable=False)
    vehicle_number: Mapped[Optional[str]] = mapped_column(String(40))
    trip_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("bus_trips.id"))


class CurrentVehiclePosition(Base):
    """Latest real-time vehicle GPS position (1 row per vehicle)."""

    __tablename__ = "current_vehicle_positions"

    vehicle_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("vehicles.id"), primary_key=True)
    trip_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("bus_trips.id"))
    route_id: Mapped[Optional[UUID]] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("bus_routes.id"))
    location: Mapped[object] = mapped_column(Geography(geometry_type="POINT", srid=4326), nullable=False)
    speed_kmh: Mapped[Optional[float]] = mapped_column(Float)
    heading: Mapped[Optional[float]] = mapped_column(Float)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VehiclePosition(Base):
    """Historical GPS telemetry log."""

    __tablename__ = "vehicle_positions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    vehicle_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("vehicles.id"), nullable=False)
    location: Mapped[object] = mapped_column(Geography(geometry_type="POINT", srid=4326), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    speed_kmh: Mapped[Optional[float]] = mapped_column(Float)
    heading: Mapped[Optional[float]] = mapped_column(Float)


class DataFeed(Base):
    """Health & synchronization state per operator feed."""

    __tablename__ = "data_feeds"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True)
    operator_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("operators.id"), nullable=False)
    feed_type: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    last_success_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[Optional[str]] = mapped_column(Text)
