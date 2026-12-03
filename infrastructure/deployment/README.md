# TRACKER Infrastructure & Deployment

## Local Development (Docker Compose)
1. Copy `.env.example` to `.env` at the repository root.
2. Run `docker compose up --build` to start PostgreSQL+PostGIS, Redis, FastAPI backend, and Celery worker.
3. Run migrations and seed sample Mumbai transit data:
   ```bash
   docker compose exec backend alembic upgrade head
   docker compose exec backend python /app/scripts/seed_database.py
   ```
4. Verify `http://localhost:8000/docs` and `http://localhost:8000/health`.
