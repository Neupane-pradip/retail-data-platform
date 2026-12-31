import importlib
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import main


# Made-up rows, including errors that the real data does not contain.
SOURCE_FILES = {
    "customers.csv": """\
customer_id,customer_name,city
CUST001,Aino Example,Tampere
CUST002,Mika Example,Helsinki
CUST003,Sara Example,Turku""",
    "products.csv": """\
product_id,product_name,category,current_price
PROD001,Filter Coffee,Groceries,6.90
PROD002,Oat Drink,Groceries,2.50
PROD003,Notebook,Stationery,4.90
PROD004,Desk Lamp,Home,29.90
PROD005,USB Cable,Electronics,9.90""",
    "orders.csv": """\
order_id,customer_id,order_date,total_amount,status,source_updated_at
ORD001,CUST001,2026-10-01,49.90,refunded,2026-10-15T14:00:00+00:00
ORD002,CUST002,2026-10-01,120.00,completed,2026-10-01T12:00:00+00:00
ORD003,CUST001,2026-10-02,35.50,cancelled,2026-10-02T13:00:00+00:00
ORD004,CUST003,2026-10-02,79.99,completed,2026-10-02T14:00:00+00:00
ORD005,CUST002,2026-10-03,25.00,refunded,2026-10-03T15:00:00+00:00
ORD006,CUST004,2026-10-04,-10.00,completed,2026-10-04T10:00:00+00:00
ORD007,CUST005,2026-02-30,30.00,completed,2026-10-04T11:00:00+00:00
ORD008,CUST006,2026-10-04,40.00,unknown,2026-10-04T12:00:00+00:00""",
    "order_items.csv": """\
order_id,line_number,product_id,quantity,unit_price
ORD001,1,PROD004,1,29.90
ORD001,2,PROD005,2,10.00
ORD002,1,PROD004,4,30.00
ORD003,1,PROD001,5,6.10
ORD003,2,PROD002,2,2.50
ORD004,1,PROD004,2,29.90
ORD004,2,PROD005,1,9.90
ORD004,3,PROD001,1,6.90
ORD004,4,PROD002,1,3.39
ORD005,1,PROD003,5,5.00""",
}


class TestRawDirectory(unittest.TestCase):

    def test_raw_data_dir_can_be_set_in_the_env_file(self):
        def fake_load_dotenv(path):
            os.environ["RAW_DATA_DIR"] = "data/olist"

        self.addCleanup(importlib.reload, main)

        with patch.dict(os.environ), patch("dotenv.load_dotenv", fake_load_dotenv):
            importlib.reload(main)

            self.assertEqual(main.RAW_DIRECTORY, Path("data/olist"))


class TestRunPipeline(unittest.TestCase):
    """Run the whole flow on small made-up files, with database writes replaced."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.raw = Path(folder.name) / "raw"
        self.raw.mkdir()
        for filename, text in SOURCE_FILES.items():
            (self.raw / filename).write_text(text, encoding="utf-8")

        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

        self.loaded = {}
        self.rejected = {}

        replacements = {
            "RAW_DIRECTORY": self.raw,
            "REJECTED_DIRECTORY": Path(folder.name) / "rejected",
            "load_customers": self.fake_loader("customers"),
            "load_products": self.fake_loader("products"),
            "load_orders_and_items": self.fake_load_orders_and_items,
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

    def fake_load_orders_and_items(self, orders, items):
        self.loaded.update(orders=orders, order_items=items)
        return len(orders), len(items)

    def fake_store_rejections(self, dataset, records, raw_record_key):
        self.rejected[dataset] = records

    def edit(self, filename, old, new):
        path = self.raw / filename
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def test_valid_records_load_and_invalid_ones_are_rejected(self):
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

    def test_conflicting_item_line_rejects_its_order(self):
        with (self.raw / "order_items.csv").open("a", encoding="utf-8") as file:
            file.write("\nORD001,1,PROD001,1,0.00\n")

        main.run_pipeline()

        self.assertEqual(self.rejected["orders"][0]["reason"], "order has a rejected item")
        self.assertNotIn("ORD001", [o["order_id"] for o in self.loaded["orders"]])

    def test_rejections_of_one_rule_share_it_whatever_the_ids_look_like(self):
        with (self.raw / "order_items.csv").open("a", encoding="utf-8") as file:
            file.write("\nORD001,8,ABC,1,1.00\nORD001,9,SKU 12,1,1.00\n")

        main.run_pipeline()

        self.assertEqual(
            [
                (r["reason"], r["rule"])
                for r in self.rejected["order_items"]
                if "product" in r["rule"]
            ],
            [
                (
                    f"product_id {product_id} is not an accepted product",
                    "product_id is not an accepted product",
                )
                for product_id in ("ABC", "SKU 12")
            ],
        )
        # Rules without values in the message use the message itself.
        self.assertIn(
            "total_amount must not be negative",
            [r["rule"] for r in self.rejected["orders"]],
        )

    def test_order_with_a_rejected_free_item_is_rejected_with_all_its_items(self):
        with (self.raw / "order_items.csv").open("a", encoding="utf-8") as file:
            file.write("\nORD001,3,PROD999,1,0.00\n")

        main.run_pipeline()

        self.assertEqual(self.rejected["orders"][0]["reason"], "order has a rejected item")
        self.assertNotIn("ORD001", [o["order_id"] for o in self.loaded["orders"]])
        self.assertNotIn("ORD001", [i["order_id"] for i in self.loaded["order_items"]])
        self.assertEqual(len(self.rejected["order_items"]), 3)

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
        self.edit("orders.csv", "CUST00", "CUST99")

        with self.assertRaisesRegex(ValueError, "orders.csv has no valid records"):
            main.run_pipeline()

        # The reasons are saved, but nothing from this file or later is loaded.
        self.assertEqual(len(self.rejected["orders"]), 8)
        self.assertNotIn("orders", self.loaded)
        self.assertNotIn("order_items", self.loaded)

    def test_wrong_header_stops_the_run_before_anything_is_loaded(self):
        self.edit("order_items.csv", "order_id,", "id,")

        with self.assertRaisesRegex(
            ValueError, "order_items.csv is missing columns: order_id"
        ):
            main.run_pipeline()

        self.assertEqual(self.loaded, {})
        self.assertEqual(self.rejected, {})


if __name__ == "__main__":
    unittest.main()
