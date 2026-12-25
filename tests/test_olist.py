import unittest

from src.olist import (
    convert_order_items,
    convert_orders,
    convert_products,
    to_local_iso,
)
from src.products import validate_product
from src.validate import validate_order


def make_olist_order(**overrides) -> dict[str, str]:
    order = {
        "order_id": "o1",
        "customer_id": "c1",
        "order_status": "delivered",
        "order_purchase_timestamp": "2017-10-02 10:56:33",
        "order_approved_at": "2017-10-02 11:07:15",
        "order_delivered_carrier_date": "",
        "order_delivered_customer_date": "2017-10-10 21:25:13",
        "order_estimated_delivery_date": "2017-10-18 00:00:00",
    }
    return {**order, **overrides}


class TestOlistConversion(unittest.TestCase):

    def test_timestamp_gets_sao_paulo_offset_including_old_summer_time(self):
        self.assertEqual(to_local_iso("2017-10-02 10:56:33"), "2017-10-02T10:56:33-03:00")
        self.assertEqual(to_local_iso("2018-01-15 12:00:00"), "2018-01-15T12:00:00-02:00")
        self.assertEqual(to_local_iso("not a date"), "")

    def test_order_total_is_sum_of_payments_and_passes_validation(self):
        payments = [
            {"order_id": "o1", "payment_value": "10.50"},
            {"order_id": "o1", "payment_value": "4.25"},
        ]

        [order] = convert_orders([make_olist_order()], payments)

        self.assertEqual(order["total_amount"], "14.75")
        self.assertEqual(order["status"], "completed")
        self.assertEqual(order["order_date"], "2017-10-02")
        # Latest timestamp, excluding the estimated delivery date.
        self.assertEqual(order["source_updated_at"], "2017-10-10T21:25:13-03:00")
        validate_order(order)

    def test_order_without_payments_gets_empty_total(self):
        [order] = convert_orders([make_olist_order(order_status="canceled")], [])

        self.assertEqual(order["total_amount"], "")
        self.assertEqual(order["status"], "cancelled")

    def test_item_price_includes_freight(self):
        [item] = convert_order_items(
            [{"order_id": "o1", "order_item_id": "2", "product_id": "p1",
              "price": "58.90", "freight_value": "13.29"}]
        )

        self.assertEqual(item["unit_price"], "72.19")
        self.assertEqual(item["quantity"], "1")
        self.assertEqual(item["line_number"], "2")

    def test_product_uses_latest_sale_price_and_translated_category(self):
        items = [
            {"product_id": "p1", "shipping_limit_date": "2018-01-01 00:00:00", "price": "20.00"},
            {"product_id": "p1", "shipping_limit_date": "2017-01-01 00:00:00", "price": "10.00"},
        ]
        rows = [
            {"product_id": "p1", "product_category_name": "beleza_saude"},
            {"product_id": "p2", "product_category_name": "moveis"},
        ]

        p1, p2 = convert_products(rows, items, {"beleza_saude": "health_beauty"})

        self.assertEqual(p1["current_price"], "20.00")
        self.assertEqual(p1["category"], "health_beauty")
        # No translation: the source name is kept. No sale: no price.
        self.assertEqual(p2["category"], "moveis")
        self.assertEqual(p2["current_price"], "")

    def test_product_without_category_becomes_unknown_and_passes_validation(self):
        items = [
            {"product_id": "p1", "shipping_limit_date": "2018-01-01 00:00:00", "price": "20.00"},
        ]

        for blank in ("", "  "):
            with self.subTest(category=blank):
                [product] = convert_products(
                    [{"product_id": "p1", "product_category_name": blank}], items, {}
                )

                self.assertEqual(product["category"], "unknown")
                validate_product(product)


if __name__ == "__main__":
    unittest.main()
