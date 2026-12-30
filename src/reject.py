"""Save rejected rows with their reasons, as a file and in the database."""

import json
from pathlib import Path

from psycopg.types.json import Jsonb

from src.database import connect


def save_rejections(
    rejected_records: list[dict],
    output_path: Path,
) -> None:
    """Save rejected records and their reasons as a JSON report."""

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open(
        mode="w",
        encoding="utf-8",
    ) as file:
        json.dump(
            rejected_records,
            file,
            indent=2,
            ensure_ascii=False,
        )
        file.write("\n")


def replace_nul(value):
    """Copy a raw record without NUL characters, which JSONB cannot store."""
    if isinstance(value, str):
        return value.replace("\0", "\ufffd")
    if isinstance(value, list):
        return [replace_nul(item) for item in value]
    if isinstance(value, dict):
        return {replace_nul(key): replace_nul(item) for key, item in value.items()}
    return value


def store_rejections(
    dataset: str,
    rejected_records: list[dict],
    raw_record_key: str,
) -> None:
    """Replace the dataset's rows in public.rejections with this run's rejections."""
    with connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM public.rejections WHERE dataset = %s;",
                (dataset,),
            )
            cursor.executemany(
                """
                INSERT INTO public.rejections (
                    dataset,
                    record_number,
                    reason,
                    rule,
                    raw_record
                )
                VALUES (%s, %s, %s, %s, %s);
                """,
                [
                    (
                        dataset,
                        record["record_number"],
                        record["reason"],
                        record["rule"],
                        Jsonb(replace_nul(record[raw_record_key])),
                    )
                    for record in rejected_records
                ],
            )
