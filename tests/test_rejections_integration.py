import os
import unittest
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv

from src.database import connect
from src.reject import store_rejections


PROJECT_ROOT = Path(__file__).resolve().parent.parent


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
        with connect() as connection:
            connection.execute(
                "DELETE FROM public.rejections WHERE dataset = %s;",
                (self.dataset,),
            )

    def stored_rows(self):
        with connect() as connection:
            return connection.execute(
                """
                SELECT record_number, reason, rule, raw_record
                FROM public.rejections
                WHERE dataset = %s
                ORDER BY record_number;
                """,
                (self.dataset,),
            ).fetchall()

    def make_rejection(self, record_number, record_id):
        return {
            "record_number": record_number,
            "raw_row": {"id": record_id},
            "reason": f"bad {record_id}",
            "rule": "bad",
        }

    def test_nul_character_is_replaced_because_postgresql_refuses_it(self):
        rejection = self.make_rejection(1, "A")
        # None is where csv.DictReader puts values of extra columns.
        rejection["raw_row"] = {"id": "x\0y", None: ["\0"], "city": None}

        store_rejections(self.dataset, [rejection], "raw_row")

        [(_, _, _, raw_record)] = self.stored_rows()
        self.assertEqual(
            raw_record, {"id": "x\ufffdy", "null": ["\ufffd"], "city": None}
        )

    def test_new_run_replaces_previous_rejections(self):
        first_run = [
            self.make_rejection(1, "A"),
            self.make_rejection(2, "B"),
        ]
        second_run = [
            self.make_rejection(3, "C"),
        ]

        store_rejections(self.dataset, first_run, "raw_row")
        store_rejections(self.dataset, second_run, "raw_row")

        self.assertEqual(self.stored_rows(), [(3, "bad C", "bad", {"id": "C"})])

    def test_run_without_rejections_clears_the_dataset(self):
        store_rejections(
            self.dataset,
            [self.make_rejection(1, "A")],
            "raw_row",
        )

        store_rejections(self.dataset, [], "raw_row")

        self.assertEqual(self.stored_rows(), [])


if __name__ == "__main__":
    unittest.main()
