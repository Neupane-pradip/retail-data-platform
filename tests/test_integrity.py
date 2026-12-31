import unittest
from decimal import Decimal

from src.integrity import (
    item_totals,
    reject_repeats,
    require_matching_total,
    require_parent,
)


def passthrough(row: dict) -> dict:
    return dict(row)


class TestIntegrity(unittest.TestCase):

    def test_record_with_accepted_parent_passes(self):
        check = require_parent(passthrough, "product_id", {"p1"}, "product")

        self.assertEqual(check({"product_id": "p1"}), {"product_id": "p1"})

    def test_record_with_rejected_parent_is_rejected(self):
        check = require_parent(passthrough, "product_id", {"p1"}, "product")

        with self.assertRaisesRegex(ValueError, "product_id p2 is not an accepted product"):
            check({"product_id": "p2"})

    def test_repeated_key_is_rejected_after_the_first_valid_record(self):
        def validator(row):
            if row["quantity"] < 1:
                raise ValueError("bad quantity")
            return dict(row)

        check = reject_repeats(validator, ("order_id", "line_number"))
        line = {"order_id": "o1", "line_number": 1, "quantity": 1}

        # An invalid record must not block a later valid one with the same key.
        with self.assertRaisesRegex(ValueError, "bad quantity"):
            check({**line, "quantity": 0})

        self.assertEqual(check(line), line)
        check({**line, "line_number": 2})
        check({**line, "order_id": "o2"})

        with self.assertRaisesRegex(
            ValueError, "order_id o1 line_number 1 appears more than once"
        ):
            check(line)

    def test_item_totals_sum_quantity_times_price(self):
        items = [
            {"order_id": "o1", "quantity": 2, "unit_price": Decimal("1.50")},
            {"order_id": "o1", "quantity": 1, "unit_price": Decimal("0.25")},
        ]

        self.assertEqual(item_totals(items), {"o1": Decimal("3.25")})

    def test_order_total_must_match_items(self):
        check = require_matching_total(passthrough, {"o1": Decimal("3.25")}, set())

        check({"order_id": "o1", "total_amount": Decimal("3.25")})

        with self.assertRaisesRegex(ValueError, "does not match item total 3.25"):
            check({"order_id": "o1", "total_amount": Decimal("3.00")})

        with self.assertRaisesRegex(ValueError, "order has no accepted items"):
            check({"order_id": "o2", "total_amount": Decimal("1.00")})

    def test_order_that_lost_an_item_is_rejected_even_if_its_total_matches(self):
        check = require_matching_total(passthrough, {"o1": Decimal("3.25")}, {"o1"})

        with self.assertRaisesRegex(ValueError, "order has a rejected item"):
            check({"order_id": "o1", "total_amount": Decimal("3.25")})


if __name__ == "__main__":
    unittest.main()
