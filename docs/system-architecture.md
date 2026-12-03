# TRACKER — System Architecture

## 1. High-Level Architecture

```text
Flutter App (Android / iOS)
  │  Riverpod + GoRouter + Dio
  ▼
FastAPI Backend (/api/v1)
  ├── Location Service      ──► PostGIS Spatial Queries (ST_DWithin / ST_Distance)
  ├── Journey Engine        ──► Graph/Transfer Solver (0 & 1 transfer across operators)
  ├── Arrival Engine        ──► Redis Live GPS Cache + PostgreSQL Scheduled Fallback
  ├── AI Assistant Service  ──► Grounded Explainer (LLM API or deterministic fallback)
  └── Auth & User Service   ──► Firebase JWT + User/Saved Places/History
  ▲
Data Ingestion Pipeline (Celery Workers)
  ├── BEST Adapter
  ├── TMT Adapter
  ├── NMMT Adapter
  └── Other Operator Adapters (GTFS / GTFS-RT / Authorized ITMS APIs)
```

## 2. Key Architectural Decisions
- **Operator-Independent Canonical Model:** `operators` scopes all external route/stop/vehicle IDs so BEST, TMT, and NMMT never collide on route numbers (e.g., `332` or `101`).
- **Truthfulness on Arrival Source:** Every arrival and journey leg carries `tracking_source: "live_gps" | "scheduled"` and `is_stale`.
- **Grounded AI Only:** Route discovery and ETA math run deterministically in Python (`route_engine.py`, `arrival_engine.py`). The AI layer only translates verified options into clear passenger guidance.
- **Modular Monolith First:** Services remain cleanly separated inside `backend/app/services/` so they can scale or split later without premature Kubernetes overhead.
