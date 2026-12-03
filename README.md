# TRACKER — Mumbai Smart Bus Assistant

> **Your destination. Your bus. Your time.**

TRACKER is a destination-first, multi-operator public bus discovery and travel assistant built for the Mumbai Metropolitan Region (**BEST**, **TMT**, **NMMT**, and other regional operators) across **Android** and **iOS** (Flutter) backed by **FastAPI**, **PostgreSQL + PostGIS**, and **Redis**.

## Core Promise

Open TRACKER, share your location, pick your destination, and immediately see:
- Nearby bus stops and walking distances
- Which buses to catch (direct or 1-transfer) across BEST, TMT, and NMMT
- Expected arrivals clearly tagged as **Live GPS** or **Scheduled**
- Step-by-step boarding, ride-progress, and get-off guidance explained in plain language

## Monorepo Structure

```text
tracker/
├── README.md
├── docker-compose.yml
├── .env.example
├── docs/                  # Product requirements, architecture, schema, API contracts
├── mobile/                # Flutter (Android & iOS) app with Riverpod + GoRouter
├── backend/               # Python FastAPI services, SQLAlchemy models, Alembic, Pytest
├── data_pipeline/         # Operator feed ingestion, normalization, validation, Celery jobs
├── infrastructure/        # Dockerfiles & deployment configs
└── scripts/               # DB seeding, GTFS importer, route validator
```

## Quick Start (Backend)

### Option A: Docker Compose (PostgreSQL + PostGIS + Redis + FastAPI)
```bash
cp .env.example .env
docker compose up --build
```
Open API docs at `http://localhost:8000/docs`.

### Option B: Local Demo Mode (No external DB required)
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
set TRACKER_USE_INMEMORY_DEMO=true
uvicorn app.main:app --reload
```

### Run Backend Tests
```bash
cd backend
pytest -v
```

## Quick Start (Mobile — Flutter)

```bash
cd mobile
flutter pub get
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1
```
*(Use `http://localhost:8000/api/v1` on iOS Simulator.)*
