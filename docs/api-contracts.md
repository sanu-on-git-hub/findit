# TRACKER — API Contracts (`/api/v1`)

Base URL: `http://localhost:8000/api/v1`

## Endpoints
- `GET /health` — Service & store health check
- `GET /api/v1/operators` — Supported operators (`BEST`, `TMT`, `NMMT`) and feed sync status
- `GET /api/v1/stops/nearby?lat=&lng=&radius_m=600&limit=15` — Nearby stops sorted by walking distance
- `GET /api/v1/stops/{stop_id}/arrivals?window_min=60` — Upcoming arrivals tagged `live_gps` or `scheduled`
- `GET /api/v1/locations/search?q=&lat=&lng=` — Destination search across transit stops, Mumbai landmarks, and user saved places
- `POST /api/v1/journeys/plan` — Ranked direct & 1-transfer bus journeys between origin and destination
- `POST /api/v1/assistant/explain` — Natural-language boarding & alighting guidance grounded on a verified journey option
- `GET/POST/DELETE /api/v1/users/me/saved-places` — Daily commute shortcuts (`Home`, `Office`, `College`, custom)
- `GET/POST /api/v1/users/me/history` — Recent journey history

Interactive OpenAPI documentation is automatically served at `/docs` and `/redoc`.
