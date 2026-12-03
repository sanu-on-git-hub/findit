from datetime import datetime, timezone

from fastapi.testclient import TestClient
import pytest

from app.core.config import settings
from app.main import app
from app.repositories.transit_repository import build_mumbai_seed_store, reset_demo_store


@pytest.fixture(autouse=True)
def reset_store():
    settings.auto_fetch_mumbai_gtfs = False
    settings.enable_nominatim_geocoding = False
    settings.enable_india_osm_overpass = False
    fixed_now = datetime(2026, 11, 28, 4, 30, 0, tzinfo=timezone.utc)  # 10:00 AM IST
    reset_demo_store(build_mumbai_seed_store(now_utc=fixed_now))


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)
