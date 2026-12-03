from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Findit"
    app_env: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"
    timezone: str = "Asia/Kolkata"

    database_url: str = "postgresql+psycopg://tracker:tracker_dev_password@localhost:5432/tracker"
    tracker_use_inmemory_demo: bool = True

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    llm_provider: str = "gemini"
    llm_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"

    google_maps_api_key: str = ""
    firebase_project_id: str = ""
    firebase_credentials_path: str = ""

    best_gtfs_rt_url: str = ""
    tmt_feed_url: str = ""
    nmmt_feed_url: str = ""
    delhi_otd_api_key: str = ""
    delhi_otd_gtfs_rt_url: str = "https://otd.delhi.gov.in/api/realtime/VehiclePositions.pb"

    # Indian Railways Live Running Status API (RapidAPI / RailRadar / Custom)
    ir_live_api_provider: str = ""
    ir_live_api_key: str = ""
    ir_live_api_host: str = ""
    ir_live_api_base_url: str = ""

    # Background live feed polling
    enable_background_live_sync: bool = True
    live_sync_interval_seconds: int = 20

    live_gps_stale_seconds: int = 180
    default_walk_speed_m_per_min: float = 75.0
    default_bus_speed_kmh: float = 20.0

    # Real Mumbai & Pan-India GTFS + Geocoding (pure Python, works in demo mode without Postgres)
    gtfs_zip_path: str = "data/mumbai_gtfs.zip"
    mumbai_gtfs_url: str = "https://github.com/croyla/mumbai-gtfs/raw/refs/heads/main/gtfs_compat.zip"
    auto_fetch_mumbai_gtfs: bool = True
    additional_gtfs_paths: str = ""
    enable_nominatim_geocoding: bool = True
    nominatim_url: str = "https://nominatim.openstreetmap.org/search"
    enable_india_osm_overpass: bool = True
    overpass_url: str = "https://overpass-api.de/api/interpreter"


settings = Settings()
