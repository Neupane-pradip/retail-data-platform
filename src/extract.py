"""Step 1: read source files."""

import csv
from pathlib import Path


def read_csv(
    file_path: Path,
    required_columns: tuple[str, ...] = (),
) -> list[dict[str, str]]:
    """Read a CSV, with or without Excel's byte order mark, as dictionaries."""
    with file_path.open(encoding="utf-8-sig", newline="") as file:
        try:
            # strict: otherwise an unclosed quote silently swallows later rows.
            reader = csv.DictReader(file, strict=True)
            header = reader.fieldnames or ()
            missing = [name for name in required_columns if name not in header]

            if missing:
                raise ValueError(
                    f"{file_path.name} is missing columns: {', '.join(missing)}"
                )

            return list(reader)
        except csv.Error as error:
            raise ValueError(
                f"{file_path.name} is not valid CSV: {error}"
            ) from error
