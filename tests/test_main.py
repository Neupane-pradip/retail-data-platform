import importlib
import logging
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import main


SAMPLE_DIRECTORY = main.PROJECT_ROOT / "data" / "raw"


class TestRawDirectory(unittest.TestCase):

    def test_raw_data_dir_can_be_set_in_the_env_file(self):
        def fake_load_dotenv(path):
            os.environ["RAW_DATA_DIR"] = "data/olist"

        self.addCleanup(importlib.reload, main)

        with patch.dict(os.environ), patch("dotenv.load_dotenv", fake_load_dotenv):
            importlib.reload(main)

            self.assertEqual(main.RAW_DIRECTORY, Path("data/olist"))


class TestRunPipeline(unittest.TestCase):
    """Run the whole flow on the sample files, with database writes replaced."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.raw = Path(folder.name) / "raw"
        shutil.copytree(SAMPLE_DIRECTORY, self.raw)

        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

        self.loaded = {}
        self.rejected = {}

        replacements = {
            "RAW_DIRECTORY": self.raw,
            "REJECTED_DIRECTORY": Path(folder.name) / "rejected",
            "load_customers": self.fake_loader("customers"),
            "load_products": self.fake_loader("products"),
            "load_orders": self.fake_loader("orders"),
            "load_order_items": self.fake_loader("order_items"),
            "store_rejections": self.fake_store_rejections,
        }
        for name, value in replacements.items():
            patcher = patch.object(main, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_loader(self, name):
        def load(records):
            self.loaded[name] = records
            return len(records)

        return load

    def fake_store_rejections(self, dataset, records, raw_record_key):
        self.rejected[dataset] = records

    def edit(self, filename, old, new):
        path = self.raw / filename
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def test_sample_files_load_and_reject_the_expected_records(self):
        main.run_pipeline()

        self.assertEqual(
            {name: len(records) for name, records in self.loaded.items()},
            {"customers": 3, "products": 5, "orders": 5, "order_items": 10},
        )
        self.assertEqual(
            [record["raw_order"]["order_id"] for record in self.rejected["orders"]],
            ["ORD006", "ORD007", "ORD008"],
        )

    def test_repeated_item_line_does_not_reject_its_order(self):
        line = "ORD001,1,PROD004,1,29.90\n"
        self.edit("order_items.csv", line, line * 2)

        main.run_pipeline()

        self.assertIn("ORD001", [o["order_id"] for o in self.loaded["orders"]])
        self.assertEqual(len(self.loaded["order_items"]), 10)
        self.assertEqual(len(self.rejected["order_items"]), 1)

    def test_rejections_of_one_rule_share_it_whatever_the_ids_look_like(self):
        with (self.raw / "order_items.csv").open("a", encoding="utf-8") as file:
            file.write("\nORD001,8,ABC,1,1.00\nORD001,9,SKU 12,1,1.00\n")

        main.run_pipeline()

        self.assertEqual(
            [(r["reason"], r["rule"]) for r in self.rejected["order_items"]],
            [
                (
                    f"product_id {product_id} is not an accepted product",
                    "product_id is not an accepted product",
                )
                for product_id in ("ABC", "SKU 12")
            ],
        )
        # Rules without values in the message use the message itself.
        self.assertEqual(
            self.rejected["orders"][0]["rule"], "total_amount must not be negative"
        )

    def test_repeated_rows_are_rejected_with_a_reason(self):
        for filename, row in {
            "customers.csv": "CUST001,Other Name,Oulu",
            "products.csv": "PROD001,Filter Coffee,Groceries,9.90",
            # Same update time as the first copy, but another status.
            "orders.csv": "ORD002,CUST002,2026-10-01,120.00,refunded,2026-10-01T12:00:00+00:00",
        }.items():
            with (self.raw / filename).open("a", encoding="utf-8") as file:
                file.write(f"\n{row}\n")

        # A newer version of an order is not a repeat.
        with (self.raw / "orders.csv").open("a", encoding="utf-8") as file:
            file.write("ORD002,CUST002,2026-10-01,120.00,refunded,2026-10-09T12:00:00+00:00\n")

        main.run_pipeline()

        self.assertEqual(
            [self.rejected[name][-1]["rule"] for name in ("customers", "products", "orders")],
            [
                "customer_id appears more than once",
                "product_id appears more than once",
                "order_id source_updated_at appears more than once",
            ],
        )
        self.assertEqual(len(self.loaded["customers"]), 3)
        self.assertEqual(len(self.loaded["products"]), 5)
        self.assertEqual(
            [o["status"] for o in self.loaded["orders"] if o["order_id"] == "ORD002"],
            ["completed", "refunded"],
        )

    def test_file_without_valid_records_stops_the_run(self):
        self.edit("orders.csv", "order_id,", "id,")

        with self.assertRaisesRegex(ValueError, "orders.csv has no valid records"):
            main.run_pipeline()

        # The reasons are saved, but nothing from this file or later is loaded.
        self.assertEqual(len(self.rejected["orders"]), 8)
        self.assertNotIn("orders", self.loaded)
        self.assertNotIn("order_items", self.loaded)


if __name__ == "__main__":
    unittest.main()
