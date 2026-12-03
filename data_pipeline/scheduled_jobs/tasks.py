import asyncio
import logging

from app.integrations.best import BestTransitAdapter
from app.integrations.nmmt import NmmtTransitAdapter
from app.integrations.tmt import TmtTransitAdapter
from data_pipeline.scheduled_jobs.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="data_pipeline.scheduled_jobs.tasks.sync_all_operator_feeds")
def sync_all_operator_feeds() -> dict[str, int]:
    """Poll configured authorized operator GPS feeds and report fetched ping counts."""
    adapters = [BestTransitAdapter(), TmtTransitAdapter(), NmmtTransitAdapter()]

    async def _run() -> dict[str, int]:
        counts: dict[str, int] = {}
        for adapter in adapters:
            if not adapter.supports_live_gps():
                counts[adapter.operator_code] = 0
                continue
            try:
                pings = await adapter.fetch_live_vehicle_positions()
                counts[adapter.operator_code] = len(pings)
            except Exception as exc:
                logger.warning("Feed sync failed for %s: %s", adapter.operator_code, exc)
                counts[adapter.operator_code] = -1
        return counts

    return asyncio.run(_run())
