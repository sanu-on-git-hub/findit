"""Download the open Mumbai GTFS dataset (BEST, TMT, NMMT, KDMT) into backend/data/."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import settings  # noqa: E402
from app.services.gtfs_store_loader import (  # noqa: E402
    download_mumbai_gtfs,
    load_gtfs_zip_into_store,
)


def main() -> int:
    dest = ROOT / "backend" / settings.gtfs_zip_path
    print(f"Downloading Mumbai GTFS from {settings.mumbai_gtfs_url} -> {dest}")
    ok = download_mumbai_gtfs(settings.mumbai_gtfs_url, dest, timeout_sec=45.0)
    if not ok:
        print("Download failed.")
        return 1
    store = load_gtfs_zip_into_store(dest)
    print(
        f"Ready: {len(store.operators)} operators, "
        f"{len(store.stops)} bus stops, {len(store.routes)} directional routes."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
