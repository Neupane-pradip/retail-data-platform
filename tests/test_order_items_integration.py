import os
import threading
import time
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timezone
from decimal import Decimal
from io import StringIO
from pathlib import Path
from uuid import uuid4

import psycopg
from dotenv import load_dotenv

from src import load
from src.customers import load_customers
from src.database import connect
from src.products import load_products
from src.reconcile import check_reconciliation


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_orders(orders):
    with connect() as connection:
        return load.load_orders(connection, orders)


def load_order_items(items):
    with connect() as connection:
        return load.load_order_items(connection, items)


@unittest.skipUnless(
    os.environ.get("RUN_DB_TESTS") == "1",
    "Set RUN_DB_TESTS=1 to run database integration tests",
)
class TestOrderItemsIntegration(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        load_dotenv(PROJECT_ROOT / ".env")

    def setUp(self):
        """Create independent parent records for each test."""
        unique_id = uuid4().hex

        self.customer_id = f"TEST_CUSTOMER_{unique_id}"
        self.product_id = f"TEST_PRODUCT_{unique_id}"
        self.order_id = f"TEST_ORDER_{unique_id}"

        self.addCleanup(self.cleanup_records)

        self.assertEqual(
            load_customers(
                [
                    {
                        "customer_id": self.customer_id,
                        "customer_name": "Test Customer",
                        "city": "Tampere",
                    }
                ]
            ),
            1,
        )

        self.product = {
            "product_id": self.product_id,
            "product_name": "Test Product",
            "category": "Test Category",
            "current_price": Decimal("9.90"),
        }

        self.assertEqual(load_products([self.product]), 1)

        self.order = {
            "order_id": self.order_id,
            "customer_id": self.customer_id,
            "order_date": date(2026, 10, 1),
            "total_amount": Decimal("15.00"),
            "status": "completed",
            "source_updated_at": datetime(2026, 10, 15, 10, tzinfo=timezone.utc),
        }

        self.assertEqual(load_orders([self.order]), 1)

    def cleanup_records(self):
        """Delete test data in child-to-parent order."""
        with connect() as connection:
            with connection.cursor() as cursor:
                # Cover lines referencing either generated parent.
                cursor.execute(
                    """
                    DELETE FROM public.order_items
                    WHERE order_id = %s OR product_id = %s;
                    """,
                    (self.order_id, self.product_id),
                )

                cursor.execute(
                    """
                    DELETE FROM public.orders
                    WHERE order_id = %s;
                    """,
                    (self.order_id,),
                )

                cursor.execute(
                    """
                    DELETE FROM public.products
                    WHERE product_id = %s;
                    """,
                    (self.product_id,),
                )

                cursor.execute(
                    """
                    DELETE FROM public.customers
                    WHERE customer_id = %s;
                    """,
                    (self.customer_id,),
                )

    def make_item(self, line_number=1):
        return {
            "order_id": self.order_id,
            "line_number": line_number,
            "product_id": self.product_id,
            "quantity": 2,
            "unit_price": Decimal("7.50"),
        }

    def fetch_items(self):
        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT
                        line_number,
                        product_id,
                        quantity,
                        unit_price
                    FROM public.order_items
                    WHERE order_id = %s
                    ORDER BY line_number;
                    """,
                    (self.order_id,),
                )

                return cursor.fetchall()

    def test_valid_item_is_stored_with_historical_price(self):
        item = self.make_item()

        self.assertEqual(load_order_items([item]), 1)

        self.assertEqual(
            self.fetch_items(),
            [
                (
                    1,
                    self.product_id,
                    2,
                    Decimal("7.50"),
                )
            ],
        )

    def test_repeated_item_is_skipped(self):
        item = self.make_item()

        self.assertEqual(load_order_items([item]), 1)
        self.assertEqual(load_order_items([item]), 0)
        self.assertEqual(len(self.fetch_items()), 1)

    def test_newer_order_version_replaces_its_items(self):
        old_items = [self.make_item(1), self.make_item(2)]
        load_order_items(old_items)

        corrected_item = {**self.make_item(1), "quantity": 4}
        corrected_order = {
            **self.order,
            "total_amount": Decimal("30.00"),
            "source_updated_at": datetime(2026, 10, 16, tzinfo=timezone.utc),
        }

        self.assertEqual(load_orders([corrected_order]), 1)
        self.assertEqual(load_order_items([corrected_item]), 1)
        self.assertEqual(
            self.fetch_items(), [(1, self.product_id, 4, Decimal("7.50"))]
        )

        # A late delivery of the old version changes neither order nor items.
        self.assertEqual(load_orders([self.order]), 0)
        self.assertEqual(load_order_items(old_items), 0)
        self.assertEqual(
            self.fetch_items(), [(1, self.product_id, 4, Decimal("7.50"))]
        )

    def test_failed_items_also_undo_their_order(self):
        old_item = self.make_item()
        load_order_items([old_item])

        corrected_order = {
            **self.order,
            "source_updated_at": datetime(2026, 10, 16, tzinfo=timezone.utc),
        }
        unknown_product = {**old_item, "product_id": f"MISSING_{uuid4().hex}"}

        with self.assertRaises(psycopg.errors.ForeignKeyViolation):
            load.load_orders_and_items([corrected_order], [unknown_product])

        self.assertEqual(
            self.fetch_items(), [(1, self.product_id, 2, Decimal("7.50"))]
        )

        # The newer version was not stored, so it still counts as a change.
        self.assertEqual(
            load.load_orders_and_items([corrected_order], [old_item]), (1, 1)
        )

    def test_overlapping_run_does_not_mix_versions(self):
        with connect() as connection:
            connection.execute(
                "DELETE FROM public.orders WHERE order_id = %s;", (self.order_id,)
            )

        newer_order = {
            **self.order,
            "total_amount": Decimal("30.00"),
            "source_updated_at": datetime(2026, 10, 16, tzinfo=timezone.utc),
        }
        newer_item = {**self.make_item(), "quantity": 4}
        second_run = threading.Thread(
            target=load.load_orders_and_items, args=([newer_order], [newer_item])
        )

        with connect() as connection:
            load.load_orders(connection, [self.order])
            load.load_order_items(connection, [self.make_item()])
            second_run.start()
            time.sleep(1)  # let the second run reach the first run's lock

        second_run.join(timeout=20)

        self.assertFalse(second_run.is_alive())
        self.assertEqual(
            self.fetch_items(), [(1, self.product_id, 4, Decimal("7.50"))]
        )

    def reconciliation_lines(self):
        """Return what reconciliation reports about this test's order."""
        output = StringIO()

        with redirect_stdout(output):
            try:
                check_reconciliation()
            except ValueError:
                pass  # other orders in the database may fail too

        return [line for line in output.getvalue().splitlines() if self.order_id in line]

    def test_reconciliation_reports_an_order_without_items(self):
        self.assertEqual(
            self.reconciliation_lines(),
            [
                f"FAIL | {self.order_id} | MISSING ITEMS | "
                "order_total=15.00 | items_total=0"
            ],
        )

        with redirect_stdout(StringIO()), self.assertRaises(ValueError):
            check_reconciliation()

    def test_reconciliation_reports_a_wrong_total_until_it_matches(self):
        load_order_items([{**self.make_item(), "quantity": 1}])

        self.assertEqual(
            self.reconciliation_lines(),
            [
                f"FAIL | {self.order_id} | TOTAL MISMATCH | "
                "order_total=15.00 | items_total=7.50"
            ],
        )

        with connect() as connection:
            connection.execute(
                "DELETE FROM public.order_items WHERE order_id = %s;", (self.order_id,)
            )
        load_order_items([self.make_item()])

        self.assertEqual(self.reconciliation_lines(), [])

    def test_product_replay_is_skipped(self):
        self.assertEqual(load_products([self.product]), 0)

        with connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT product_name, category, current_price
                    FROM public.products
                    WHERE product_id = %s;
                    """,
                    (self.product_id,),
                )

                rows = cursor.fetchall()

        self.assertEqual(
            rows,
            [
                (
                    "Test Product",
                    "Test Category",
                    Decimal("9.90"),
                )
            ],
        )

    def test_unknown_product_rolls_back_batch(self):
        valid = self.make_item(line_number=1)
        invalid = self.make_item(line_number=2)
        invalid["product_id"] = f"MISSING_{uuid4().hex}"

        with self.assertRaises(
            psycopg.errors.ForeignKeyViolation
        ) as raised:
            load_order_items([valid, invalid])

        self.assertEqual(
            raised.exception.diag.constraint_name,
            "order_items_product_fk",
        )

        self.assertEqual(self.fetch_items(), [])

    def test_unknown_order_rolls_back_batch(self):
        valid = self.make_item(line_number=1)
        invalid = self.make_item(line_number=2)
        invalid["order_id"] = f"MISSING_{uuid4().hex}"

        with self.assertRaises(
            psycopg.errors.ForeignKeyViolation
        ) as raised:
            load_order_items([valid, invalid])

        self.assertEqual(
            raised.exception.diag.constraint_name,
            "order_items_order_fk",
        )

        self.assertEqual(self.fetch_items(), [])

    def test_invalid_quantity_rolls_back_batch(self):
        valid = self.make_item(line_number=1)
        invalid = self.make_item(line_number=2)
        invalid["quantity"] = 0

        with self.assertRaises(
            psycopg.errors.CheckViolation
        ) as raised:
            load_order_items([valid, invalid])

        self.assertEqual(
            raised.exception.diag.constraint_name,
            "order_items_quantity_positive",
        )

        self.assertEqual(self.fetch_items(), [])


if __name__ == "__main__":
    unittest.main()