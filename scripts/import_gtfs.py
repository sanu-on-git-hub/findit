"""Import an operator GTFS directory (stops.txt, routes.txt) and normalize records."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.core.geo import is_within_mmr  # noqa: E402
from data_pipeline.ingestion.gtfs_loader import read_gtfs_table  # noqa: E402
from data_pipeline.normalization.normalizer import normalize_gtfs_stop  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate & preview GTFS stops for an operator.")
    parser.add_argument("--operator", required=True, help="Operator code (e.g., BEST, TMT, NMMT)")
    parser.add_argument("--gtfs-dir", required=True, type=Path, help="Path to unzipped GTFS folder")
    args = parser.parse_args()

    raw_stops = read_gtfs_table(args.gtfs_dir, "stops.txt")
    normalized = [normalize_gtfs_stop(args.operator, row) for row in raw_stops]
    in_bounds = [s for s in normalized if is_within_mmr(s.lat, s.lng)]
    print(
        f"[{args.operator}] Read {len(raw_stops)} GTFS stops; "
        f"{len(in_bounds)} within Mumbai MMR bounds."
    )


if __name__ == "__main__":
    main()
