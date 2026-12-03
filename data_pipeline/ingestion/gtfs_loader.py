import csv
from pathlib import Path
from typing import Any


def read_gtfs_table(gtfs_dir: Path, filename: str) -> list[dict[str, Any]]:
    """Read a GTFS CSV file into a list of dictionaries."""
    target = gtfs_dir / filename
    if not target.exists():
        return []
    with target.open("r", encoding="utf-8-sig", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]
