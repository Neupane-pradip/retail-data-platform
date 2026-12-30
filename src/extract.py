"""Step 1: read source files."""

import csv
from pathlib import Path


def read_csv(file_path: Path) -> list[dict[str, str]]:
    """Read a CSV, with or without Excel's byte order mark, as dictionaries."""
    with file_path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))
