import os
import unittest
from pathlib import Path
from uuid import uuid4

import psycopg
from dotenv import load_dotenv

from src.reject import store_rejections


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def connect_to_database():
    """Connect using local or CI environment settings."""
    return psycopg.connect(
        host=os.environ["POSTGRES_HOST"],
        port=int(os.environ["POSTGRES_PORT"]),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=10,
    )


@unittest.skipUnless(
    os.environ.get("RUN_DB_TESTS") == "1",
    "Set RUN_DB_TESTS=1 to run database integration tests",
)
class TestStoreRejections(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        load_dotenv(PROJECT_ROOT / ".env")

    def setUp(self):
        self.dataset = f"test_{uuid4().hex}"
        self.addCleanup(self.cleanup_records)

    def cleanup_records(self):
        with connect_to_database() as connection:
            connection.execute(
                "DELETE FROM public.rejections WHERE dataset = %s;",
                (self.dataset,),
            )

    def stored_rows(self):
        with connect_to_database() as connection:
            return connection.execute(
                """
                SELECT record_number, reason, raw_record
                FROM public.rejections
                WHERE dataset = %s
                ORDER BY record_number;
                """,
                (self.dataset,),
            ).fetchall()

    def test_new_run_replaces_previous_rejections(self):
        first_run = [
            {"record_number": 1, "raw_row": {"id": "A"}, "reason": "bad A"},
            {"record_number": 2, "raw_row": {"id": "B"}, "reason": "bad B"},
        ]
        second_run = [
            {"record_number": 3, "raw_row": {"id": "C"}, "reason": "bad C"},
        ]

        store_rejections(self.dataset, first_run, "raw_row")
        store_rejections(self.dataset, second_run, "raw_row")

        self.assertEqual(self.stored_rows(), [(3, "bad C", {"id": "C"})])

    def test_run_without_rejections_clears_the_dataset(self):
        store_rejections(
            self.dataset,
            [{"record_number": 1, "raw_row": {"id": "A"}, "reason": "bad"}],
            "raw_row",
        )

        store_rejections(self.dataset, [], "raw_row")

        self.assertEqual(self.stored_rows(), [])


if __name__ == "__main__":
    unittest.main()
