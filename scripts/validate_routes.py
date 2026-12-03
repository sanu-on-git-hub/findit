"""Validate Mumbai transit stops, routes, and segment integrity."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.repositories.transit_repository import build_mumbai_seed_store  # noqa: E402
from data_pipeline.validation.validator import validate_transit_store  # noqa: E402


def main() -> int:
    store = build_mumbai_seed_store()
    report = validate_transit_store(store)
    print(
        f"Operators={report.operators_count} Stops={report.stops_count} Routes={report.routes_count}"
    )
    for warn in report.warnings:
        print(f"WARNING: {warn}")
    for err in report.errors:
        print(f"ERROR: {err}")
    if not report.valid:
        return 1
    print("Route validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
